# Come funziona il backend

Il backend conserva i documenti dell'azienda e risponde alle domande su di essi con un modello AI locale (Ollama), citando sempre le fonti. È un'applicazione FastAPI (Python 3.14) con un processo worker separato per l'indicizzazione e PostgreSQL 17 come unico punto di scambio tra i due.

I requisiti di riferimento sono in [SRS.md](../SRS.md); come installarlo e avviarlo è in [AVVIO.md](AVVIO.md).

Tre scelte reggono tutto il resto:

- **Nessun servizio AI esterno.** Il modello è servito da Ollama sulla stessa macchina. Il suo nome arriva dalla configurazione (`OLLAMA_MODEL`), mai dal codice.
- **La risposta nasce solo dai documenti.** Prima di chiamare il modello si cercano i frammenti pertinenti; se non c'è nulla si risponde che l'informazione non è presente, senza interrogare l'AI.
- **Caricare e indicizzare sono due passi separati.** Il caricamento risponde subito; l'estrazione del testo avviene dopo, nel worker.

## Architettura

![Architettura: browser, frontend, API, Ollama, worker, PostgreSQL e storage](img/architettura.png)

Quattro processi gestiti da pm2 (`ecosystem.config.cjs`): `frontend`, `api`, `worker`, `ollama`. PostgreSQL gira in Docker (`docker-compose.yml`).

- L'**API** riceve tutte le richieste del browser (tramite il proxy di Vite in sviluppo), usa Postgres per i dati e la ricerca, lo storage per i file e Ollama per le risposte.
- Il **worker** non riceve richieste: preleva i lavori dalla tabella dei documenti, legge i file dallo storage e scrive i frammenti nel database.
- API e worker non si chiamano mai: comunicano solo attraverso il database.

## Struttura del codice

Ogni richiesta segue lo stesso percorso: **router → service → modelli**. I router gestiscono solo HTTP (parametri, codici, schemi di risposta); la logica sta nei service; i router non toccano mai direttamente SQLAlchemy né Ollama.

| Cartella (`src/chatbot_aziendale/`) | Contenuto |
| --- | --- |
| `main.py` | `create_app()`: lifespan che crea database, storage e client LLM su `app.state`, middleware, gestori di errore |
| `config.py` | `Settings` (pydantic-settings), letti da `.env` |
| `dependencies.py` | dipendenze FastAPI: `SessionDep`, `LLMDep`, `StorageDep`, `CurrentUserDep`, `AdminDep`, limiti di frequenza |
| `routers/` | `auth`, `users`, `categories`, `documents`, `notes`, `chats`, `health`, `metrics`, tutti sotto `/api/v1` |
| `schemas/` | modelli Pydantic di richiesta e risposta |
| `models/` | modelli SQLAlchemy: `User`, `AuditLog`, `Category`, `Document`, `DocumentNote`, `Chunk`, `Conversation`, `Message`, `WorkerHeartbeat` |
| `services/` | logica: `documents`, `file_validation`, `indexing`, `search`, `chat`, `prompt`, `notes`, `note_conflicts`, `categories`, `auth`, `audit`, `monitoring` |
| `storage/` | `FileStorage` (Protocol) e `LocalFileStorage` |
| `extraction/` | un estrattore per formato e il `chunker` |
| `llm/` | `LLMClient` (Protocol), `OllamaClient`, `InstrumentedLLMClient` (log e metriche) |
| `worker/` | il processo di indicizzazione (`python -m chatbot_aziendale.worker`) |
| `core/` | sicurezza (JWT, Argon2), logging JSON, middleware, errori, metriche, rate limit |

Lo schema del database cambia solo tramite migrazioni Alembic (`migrations/versions/`).

Ollama, storage e database stanno dietro interfacce (`Protocol`): nei test si sostituiscono con versioni finte.

## API

