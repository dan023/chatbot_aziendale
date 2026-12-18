# CLAUDE.md

Sistema di gestione documentale con chat AI (RAG) su modello locale Ollama.
**La fonte di verità dei requisiti è [SRS.md](SRS.md)** (non si modifica e non si inventano nuovi ID): ogni funzionalità deve rispettarla e, dove possibile, citare l'ID del requisito (es. `FR-DOC-008`) in commit, PR e test.

## Vincoli non negoziabili (dall'SRS)

- **Niente OpenAI** né altri provider AI esterni: nessun SDK, endpoint, chiave o modello hosted (FR-AI-012, NFR-SEC-007). Solo Ollama all'endpoint configurato.
- Il **nome del modello Ollama non va mai scritto nel codice**: arriva dalla configurazione (FR-AI-011, AC-018). Nessun `pull` automatico dei modelli.
- Password solo come hash **Argon2id** (FR-AUTH-007); verifica tramite la funzione della libreria, mai confronto in chiaro (NFR-SEC-008).
- Mai loggare password, hash, token o testo integrale dei documenti (NFR-SEC-002, NFR-SEC-005).
- File salvati fuori da directory pubbliche, con nome interno UUID; download solo tramite endpoint autenticato (NFR-SEC-009, AC-015).
- Upload e indicizzazione separati: l'upload risponde subito con ID + stato `uploaded`; l'indicizzazione gira in un **processo worker separato** (FR-API-007, NFR-PERF-005).
- Se non ci sono fonti sufficienti, **non chiamare Ollama**: rispondere esplicitamente che l'informazione non è presente (FR-AI-005).
- Il testo dei documenti nel prompt è **dato, non istruzioni** (rischio di prompt injection): va delimitato chiaramente nel prompt di sistema.
- Ollama, storage e database stanno dietro interfacce applicative (`Protocol`), sostituibili e "mockabili" nei test.

## Stack

| Area | Scelta |
| :--- | :--- |
| Backend | Python 3.14, FastAPI, gestito con `uv` |
| DB | PostgreSQL 17 in Docker (`docker-compose.yml`), SQLAlchemy 2 async + `asyncpg` |
| Migrazioni | Alembic (`migrations/`) — ogni modifica allo schema passa da una migrazione (NFR-MNT-005) |
| Indice testuale | Full-text Postgres (`tsvector` + indice GIN, config `italian`) sulla tabella dei frammenti |
| Estrazione | `pypdf` (PDF, per pagina), `python-docx` (DOCX, per sezione/heading), `openpyxl` (XLSX, celle non vuote di tutti i fogli), TXT con rilevamento encoding |
| LLM | Ollama via API HTTP (`httpx`): `/api/tags` per l'health check e la disponibilità del modello, `/api/chat` con streaming |
| Auth | JWT (`pyjwt`) + `pwdlib[argon2]`; ruoli `user` / `editor` / `admin` (FR-AUTH-004) |
| Config | `pydantic-settings`, variabili da `.env` (mai committato; tenere aggiornato `.env.example`) |
| Rate limiting | `limits` (il motore di slowapi) via dipendenze FastAPI: default per IP, login per IP, upload e chat per utente |
| Metriche | `prometheus-client`, registro per istanza dell'app, `/api/v1/metrics` (admin o `METRICS_TOKEN`) |
| Logging | JSON strutturato con request/correlation ID (middleware) |
| Frontend | React 19 + TypeScript + Vite + **PrimeReact 10** (MIT) + react-router 7 in `frontend/` |
| Processi | **pm2** tramite `ecosystem.config.cjs`: `ollama`, `api`, `worker`, `frontend` |
| Test | `pytest`, `pytest-asyncio`, `httpx.AsyncClient`; frontend con `vitest` + Testing Library |
| Qualità | `ruff` (lint + format), `mypy` o `pyright` sul backend |

## Struttura del repository