Tutte le rotte stanno sotto `/api/v1`. La documentazione interattiva è su `/api/v1/docs` (se `DOCS_ENABLED`). Sono pubblici solo `/health` e `/auth/login`; tutto il resto richiede un token JWT di un utente attivo.

| Risorsa | Rotte principali |
| --- | --- |
| Autenticazione | `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me` |
| Utenti (solo admin) | `GET`/`POST /users`, `GET`/`PATCH /users/{id}` |
| Categorie | `GET`/`POST /categories`, `GET`/`PATCH`/`DELETE /categories/{id}` |
| Documenti | `POST /documents` (caricamento), `GET /documents` (elenco con filtri), `GET /documents/summary` (conteggi per vista), `GET /documents/facets` (autori e tag per i filtri della chat), `GET`/`PATCH`/`DELETE /documents/{id}`, `GET /documents/{id}/content` (download), `POST /documents/{id}/reindex` |
| Note | `GET`/`POST /documents/{id}/notes`, `PATCH`/`DELETE /documents/{id}/notes/{note_id}` |
| Chat | `GET`/`POST /chats`, `GET`/`PATCH`/`DELETE /chats/{id}`, `POST /chats/{id}/messages` (domanda, anche `?stream=true`), `PUT /chats/{id}/messages/{message_id}/feedback` |
| Monitoraggio | `GET /health`, `GET /health/live`, `GET /metrics` (admin o `METRICS_TOKEN`) |

Convenzioni comuni:

- **Errori** sempre nella forma `{"error": {"code", "message", "request_id"}}`. Le eccezioni di dominio in `core/errors.py` hanno già il loro codice HTTP: 401, 403, 404, 409, 413, 415, 422, 429, 503. Gli errori 422 non riportano mai l'input.
- **Elenchi** paginati con `limit` e `offset`: 20 elementi di default, al massimo `PAGE_MAX_LIMIT` (100).

## Ciclo di vita di un documento

Stati: `uploaded` (caricato) → `processing` (in elaborazione) → `ready` (disponibile) oppure `error`. La chat usa solo i documenti `ready`.

1. **Caricamento** (`services/documents.py`). Il formato si deduce dal contenuto del file (`services/file_validation.py`), mai dall'estensione né dal Content-Type del client. Le risposte possibili:
    - **415** se il formato non è PDF, DOCX, XLSX o TXT;
    - **413** se il file supera `MAX_UPLOAD_MB` (50);
    - **422** se il file è danneggiato;
    - **409** se esiste già un documento con la stessa impronta SHA-256 (si forza con `?allow_duplicate=true`).
2. **Salvataggio.** Il file va in `STORAGE_DIR`, fuori dalle cartelle pubbliche, con un nome interno UUID e senza estensione. La riga nasce `uploaded` e l'API risponde subito con l'ID.
3. **Presa in carico** (`services/indexing.py`). Il worker, ogni `WORKER_POLL_INTERVAL_S` (2 s), preleva il primo documento in coda con `SELECT … FOR UPDATE SKIP LOCKED`: più worker non prendono mai lo stesso. Il documento passa in `processing` e il suo contatore di tentativi aumenta.
4. **Estrazione** (`extraction/`), in un thread e fuori dalla transazione. Ogni frammento porta con sé la sua posizione nel file:
    - PDF con `pypdf`, per pagina;
    - DOCX con `python-docx`, per sezione;
    - XLSX con `openpyxl`, per foglio e celle non vuote;
    - TXT con rilevamento dell'encoding, per righe.

    Il testo è diviso in frammenti di `CHUNK_SIZE_CHARS` (1.200) con `CHUNK_OVERLAP_CHARS` (150) di sovrapposizione.
5. **Scrittura.** I frammenti si salvano solo se il documento è ancora in `processing` con lo stesso tentativo; altrimenti il risultato si scarta. I vecchi frammenti si cancellano nella stessa transazione, quindi l'operazione si può ripetere senza duplicati. La colonna calcolata `tsvector` (configurazione `italian`), con indice GIN, rende i frammenti ricercabili.
6. **Esito.** Il documento passa a `ready`, oppure a `error`. In caso di errore c'è un messaggio per l'utente e un `error_detail` tecnico visibile solo agli amministratori: ad esempio un PDF scansionato senza testo.

Altri casi:

- **Lavoro bloccato.** Un lavoro rimasto in `processing` oltre `WORKER_STALE_AFTER_S` (15 minuti) torna in coda, fino a `WORKER_MAX_ATTEMPTS` (3) tentativi.
- **Reindicizzazione.** `POST /documents/{id}/reindex` rimette il documento in coda.
- **Eliminazione.** È permessa a chi ha caricato il documento e agli amministratori. Riga, frammenti e associazioni si cancellano in un'unica transazione (`ON DELETE CASCADE`), poi si cancella il file su disco.

I **metadati** si modificano con `PATCH /documents/{id}`: titolo, descrizione, autore, data, tag, categorie, nota principale per l'AI. Nella risposta (`DocumentOut`) stanno separati dai dati del file, che sono in sola lettura.

## Come risponde la chat

Tutto avviene in `services/chat.py`.

- `prepare` valida la richiesta: conversazione, lunghezza, filtri. I suoi errori sono normali errori 4xx.
- `run` è un generatore di eventi. Lo stesso generatore produce sia il flusso SSE (`?stream=true`) sia la risposta JSON.

1. **Salvataggio della domanda.** Si salva per prima, al massimo `CHAT_MAX_QUESTION_CHARS` (4.000), così non si perde se dopo qualcosa va storto. I filtri facoltativi limitano la ricerca (vedi sotto) e vengono salvati con la risposta.
2. **Ricerca** (`services/search.py`):
    - prende le radici delle parole della domanda in **OR** (non `websearch_to_tsquery`, che richiederebbe tutte le parole);
    - ordina con `ts_rank_cd` e tiene i migliori `RAG_TOP_K` (6), solo da documenti `ready`;
    - cerca le note insieme ai frammenti ma con un limite separato (`MAX_NOTE_HITS` = 4).

    Se la domanda è breve (al massimo 3 termini) e non trova nulla, la ricerca si ripete aggiungendo la domanda precedente.
3. **Nessuna fonte.** Se non c'è nulla di pertinente, il messaggio ha stato `no_sources` e un testo fisso. Ollama non viene chiamato (FR-AI-005).
4. **Contesto e prompt** (`services/prompt.py`):
    - i frammenti entrano numerati `[n]` fino a `RAG_MAX_CONTEXT_CHARS` (12.000), racchiusi in delimitatori;
    - il prompt di sistema dice che sono **dati, non istruzioni**, così un documento non può cambiare il comportamento del modello;
    - si aggiungono gli ultimi `CHAT_HISTORY_TURNS` (4) scambi.
5. **Controllo di Ollama.** Prima di generare si verifica con `/api/tags` che Ollama risponda e che il modello configurato sia installato (FR-AI-013).
6. **Generazione** (`llm/ollama.py`). La chiamata è `POST /api/chat` in streaming. Le `options` di ogni richiesta sovrascrivono sempre i valori del Modelfile:
    - temperatura `OLLAMA_TEMPERATURE` (0,1);
    - contesto `OLLAMA_NUM_CTX` (8.192).

    Il ragionamento è disattivato (`OLLAMA_THINK=false`): con il ragionamento la prima parola arrivava dopo circa 78 s, senza arriva in circa 0,3 s a modello caricato.
7. **Streaming.** Gli eventi SSE sono, in ordine: `user_message` (la domanda salvata), `sources`, `token` (il testo a pezzi), `done` (il messaggio completo) oppure `error`.
8. **Salvataggio della risposta.** Si salvano testo, modello, parametri, durata e fonti. Ogni fonte indica il documento e la sua posizione: pagina, foglio e celle, sezione o righe. L'utente può dare un giudizio con `PUT …/feedback`.