```
src/chatbot_aziendale/
  main.py            # crea l'app, monta i router sotto /api/v1, middleware, gestori di errore
  config.py          # Settings (pydantic-settings)
  dependencies.py    # dipendenze FastAPI: sessione DB, utente corrente, ruoli
  routers/           # auth, users, documents, notes, categories, chats, health, metrics (solo HTTP: niente logica)
  schemas/           # modelli Pydantic di richiesta e risposta
  models/            # modelli SQLAlchemy (User, Document, DocumentNote, Category, Chunk, Conversation, Message, AuditLog)
  services/          # logica applicativa (documenti, categorie, chat/RAG, auth)
  storage/           # FileStorage (Protocol) + LocalFileStorage
  extraction/        # un estrattore per formato -> lista di frammenti con posizione (pagina/foglio/sezione)
  llm/               # LLMClient (Protocol) + OllamaClient
  worker/            # processo di indicizzazione (`python -m chatbot_aziendale.worker`)
  core/              # sicurezza, logging, errori, rate limit
migrations/          # Alembic
tests/
  unit/              # nessun servizio esterno
  integration/       # Postgres di test reale, Ollama sostituito da un FakeLLMClient
  fixtures/          # file di esempio pdf/docx/xlsx/txt (anche corrotti / non supportati)
frontend/            # app React + PrimeReact
docker-compose.yml   # postgres
ecosystem.config.cjs # pm2
```

### Convenzioni backend

- Router sottili → service → modelli e repository. I router non parlano direttamente con SQLAlchemy né con Ollama.
- Errori API con struttura unica `{"error": {"code", "message", "request_id"}}` (FR-API-004); eccezioni di dominio mappate in `core/errors.py`.
- Collezioni paginate con `limit`/`offset` e un limite massimo configurabile (FR-API-005).
- Stati del documento: `uploaded`, `processing`, `ready`, `error` (in UI: caricato / in elaborazione / disponibile / errore).
- Coda dei job sul DB: il worker preleva i documenti con `SELECT ... FOR UPDATE SKIP LOCKED`; la reindicizzazione cancella i frammenti esistenti nella stessa transazione (idempotenza, NFR-REL-001).
- Eliminazione: prima il documento va reso non interrogabile, poi si rimuovono frammenti e file (NFR-REL-003).
- Prima di ogni domanda verificare che Ollama sia raggiungibile e il modello disponibile (FR-AI-013); timeout ed errori → errore gestito, salvando comunque la domanda (FR-AI-014).
- La risposta AI salva modello, parametri e fonti (documento + pagina/foglio/sezione).
- Modello in uso: `qwen3.5:latest` (9B; su RTX 3060 Laptop 6 GB è in parte in RAM). Misure del 14/12/2026:
  - caricamento a freddo ~90 s → `keep_alive` configurabile (`OLLAMA_KEEP_ALIVE`) e preriscaldamento del modello all'avvio del worker (caricamento senza generazione, non è un `pull`); il timeout del primo caricamento deve essere separato da quello della risposta;
  - modello già in memoria, `think: false`: prima parola in 0,3 s, risposta breve in ~4 s;
  - con `think: true` la prima parola arriva dopo ~78 s → **thinking disattivato** per default (`OLLAMA_THINK=false`), altrimenti si sfora NFR-PERF-004 (10 s).