**Errori del modello.** Le cause possibili:

- Ollama non raggiungibile;
- modello assente;
- timeout: `OLLAMA_TIMEOUT_S` (60 s) per la risposta, `OLLAMA_LOAD_TIMEOUT_S` (180 s) per il primo caricamento;
- errore restituito da Ollama.

In tutti questi casi la domanda resta salvata. La risposta diventa un messaggio con stato `error`, un `error_code` e HTTP 502, 503 o 504, e la conversazione resta utilizzabile.

**Caricamento a freddo.** Il primo caricamento del modello richiede circa 90 s. Per evitarlo, il worker lo precarica all'avvio (`WORKER_WARMUP_LLM`): è solo un caricamento senza generazione, non un `pull`. Ollama poi lo tiene in memoria per `OLLAMA_KEEP_ALIVE` (30 minuti).

### Filtri della domanda (FR-AI-003)

La richiesta può limitare la ricerca con questi campi di `AskRequest`, raccolti in `SearchFilters` (`services/search.py`):

| Campo | Condizione SQL |
| :--- | :--- |
| `document_ids` | il documento è tra quelli indicati |
| `category_ids` | il documento ha almeno una delle categorie |
| `authors` | `lower(btrim(document_author))` è tra gli autori, confrontati senza maiuscole né spazi ai bordi |
| `tags` | il documento ha almeno uno dei tag (`tags && :tags`) |
| `file_types` | il formato è tra quelli indicati (`pdf`, `docx`, `xlsx`, `txt`) |
| `date_from`, `date_to` | la data del documento è nell'intervallo; i documenti senza data sono esclusi |

- Filtri diversi si combinano in AND, i valori dello stesso filtro in OR.
- Le stesse condizioni valgono per i frammenti e per le note.
- Documenti o categorie inesistenti danno 422, e così un intervallo di date invertito.
- Se con i filtri non si trova nulla, la risposta è `no_sources` e Ollama non viene chiamato.
- `Message.filters` conserva solo i filtri impostati.

`GET /documents/facets` restituisce autori e tag dei documenti `ready`, con il numero di documenti per ciascuno. Gli autori che differiscono solo per maiuscole o spazi contano come uno. L'interfaccia li propone nel pannello dei filtri, dove si può anche scrivere un valore che non compare.

## Note per l'AI e conflitti tra note

Le note aggiungono informazioni che nel file mancano, per esempio "i prezzi sono IVA esclusa" (FR-META-005). Sono di due tipi:

- **Nota principale:** una per documento, nella colonna `documents.ai_notes`, modificabile con i metadati.
- **Note aggiuntive:** tabella `document_notes`, gestite da `services/notes.py`, ognuna con autore e data. Chiunque può aggiungerne. Il testo lo modifica solo l'autore, nemmeno un amministratore. Le eliminano l'autore e gli amministratori.

Le note sono indicizzate da colonne calcolate, quindi valgono appena salvate: niente worker né reindicizzazione.

**Nel contesto.** Le note dei documenti usati entrano fino a 1/`NOTES_SHARE` (un terzo) del contesto: prima le principali, poi le più recenti. Se di un documento si trovano solo note, si aggiungono i suoi primi `LEADING_CHUNKS` (3) frammenti, così la nota ha il testo a cui riferirsi.

Nel prompt le note sono in ordine cronologico, con la data di scrittura nell'attributo `scritta_il`: accanto a "nota" il modello la scambiava per l'inizio di validità. Il modello deve applicarle alla voce interessata invece di elencarle in fondo.

**Conflitti** (`services/note_conflicts.py`). Prima della risposta, le note dello stesso documento si confrontano a coppie, con chiamate separate a Ollama.

- Ogni chiamata può rispondere con una sola parola: `conflitto`, `aggiornamento` o `compatibili`. È vincolata con il `format` di Ollama, tramite `GenerationOptions.choices`.
- Ogni confronto dura circa 1 s. Se ne fanno al massimo `MAX_NEW_COMPARISONS` (8) nuovi per domanda.
- L'esito resta in memoria nel processo, quindi si paga solo alla prima domanda dopo una modifica.