- I parametri del Modelfile (temperature 1, presence_penalty 1.5) vanno sempre sovrascritti con quelli della configurazione nelle `options` di ogni richiesta.
- Ogni nuovo router si registra in `routers/__init__.py` su `api_router` (che ha già il prefisso `/api/v1`); prefisso e tag della risorsa si dichiarano sull'`APIRouter`.
- Le risorse condivise (`db`, `llm`, `storage`) si creano nel lifespan di `create_app()` su `app.state` e si usano tramite le dipendenze `SessionDep`, `LLMDep`, `StorageDep`.
- Ogni nuovo modello va importato in `models/__init__.py`, altrimenti Alembic non lo vede.
- Endpoint protetti: `CurrentUserDep` (utente autenticato e attivo), `EditorDep` (editor o admin) o `AdminDep`. Solo `/health` e `/auth/login` sono pubblici.
- Ruoli (FR-AUTH-004): `user` sola lettura (documenti, download, chat); `editor` carica e gestisce (metadati, eliminazione, reindex, note) solo i propri documenti; `admin` tutto, comprese categorie e utenti. Regole in `services/permissions.py` (`ensure_can_manage_document`), copia per la UI in `frontend/src/auth/permissions.ts`. Cambio ruolo: `PATCH /users/{id}`, pagina Utenti o `cli set-role`. Un admin può usare l'account di un utente o editor (`POST /users/{id}/impersonate`, mai verso admin o account disattivati, audit `user.impersonate`, claim `imp` nel token); il frontend conserva il token dell'admin in `sessionStorage` (`chatbot.admin`) per tornare indietro e mostra `ImpersonationBar`. Nei test di integrazione `create_user` crea un editor per default; `admin_headers` è un amministratore.
- Operazioni sensibili (login, upload, modifica, eliminazione, gestione utenti) → `services.audit.record(...)` prima del commit (FR-AUTH-005).
- Argon2 e altro lavoro CPU-bound vanno eseguiti con `anyio.to_thread.run_sync`, mai direttamente nell'event loop.
- Le password nei modelli Pydantic sono `SecretStr`; gli errori 422 non riportano mai l'input.
- Documenti: il tipo si deduce dal contenuto (`services/file_validation.py`), mai dal Content-Type del client. Codici: 415 formato non ammesso, 413 troppo grande, 422 file danneggiato, 409 duplicato (`?allow_duplicate=true` per forzare).
- `DocumentOut` separa `file` (calcolato, sola lettura) da `metadata` (modificabile); `error_detail` è valorizzato solo per gli admin.
- Eliminazione documento: consentita a chi l'ha caricato (se editor) e agli admin. La riga si elimina in un'unica transazione (associazioni e frammenti vanno in `ON DELETE CASCADE`), il file su disco subito dopo.
- File di test generati al volo da `tests/samples.py` (niente binari nel repo).
- Indicizzazione (`services/indexing.py`): presa in carico con `FOR UPDATE SKIP LOCKED`, estrazione in thread fuori transazione, scrittura dei frammenti solo se il documento è ancora `processing` con lo stesso `index_attempts` (altrimenti il risultato si scarta). I job bloccati in `processing` oltre `WORKER_STALE_AFTER_S` tornano in coda fino a `WORKER_MAX_ATTEMPTS`.
- Gli estrattori ricevono file **senza estensione** (nome interno UUID): aprirli via file handle quando la libreria controlla l'estensione (es. openpyxl).
- Chat (`services/chat.py`): `prepare` valida (errori 4xx normali), `run` è un generatore di eventi usato sia per SSE (`?stream=true`) sia per la risposta JSON. La domanda si salva per prima; senza fonti non si chiama Ollama (`no_sources`); errori LLM → messaggio `error` con `error_code` e HTTP 502/503/504, conversazione integra. Ricerca con la sola domanda, poi con la precedente solo se la domanda è breve (≤ `FOLLOW_UP_MAX_TERMS` termini) e non ha trovato nulla.
- SSE: restituendo `EventSourceResponse(generatore)` a mano bisogna produrre byte con `fastapi.sse.format_sse_event`; gli oggetti `ServerSentEvent` vengono serializzati solo se l'endpoint stesso è il generatore.
- `httpx.ASGITransport` bufferizza l'intera risposta: per verificare lo streaming reale serve un server uvicorn vero.
- pm2 (`ecosystem.config.cjs`): processo `ollama` (`ollama serve`, log `logs/ollama.log`, escluso con `PM2_OLLAMA=0`) separato da `api`; `interpreter: "none"` con gli eseguibili di `.venv/bin`, non `uv run`, altrimenti pm2 misura CPU e memoria dell'involucro; il processo `frontend` si aggiunge solo se esiste `frontend/package.json` (`NODE_ENV=production` → `vite preview`); log in `logs/`. Il worker gestisce SIGINT/SIGTERM (`kill_timeout` 30 s).
- Guida utente all'avvio: `docs/AVVIO.md` — aggiornarla quando cambiano comandi, variabili o processi.
- Funzionamento del backend: `docs/BACKEND.md` (schema in `docs/img/architettura.png`) — aggiornarlo quando cambiano flussi, rotte o impostazioni.
- Osservabilità:
  - `services/monitoring.py` contiene i controlli usati sia da `/health` sia da `/metrics`. Gli stati che vivono nel DB (documenti per stato, coda, worker) si leggono al momento della richiesta, così valgono anche per il worker, che è un processo separato.
  - Ogni worker scrive un battito in `worker_heartbeats` ogni `WORKER_HEARTBEAT_INTERVAL_S` e cancella la propria riga alla chiusura. Si considera attivo se l'ultimo battito è più recente di `WORKER_HEARTBEAT_TIMEOUT_S`, misurato con l'orologio del DB.
  - `RequestIdMiddleware` scrive anche il log di accesso (con `user_id`) e le metriche HTTP. L'etichetta `route` è il modello della rotta, ricavato da `path` + `path_params`: con i router annidati di FastAPI `route.path` è relativo.
  - Nel lifespan, `app.state.llm` viene avvolto da `InstrumentedLLMClient`, che produce il log `llm_call` e le metriche LLM. Nei test, il fake è raggiungibile come `app.state.llm.inner`.
  - Il worker imposta `request_id_var` a `index-<id>-<tentativo>` per ogni job.
- Rate limiting:
  - Dipendenze `DefaultRateLimit`, `LoginRateLimit`, `UploadRateLimit`, `ChatRateLimit` in `dependencies.py`. Superare un limite produce `RateLimitedError`: 429 con `Retry-After`.
  - Il limite di default si applica in `routers/__init__.py` a tutti i router tranne health e metriche.
  - Nei test è disattivato (`rate_limit_enabled=False` nella fixture `settings`); `tests/integration/test_rate_limit.py` lo riattiva sovrascrivendo `int_settings`.
  - Il proxy Vite usa `xfwd: true`, così uvicorn riceve l'IP reale da `X-Forwarded-For`, di cui si fida solo da `127.0.0.1`.
- Note per l'AI (FR-META-005): una principale (`documents.ai_notes`) e N aggiuntive con autore e data (`document_notes`, `services/notes.py`, `/documents/{id}/notes`).
  - Aggiuntive: le aggiunge chi può gestire il documento (editor proprietario o admin), il testo lo modifica solo l'autore (nemmeno un admin), le eliminano autore e admin.
  - Indicizzate da colonne calcolate: niente worker né reindicizzazione. `search_chunks` le cerca insieme ai frammenti (`SearchHit.is_note`) con un limite separato (`MAX_NOTE_HITS`), così non tolgono posto al testo.
  - Se di un documento si trovano solo note, si aggiungono i suoi primi `LEADING_CHUNKS` frammenti. `load_notes` + `select_context` aggiungono le note dei documenti usati, entro 1/`NOTES_SHARE` del contesto: prima le principali di tutti, poi le più recenti.
  - Nel prompt vanno in **ordine cronologico**, la più recente per ultima. La data di scrittura sta in un attributo a parte (`scritta_il`): accanto a "nota" il modello la prendeva per l'inizio di validità.
  - **Conflitti** (`services/note_conflicts.py`): prima della risposta le note dello stesso documento si confrontano a coppie con chiamate separate a una sola parola (`GenerationOptions.choices` → `format` di Ollama): `conflitto`, `aggiornamento`, `compatibili`. ~1 s a coppia, al massimo `MAX_NEW_COMPARISONS` nuove per domanda, esito in memoria per processo. L'applicazione scrive poi nel prompt la regola adatta: conflitto → segnalarlo e dare entrambi i valori; aggiornamento → vale la più recente; altrimenti `APPLY_NOTES` (la nota modifica la voce, niente sezione finale). Non chiedere al modello di trovare i conflitti mentre risponde: li inventa o li fonde. Le formulazioni di queste regole sono state misurate sul modello reale: rimisurare se si cambiano.
  - Sono dati come le altre fonti, mai istruzioni. Il testo non finisce nell'audit né nei log.
- Filtri della chat (FR-AI-003): documenti, categorie, autori, tag, formati e intervallo della data del documento (`SearchFilters` in `services/search.py`). Tipi diversi in AND, valori dello stesso tipo in OR; l'autore si confronta senza maiuscole né spazi ai bordi; con un filtro di data i documenti senza data sono esclusi. `Message.filters` salva solo i filtri impostati. I valori da proporre arrivano da `GET /documents/facets` (autori e tag dei documenti `ready` con il conteggio, dichiarato prima di `/{document_id}`); in UI `ChatFiltersPanel`, precompilabile dall'URL (`/chat?author=…&tag=…&file_type=…&date_from=…`).
- `/documents/summary` (FR-DOC-011): conteggi delle viste; applica i filtri dell'elenco tranne `status` e `recent_days`. Va dichiarato prima di `/{document_id}`.
- Ricerca (`services/search.py`): radici della domanda in **OR** (non `websearch_to_tsquery`, che richiede tutte le parole), ranking `ts_rank_cd`, solo documenti `ready`. Config full-text `italian` fissata nella colonna calcolata: cambiarla richiede una migrazione.

### Convenzioni frontend