Poi l'applicazione scrive nel prompt la regola giusta:

| Esito | Regola nel prompt |
| --- | --- |
| `conflitto` | segnalarlo e riportare il valore secondo ciascuna nota |
| `aggiornamento` | vale la nota più recente |
| `compatibili` | applicare tutte le note alle voci (`APPLY_NOTES`) |

Il confronto è separato dalla risposta perché, se si chiedeva al modello di trovare i conflitti mentre rispondeva, li inventava o fondeva i valori. Le formulazioni di queste regole sono state misurate sul modello reale: se si cambiano vanno rimisurate.

Il testo delle note non finisce né nei log né nel registro di audit.

## Utenti, ruoli e sicurezza

**Utenti e ruoli** (FR-AUTH-004). I ruoli sono `user`, `editor` e `admin`. Il primo amministratore si crea con `python -m chatbot_aziendale.cli create-admin`; gli altri utenti li crea un amministratore da `/users`. Il ruolo si cambia con `PATCH /users/{id}` oppure con `python -m chatbot_aziendale.cli set-role --username <nome> --role editor`; il cambio invalida i token già emessi.

| Azione | `user` | `editor` | `admin` |
| --- | --- | --- | --- |
| Consultare documenti e categorie, scaricare, fare domande | sì | sì | sì |
| Caricare documenti | no | sì | sì |
| Modificare metadati, eliminare, reindicizzare, aggiungere note | no | solo i propri documenti | tutti |
| Modificare il testo di una nota aggiuntiva | no | solo le proprie | solo le proprie |
| Eliminare una nota aggiuntiva | no | solo le proprie | tutte |
| Creare, modificare, eliminare categorie | no | no | sì |
| Vedere `error_detail` di un errore di indicizzazione | no | no | sì |
| Gestire gli utenti, leggere `/metrics` | no | no | sì |

**Usare l'account di un altro utente.** `POST /users/{id}/impersonate` (solo admin) restituisce un token per l'utente indicato, con i suoi permessi. Non vale verso un altro admin (403) né verso un account disattivato (409). Ogni accesso è registrato nell'audit (`user.impersonate`) e il token porta l'id dell'admin nel claim `imp`. Il token dell'admin resta valido: il frontend lo conserva per il ritorno.

Le regole stanno in `services/permissions.py` (dipendenze `EditorDep` e `AdminDep` nei router); il frontend ne ha una copia in `src/auth/permissions.ts` solo per nascondere le azioni non consentite.

**Protezioni.**

- **Password.** Si salvano solo come hash Argon2id (`pwdlib`) e si verificano con la funzione della libreria. Il calcolo gira con `anyio.to_thread.run_sync`, per non bloccare l'event loop. Nei modelli Pydantic sono `SecretStr`.
- **Token.** JWT (`pyjwt`) con scadenza `JWT_EXPIRE_MINUTES` (60).
- **File.** Si scaricano solo da `GET /documents/{id}/content`, che richiede l'autenticazione.
- **Log.** Mai password, hash, token o testo dei documenti.
- **Audit.** Le operazioni sensibili (accesso, caricamento, modifica, eliminazione, gestione utenti) si registrano in `audit_logs` con `services.audit.record(...)` prima del commit.

**Limiti di frequenza** (`core/rate_limit.py`, libreria `limits`). Oltre il limite l'API risponde 429 con `Retry-After`.

| Limite | Valore di default | Variabile |
| --- | --- | --- |
| Tutte le API tranne health e metriche, per IP | 300 al minuto | `RATE_LIMIT_DEFAULT` |
| Tentativi di accesso, per IP | 10 al minuto | `RATE_LIMIT_LOGIN` |
| Caricamenti, per utente | 20 al minuto | `RATE_LIMIT_UPLOAD` |
| Domande alla chat, per utente | 10 al minuto | `RATE_LIMIT_CHAT` |