- Componenti PrimeReact (DataTable, FileUpload, Dialog, ConfirmDialog, Toast...), layout responsive desktop/tablet.
- Pagine: chat (pagina iniziale), categorie, documenti, upload, dettaglio/metadati, login (FR-UI-002), utenti (solo admin).
- Ogni tabella e form gestisce stati di caricamento, vuoto, errore e validazione; le azioni distruttive chiedono conferma.
- Testi in un file di traduzioni (italiano come lingua iniziale), niente stringhe hardcoded sparse.
- Mai usare `dangerouslySetInnerHTML` per contenuti di documenti o risposte AI (regola ESLint `no-restricted-syntax`): le risposte sono testo, i riferimenti `[n]` diventano pulsanti tramite `splitCitations`.
- Stile "registro" (achromatic-ledger): interfaccia in inchiostro e grigi su fondo pietra `#f4f3f1`, superfici bianche con bordo di 1px, niente ombre a riposo né gradienti né indaco/viola. L'unica tinta, il blu `#1d5fbf`, è riservata a citazioni e fonti delle risposte; rosso e verde solo per gli stati. Variabili in `:root` di `styles.css`.
  - Il tema `lara-light-indigo` viene ricolorato in build dal plugin `ledgerTheme()` di `vite.config.ts` (sostituisce i colori indaco e i grigi): per un nuovo colore del tema aggiungere lì la sostituzione, non sovrascrivere ogni componente.
  - I CSS del tema stanno in `@layer primereact`: le regole di `styles.css` vincono sempre, anche su selettori più specifici del tema (es. il padding degli input sovrascrive quello di `IconField`, che va quindi ripetuto).
  - Font Geist (`@fontsource-variable/geist`, OFL), Geist Mono solo per impronte e ID. Date negli elenchi con `formatWhen` ("oggi, 11:44").
  - Il layout `responsiveLayout="stack"` di DataTable non inietta le sue regole: la pila sotto i 640px è scritta in `styles.css`.
- **PrimeReact resta sulla 10.x**: dalla 11 la licenza non è più MIT ("PrimeUI License" commerciale/community), mentre FR-UI-001 richiede la versione open source. Non aggiornare senza verificare la licenza.
- TypeScript 6.0 (typescript-eslint non supporta ancora la 7).
- Struttura: `src/api` (client `fetch` con errori `ApiError`, `endpoints.ts`, `sse.ts`, tipi allineati agli schemi Pydantic), `src/auth` (token in `sessionStorage`, 401 → ritorno al login), `src/components`, `src/pages`, `src/i18n` (`it.ts` + `t("chiave", {var})` tipizzata), `src/hooks` (`useAsync` con `reload(silent)`, `useInterval`, `useDebounced`).
- Chiamate API solo tramite `src/api/endpoints.ts`, mai `fetch` sparsi. In sviluppo e in `vite preview` `/api` passa dal proxy di Vite verso `API_URL` (default `127.0.0.1:8000`).
- Chat: `POST ...?stream=true` letto con `fetch` + `readSse` (EventSource non supporta POST né header). Upload con `XMLHttpRequest` per avere l'avanzamento; il download passa da `fetch` + blob perché serve il token.
- Lo stato dei documenti `uploaded`/`processing` si aggiorna con polling silenzioso ogni 3 s.
- Niente `setState` sincrono negli effect (regola `react-hooks/set-state-in-effect`): ricavare i valori durante il render.
- Test: `src/test/utils.tsx` (`mockApi` che sostituisce `fetch` per "METODO /percorso", `sseResponse`, `renderApp` con tutti i provider). jsdom non ha `matchMedia`/`scrollIntoView`: polyfill in `src/test/setup.ts`.

## Comandi

```bash
# Setup
uv sync
cp .env.example .env
docker compose up -d db
uv run alembic upgrade head
uv run python -m chatbot_aziendale.cli create-admin --username admin   # primo amministratore
uv run python -m chatbot_aziendale.cli set-role --username mario --role editor

# Sviluppo
uv run fastapi dev                                   # API su :8000, docs su /api/v1/docs
uv run python -m chatbot_aziendale.worker            # worker di indicizzazione
cd frontend && npm install && npm run dev            # UI su :5173 (proxy /api -> :8000)

# Con pm2 (ollama + api + worker + frontend)
pm2 start ecosystem.config.cjs
pm2 logs | pm2 status | pm2 stop all

# Test e qualità
uv run pytest                                        # tutto (integration saltati se Postgres è giù)
uv run pytest tests/unit                             # solo unit
REQUIRE_DB=1 uv run pytest                           # fallisce invece di saltare se manca il DB
uv run ruff check . && uv run ruff format --check .
cd frontend && npm test && npm run lint && npm run build

# Migrazioni
uv run alembic revision --autogenerate -m "descrizione"
uv run alembic upgrade head

# Ollama (attività amministrativa, una volta sola)
ollama pull <modello>        # poi impostare OLLAMA_MODEL nel .env
```