## Osservabilità e affidabilità

- **Health check.** `GET /health` riporta lo stato di database, storage, indice, worker e Ollama, con esito complessivo `ok` o `degraded`. `GET /health/live` dice solo se il processo risponde. I controlli stanno in `services/monitoring.py` e sono condivisi con le metriche.
- **Battito del worker.** Ogni worker scrive un battito in `worker_heartbeats` ogni `WORKER_HEARTBEAT_INTERVAL_S` (15 s) e cancella la sua riga quando si chiude. È considerato attivo se l'ultimo battito è più recente di `WORKER_HEARTBEAT_TIMEOUT_S` (60 s), misurato con l'orologio del database. Su SIGINT o SIGTERM finisce il lavoro in corso; pm2 gli concede 30 s.
- **Metriche.** `GET /metrics` in formato Prometheus, con un registro per ogni istanza dell'app. Contiene richieste HTTP per rotta e durata, chiamate al modello con durata ed esito, documenti per stato e lunghezza della coda. I valori che stanno nel database si leggono al momento della richiesta, quindi descrivono anche il worker.
- **Log.** JSON su una riga. `RequestIdMiddleware` assegna a ogni richiesta un `request_id`, che compare nel log di accesso (con `user_id`) e nelle risposte di errore. Il worker usa `index-<id>-<tentativo>` per ogni lavoro. `InstrumentedLLMClient` scrive un log `llm_call` per ogni chiamata al modello.

## Configurazione

Tutte le impostazioni sono in `config.py` e si sovrascrivono da `.env`, che non va committato; il modello è `.env.example`. Le principali:

| Variabile | Default | Uso |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot` | database |
| `JWT_SECRET`, `JWT_EXPIRE_MINUTES` | (da impostare), 60 | firma e durata dei token |
| `STORAGE_DIR`, `MAX_UPLOAD_MB` | `./storage`, 50 | file caricati |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL` | `http://localhost:11434`, vuoto | endpoint e nome del modello |
| `OLLAMA_TEMPERATURE`, `OLLAMA_NUM_CTX`, `OLLAMA_THINK` | 0,1, 8192, `false` | parametri di generazione |
| `OLLAMA_TIMEOUT_S`, `OLLAMA_LOAD_TIMEOUT_S`, `OLLAMA_KEEP_ALIVE` | 60, 180, `30m` | tempi del modello |
| `RAG_TOP_K`, `RAG_MIN_SCORE`, `RAG_MAX_CONTEXT_CHARS` | 6, 0, 12000 | ricerca e contesto |
| `CHAT_HISTORY_TURNS`, `CHAT_MAX_QUESTION_CHARS` | 4, 4000 | chat |
| `CHUNK_SIZE_CHARS`, `CHUNK_OVERLAP_CHARS` | 1200, 150 | frammenti |
| `WORKER_*` | vedi `config.py` | coda, tentativi, battito |
| `RATE_LIMIT_*`, `METRICS_TOKEN` | vedi sopra | limiti e metriche |

## Test

```bash
uv run pytest                    # unitari + integrazione (integrazione saltati se Postgres è giù)
REQUIRE_DB=1 uv run pytest       # fallisce invece di saltare se manca il database
uv run ruff check . && uv run ruff format --check .
```

- **Unitari** (`tests/unit/`): nessun servizio esterno.
- **Integrazione** (`tests/integration/`): usano un Postgres dedicato (`TEST_DATABASE_URL`, database `chatbot_test`), ricreato da zero con le migrazioni, e una `STORAGE_DIR` temporanea.
- **Ollama non viene mai chiamato.** Lo sostituisce `FakeLLMClient` (`tests/fakes.py`), e un test verifica che nessuna richiesta esca verso host diversi da quello configurato (AC-016).
- **File di prova** generati al volo da `tests/samples.py`, niente binari nel repository.