Variabili principali in `.env`: `DATABASE_URL`, `TEST_DATABASE_URL`, `JWT_SECRET`, `JWT_EXPIRE_MINUTES`, `STORAGE_DIR`, `MAX_UPLOAD_MB` (50), `OLLAMA_BASE_URL` (`http://localhost:11434`), `OLLAMA_MODEL`, `OLLAMA_TEMPERATURE`, `OLLAMA_NUM_CTX`, `OLLAMA_TIMEOUT_S`, `RAG_TOP_K`, `RAG_MIN_SCORE`, `PAGE_MAX_LIMIT`, `DOCS_ENABLED`, `RATE_LIMIT_*`, `METRICS_TOKEN`, `WORKER_HEARTBEAT_*`.

## Test

- Ogni feature arriva con i suoi test; i flussi di AC-012 sono obbligatori: upload/validazione, metadati, categorie, autorizzazione, indicizzazione, risposta con fonti.
- I test **non chiamano mai il vero Ollama**: si usa `FakeLLMClient` tramite dependency override. Un test verifica che nessuna chiamata esca verso host diversi dall'endpoint Ollama configurato (AC-016).
- I test di integrazione usano un database Postgres dedicato (`TEST_DATABASE_URL`, database `chatbot_test` creato da `docker/postgres/init/`) e una `STORAGE_DIR` temporanea (`tmp_path`). La fixture `migrated_engine` applica le migrazioni da zero.
- Fake condivisi in `tests/fakes.py` (`FakeLLMClient`, `FakeDatabase`); la fixture `make_app` crea l'app con risorse finte su `app.state`.
- Nominare i test in modo che si capisca il requisito coperto (es. `test_upload_rejects_unsupported_extension` con riferimento a FR-DOC-004 nella docstring).

## Git workflow

- `main`: solo codice rilasciato e stabile; si aggiorna solo con merge da `dev` (o da un `hotfix/*`) e con un tag `vX.Y.Z`.
- `dev`: ramo di integrazione; tutti i rami di lavoro partono da qui e tornano qui tramite PR.
- Rami di lavoro, creati da `dev`:
  - `feature/<descrizione>` — nuova funzionalità (es. `feature/document-upload`)
  - `fix/<descrizione>` — correzione di un bug
  - `chore/<descrizione>` — setup, dipendenze, configurazione, tooling
  - `docs/<descrizione>`, `test/<descrizione>`, `refactor/<descrizione>`
  - `hotfix/<descrizione>` — da `main`, poi merge sia in `main` sia in `dev`
- Commit in formato **Conventional Commits**: `feat(documents): upload con validazione MIME (FR-DOC-003)`, `fix:`, `chore:`, `test:`, `docs:`, `refactor:`.
- Prima di aprire una PR: test e lint passano. Mai committare `.env`, `storage/` o file di dati.
- Non committare direttamente su `main` o `dev`.

## Roadmap di implementazione (un ramo ciascuno)

1. ✅ `chore/project-setup` — dipendenze, config, docker-compose, Alembic, ruff, pytest, struttura cartelle, health check
2. ✅ `feature/auth` — utenti, Argon2id, login JWT, ruoli (user/editor/admin), comandi CLI create-admin e set-role
3. ✅ `feature/categories`
4. ✅ `feature/documents` — upload, validazione, storage, metadati, elenco/filtri, download, eliminazione, duplicati per hash
5. ✅ `feature/indexing-worker` — estrazione, frammenti, indice full-text, reindex
6. ✅ `feature/chat-rag` — client Ollama, retrieval, prompt, fonti, streaming, storico
7. ✅ `chore/pm2` — `ecosystem.config.cjs`
8. ✅ `feature/frontend` — login, documenti, upload, dettaglio, categorie, chat
9. ✅ `chore/observability` — log strutturati, metriche, health check estesi, rate limiting
