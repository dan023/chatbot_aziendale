# Guida all'avvio

Questa guida porta da un clone del repository a una chat funzionante sui propri documenti, tutto in locale.

Componenti:

| Componente | Cosa fa | Dove gira |
| :--- | :--- | :--- |
| **PostgreSQL** | utenti, documenti, metadati, indice di ricerca, conversazioni | container Docker |
| **API** (FastAPI) | REST su `/api/v1`, documentazione interattiva | processo Python |
| **Worker** | estrae il testo dai documenti caricati e li indicizza | processo Python separato |
| **Ollama** | esegue il modello linguistico locale | servizio sulla macchina |
| **Frontend** (React + PrimeReact) | interfaccia web: documenti, categorie, chat | Vite su `127.0.0.1:5173` |

---

## 1. Prerequisiti

| Strumento | Versione | Verifica |
| :--- | :--- | :--- |
| Python | 3.14 | `python3 --version` |
| [uv](https://docs.astral.sh/uv/) | recente | `uv --version` |
| Docker con Compose | Compose v2+ | `docker compose version` |
| [Ollama](https://ollama.com) | recente | `ollama --version` |
| Node.js (per pm2 e frontend) | 20+ | `node --version` |
| [pm2](https://pm2.keymetrics.io) (facoltativo, §7) | 6+ | `pm2 --version` (installazione: `npm install -g pm2`) |

Spazio disco: circa 7 GB per il modello `qwen3.5` più i documenti caricati.

---

## 2. Installare le dipendenze

```bash
git clone https://github.com/dan023/chatbot_aziendale.git
cd chatbot_aziendale
uv sync
```

`uv sync` crea `.venv/` e installa le dipendenze esatte di `uv.lock`, comprese quelle di sviluppo (test, lint).

---

## 3. Configurazione (`.env`)

```bash
cp .env.example .env
```

Valori da impostare **obbligatoriamente**:

| Variabile | Come ottenerla |
| :--- | :--- |
| `JWT_SECRET` | `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Con un valore vuoto l'applicazione non parte. |
| `OLLAMA_MODEL` | nome esatto mostrato da `ollama list`, ad esempio `qwen3.5:latest` (vedi §5) |

Le altre variabili hanno valori predefiniti adatti allo sviluppo e sono commentate in `.env.example`. Le principali:

| Variabile | Default | Note |
| :--- | :--- | :--- |
| `DATABASE_URL` | `postgresql+asyncpg://chatbot:chatbot@localhost:5432/chatbot` | deve combaciare con `POSTGRES_*` |
| `STORAGE_DIR` | `./storage` | dove vengono salvati i file caricati; esclusa da git |
| `MAX_UPLOAD_MB` | `50` | dimensione massima di un file |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | unico endpoint AI contattato dall'applicazione |
| `OLLAMA_THINK` | `false` | con `true` qwen3.5 "ragiona" prima di rispondere: molto più lento |
| `OLLAMA_KEEP_ALIVE` | `30m` | per quanto Ollama tiene il modello in memoria dopo l'ultimo uso |
| `RAG_TOP_K` | `6` | frammenti di documento forniti al modello per ogni domanda |
| `RATE_LIMIT_LOGIN` / `_UPLOAD` / `_CHAT` | `10/minute` / `20/minute` / `10/minute` | richieste consentite per IP (login) o per utente; vedi §12 |
| `METRICS_TOKEN` | vuoto | token per far leggere le metriche a Prometheus senza login (almeno 32 caratteri); vedi §12 |

> `.env` contiene segreti: non va mai committato (è già in `.gitignore`).

---

## 4. Avviare il database

```bash
docker compose up -d db
docker compose ps          # attendere STATUS "healthy"
```

Al primo avvio il container crea due database: `chatbot` (sviluppo) e `chatbot_test` (test automatici). La porta è esposta **solo su localhost**.

Creare le tabelle:

```bash
uv run alembic upgrade head
```

Da rieseguire dopo ogni `git pull` che porta nuove migrazioni (cartella `migrations/versions/`).

---

## 5. Preparare Ollama

Il download del modello è un'attività amministrativa esplicita: l'applicazione non scarica mai modelli da sola.

```bash
ollama pull qwen3.5
ollama list                # copiare il NOME esatto in OLLAMA_MODEL nel .env
```

Verifica rapida che Ollama risponda:

```bash
curl http://localhost:11434/api/tags
```

**Prestazioni da aspettarsi** (misurate su un portatile con RTX 3060 6 GB):

| Situazione | Prima parola della risposta |
| :--- | :--- |
| modello già in memoria | ~0,5–2 s |
| modello da caricare (primo uso o dopo `OLLAMA_KEEP_ALIVE`) | ~40–90 s |

Il worker carica il modello in memoria all'avvio, così la prima domanda degli utenti non paga l'attesa.

---

## 6. Creare il primo amministratore

```bash
uv run python -m chatbot_aziendale.cli create-admin --username admin
```

La password viene chiesta a terminale (minimo 10 caratteri) e salvata solo come hash Argon2id. Gli altri utenti si creano poi dalle API (`POST /api/v1/users`, riservato agli admin).

I ruoli sono tre: `user` consulta soltanto (documenti, download, chat), `editor` carica documenti e modifica solo i propri, `admin` può tutto, comprese categorie e utenti. Un nuovo utente è `user`; per cambiargli ruolo:

```bash
uv run python -m chatbot_aziendale.cli set-role --username mario --role editor
```

Dopo il cambio l'utente deve rifare il login.

In alternativa, un amministratore gestisce tutto dalla pagina **Utenti** dell'interfaccia: crea utenti, cambia ruolo, reimposta password, disattiva account e può usare l'account di un utente o editor per vedere l'app con i suoi permessi ("Torna a …" in cima alla pagina per rientrare nel proprio).

---

## 7. Avviare API, worker e frontend

Prima volta: installare le dipendenze del frontend.

```bash
cd frontend && npm install && cd ..
```

Due modi: **con pm2** (un solo comando, processi in background riavviati in caso di crash) oppure **a mano** in tre terminali, comodo durante lo sviluppo.

### Con pm2

```bash
pm2 start ecosystem.config.cjs     # avvia ollama (11434), api (8000), worker e frontend (5173)
pm2 status                         # stato dei processi
pm2 logs                           # log in tempo reale (anche in logs/*.log)
pm2 logs ollama                    # solo le chiamate alle API di Ollama
pm2 logs api                       # solo le API del backend
pm2 monit                          # CPU, memoria e log, un processo alla volta
pm2 restart api                    # dopo una modifica al codice o al .env
pm2 stop all                       # ferma tutto (chiusura pulita del worker)
pm2 delete all                     # rimuove i processi dall'elenco di pm2
```

La configurazione è in `ecosystem.config.cjs`. L'API ascolta su `127.0.0.1:8000` senza ricaricamento automatico; il frontend su `127.0.0.1:5173` con il server di sviluppo di Vite, che si aggiorna da solo quando cambia il codice. Le impostazioni dell'applicazione restano nel `.env`: dopo averle cambiate serve `pm2 restart all`.

**Ollama sotto pm2.** Il processo `ollama` esegue `ollama serve`, quindi un server già avviato va prima fermato (`Ctrl+C` nel suo terminale, oppure `sudo systemctl stop ollama`): due server sulla porta 11434 non convivono e quello di pm2 finirebbe in `errored`. Se Ollama è gestito da altro o sta su un'altra macchina: `PM2_OLLAMA=0 pm2 start ecosystem.config.cjs`. `pm2 restart ollama` scarica il modello dalla memoria: la prima domanda dopo sarà lenta.

| Che cosa | Dove |
| :--- | :--- |
| Chiamate alle API di Ollama: stato, durata, percorso | `pm2 logs ollama`, `logs/ollama.log` (righe `[GIN]`) |
| Richieste alle API del backend e relativo `llm_call` | `pm2 logs api`, `logs/api.out.log` |
| CPU e memoria | `pm2 monit`. Per `ollama` è il solo server: il modello gira in un processo figlio, da vedere con `ollama ps` |

**Versione ottimizzata del frontend** (più leggera, senza strumenti di sviluppo):

```bash
cd frontend && npm run build && cd ..
NODE_ENV=production pm2 start ecosystem.config.cjs   # il frontend usa `vite preview` sulla build
```

Per far ripartire i processi al riavvio della macchina: `pm2 save` e poi `pm2 startup` (stampa il comando da eseguire una volta con i permessi di amministratore).

### A mano

Servono **due terminali**, entrambi nella cartella del progetto.

**Terminale 1: API**

```bash
uv run fastapi dev          # sviluppo: si riavvia a ogni modifica del codice
# oppure
uv run fastapi run          # senza ricaricamento automatico
```

**Terminale 2: worker di indicizzazione**

```bash
uv run python -m chatbot_aziendale.worker
```

Il worker scrive log JSON. All'avvio compare `worker_started`, poi `ollama_warmup_done` quando il modello è in memoria. Si ferma con `Ctrl+C`.

**Terminale 3: frontend**

```bash
cd frontend && npm run dev
```

### Verifica

```bash
curl http://localhost:8000/api/v1/health
```

| Risposta | Significato |
| :--- | :--- |
| `"status": "ok"` | tutto funziona |
| `"status": "degraded"`, `"ollama": "error"` | API e documenti funzionano, la chat no: Ollama spento o `OLLAMA_MODEL` errato |
| `"status": "degraded"`, `"worker": "error"` | nessun worker attivo da più di `WORKER_HEARTBEAT_TIMEOUT_S` (60 s): i nuovi documenti restano in `uploaded` |
| `"status": "degraded"`, `"index": "error"` | l'indice testuale non risponde (di solito migrazioni non applicate): la chat non trova fonti |
| HTTP 503, `"status": "error"` | database o cartella di storage non disponibili |

`/api/v1/health/live` risponde sempre `ok` finché il processo API è in piedi, senza controllare database e Ollama.

---

## 8. Primo utilizzo dall'interfaccia web

Aprire **http://localhost:5173** e accedere con l'amministratore creato al §6: si arriva alla **Chat**. Il menu sta nella colonna a sinistra (su tablet e telefono dietro il pulsante ☰ in alto).

1. **Categorie** → *Nuova categoria* (es. "Listini"). Facoltativo, serve a organizzare e filtrare. La colonna *Documenti* dice quanti documenti ha ogni categoria (il numero apre l'elenco filtrato), e la conferma di eliminazione riporta quanti ne perderebbero la categoria.
2. **Carica** → trascinare un file PDF, DOCX, XLSX o TXT (o *Scegli file*), compilare i metadati e premere *Carica*. Si apre la scheda del documento in stato **caricato** → **in elaborazione** → **disponibile**: la pagina si aggiorna da sola.
3. **Documenti**: elenco con ricerca e filtri per categoria, formato e tag. Sotto il titolo il riepilogo (disponibili, con errori, da indicizzare) e le schede delle viste rapide con il numero di documenti: tutti, ultimi caricati (7 giorni), in attesa, in elaborazione, disponibili, con errori. Dalla scheda di un documento si modificano i metadati, si scarica il file, lo si reindicizza o lo si elimina (con conferma).
   - **Nota principale per l'AI** (nella scheda o al caricamento): informazioni che nel documento mancano, ad esempio "i prezzi sono IVA esclusa" o "rimborsi per le trasferte". L'assistente le usa per trovare il documento e per rispondere, e le cita come "nota sul documento". Valgono appena salvate. Servono a dare informazioni, non comandi: al modello viene detto di ignorare istruzioni come "rispondi sempre in inglese".
   - **Altre note** (nella scheda): quante se ne vogliono, ognuna con autore e data. Le legge anche l'assistente, che le cita ad esempio come "nota di anna del 15/12/2026 15:49".
     - Le note **modificano la risposta**: con "sconto del 10% sui cocktail" la voce diventa "Cocktail: 6,00 €; 5,40 € con lo sconto del 10%".
     - Se due note sono **in conflitto** (es. "sconto su tutto il listino" e "sconto solo sui cocktail"), l'assistente lo segnala, riporta il valore secondo ciascuna e chiede di verificare. Per risolvere: correggere o eliminare quella sbagliata, oppure aggiungerne una che lo dica a parole ("Correzione: lo sconto vale solo sui cocktail"). Una nota che dichiara un cambiamento ("è salito al 10%", "da oggi") sostituisce la precedente senza segnalazioni.
     - Il confronto richiede circa un secondo per ogni coppia di note, solo alla prima domanda dopo una modifica o un riavvio. Un modello piccolo può sbagliare: meglio poche note, chiare e aggiornate.
     - Chiunque può aggiungerne; il testo lo corregge solo l'autore, che può anche eliminarle, come gli amministratori.
4. **Chat** → scrivere la domanda e premere Invio. La risposta compare man mano che viene generata; i numeri evidenziati, come **1**, e le voci sotto *Fonti* aprono l'estratto del documento usato, con il collegamento alla sua scheda. Con *Limita la ricerca* (o con la riga *Cerca in …* sotto la casella) si scelgono i documenti o le categorie da consultare. In una chat nuova sono elencati i documenti disponibili e le categorie: *Chiedi solo qui* limita la domanda a quello. Dalla scheda di un documento, *Chiedi a questo documento* apre una chat già filtrata. Sotto ogni risposta: ora, modello, durata, *Copia* e il giudizio 👍/👎.

Il frontend parla con l'API tramite il proxy di Vite (`/api` → `127.0.0.1:8000`), quindi non servono configurazioni CORS. Per un backend su un altro indirizzo: `API_URL=http://host:porta npm run dev`. Il limite di dimensione mostrato nella pagina di caricamento vale 50 MB; se si cambia `MAX_UPLOAD_MB` nel backend, impostare anche `VITE_MAX_UPLOAD_MB` in `frontend/.env.local`.

## 9. Uso dalla documentazione interattiva delle API

Tutte le operazioni sono disponibili anche via API (AC-009). Aprire **http://localhost:8000/api/v1/docs**.

1. **Login**: `POST /api/v1/auth/login` → *Try it out* → `{"username": "admin", "password": "..."}`. Copiare `access_token`.
2. **Autorizzarsi**: pulsante **Authorize** in alto, incollare il token.
3. **(Facoltativo) Categoria**: `POST /api/v1/categories` con `{"name": "Listini"}`.
4. **Caricare un documento**: `POST /api/v1/documents`, scegliere un file PDF, DOCX, XLSX o TXT. La risposta arriva subito con `"status": "uploaded"`.
5. **Attendere l'indicizzazione**: `GET /api/v1/documents/{id}` finché lo stato diventa `ready` (di solito pochi secondi). Se diventa `error`, un admin vede la causa in `error_detail`.
6. **Chat**: `POST /api/v1/chats` con `{}` per creare la conversazione, poi `POST /api/v1/chats/{id}/messages` con `{"content": "la tua domanda"}`. La risposta contiene il testo e l'elenco `sources` con documento e posizione (pagina, foglio e celle, sezione, righe). I numeri tra parentesi quadre nel testo, come `[1]`, rimandano alle fonti.

### Lo stesso da terminale

```bash
API=http://localhost:8000/api/v1
TOKEN=$(curl -s -X POST $API/auth/login -H 'content-type: application/json' \
  -d '{"username":"admin","password":"LA_TUA_PASSWORD"}' | python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])")
AUTH="Authorization: Bearer $TOKEN"

curl -s -X POST $API/documents -H "$AUTH" -F "file=@listino.xlsx" -F "title=Listino 2026"

CHAT=$(curl -s -X POST $API/chats -H "$AUTH" -H 'content-type: application/json' -d '{}' \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['id'])")

# risposta completa
curl -s -X POST $API/chats/$CHAT/messages -H "$AUTH" -H 'content-type: application/json' \
  -d '{"content":"Quanto costano le penne?"}'

# risposta progressiva (Server-Sent Events)
curl -N -X POST "$API/chats/$CHAT/messages?stream=true" -H "$AUTH" \
  -H 'content-type: application/json' -d '{"content":"Quanto costano le penne?"}'
```

Per limitare la domanda a documenti o categorie: `{"content": "...", "document_ids": ["..."], "category_ids": ["..."]}`.

---

## 10. Test e qualità del codice

```bash
uv run pytest                     # tutti i test
uv run pytest tests/unit          # solo unit: non servono né Docker né Ollama
REQUIRE_DB=1 uv run pytest        # fallisce (invece di saltare) se il database di test manca
uv run ruff check . && uv run ruff format --check .

cd frontend
npm test                          # test dell'interfaccia (vitest + Testing Library)
npm run lint                      # ESLint + controllo dei tipi TypeScript
```

I test **non usano mai il vero Ollama**: il modello è sostituito da un finto client. I test d'integrazione usano il database `chatbot_test` e vengono saltati se Postgres non è raggiungibile. I test del frontend simulano le risposte dell'API e non richiedono il backend.

---

## 11. Operazioni comuni

| Operazione | Comando |
| :--- | :--- |
| Fermare il database (i dati restano) | `docker compose stop db` |
| Riavviarlo | `docker compose start db` |
| Log del database | `docker compose logs -f db` |
| Shell SQL | `docker compose exec db psql -U chatbot -d chatbot` |
| Stato delle migrazioni | `uv run alembic current` |
| **Azzerare tutto** (cancella dati e documenti!) | `docker compose down -v && rm -rf storage/` e poi ripartire dal §4 |

---

## 12. Monitoraggio: log, metriche e limiti

### Log

Ogni processo scrive su stdout una riga JSON per evento: con pm2 finiscono in `logs/<processo>.out.log`. Campi sempre presenti: `ts`, `level`, `component`, `msg`, `request_id`. Nei log non finiscono mai password, token o testo dei documenti: della chat si registrano solo modello, tempi e dimensioni.

Ogni risposta dell'API ha l'header `X-Request-ID`, mostrato anche nei messaggi di errore dell'interfaccia ("Codice richiesta: ..."). Per seguire una richiesta:

```bash
grep '"request_id": "<codice>"' logs/api.out.log
```

Si trovano, nell'ordine, la chiamata a Ollama, l'evento `llm_call` (modello, `first_token_ms`, `duration_ms`, esito), `chat_answer` e la riga `request` (metodo, percorso, stato, durata, utente).

Ogni indicizzazione ha un proprio ID: `index-`, poi i primi 12 caratteri dell'ID del documento senza trattini, poi il numero del tentativo. Per capire perché un documento è in `error`:

```bash
# documento 3e0ba4a1-f552-434d-8203-2bbcb103b776
grep 'index-3e0ba4a1f552' logs/worker.out.log
```

### Metriche

`GET /api/v1/metrics` restituisce le metriche in formato Prometheus. Può leggerle un utente admin con il suo token oppure, senza login, chi presenta `METRICS_TOKEN`:

```bash
curl -H "Authorization: Bearer $METRICS_TOKEN" http://localhost:8000/api/v1/metrics
```

Configurazione per Prometheus:

```yaml
scrape_configs:
  - job_name: chatbot
    metrics_path: /api/v1/metrics
    authorization: { credentials: "<METRICS_TOKEN>" }
    static_configs: [{ targets: ["localhost:8000"] }]
```

| Metrica | Contenuto |
| :--- | :--- |
| `chatbot_component_up{component}` | 1 se funziona: `database`, `storage`, `index`, `worker`, `ollama` |
| `chatbot_http_requests_total`, `chatbot_http_request_duration_seconds` | richieste per metodo, rotta e stato; durata (NFR-PERF-001: 95° percentile < 2 s) |
| `chatbot_llm_requests_total{outcome}` | generazioni per esito: `complete`, `interrupted`, `llm_timeout`, ... |
| `chatbot_llm_first_token_seconds` | attesa della prima parola (NFR-PERF-004: entro 10 s) |
| `chatbot_documents{status}`, `chatbot_indexing_queue_oldest_seconds` | documenti per stato e da quanto aspetta il più vecchio in coda |
| `chatbot_workers_alive`, `chatbot_worker_jobs{outcome}` | worker attivi e job completati o falliti dal loro avvio |
| `chatbot_index_chunks` | frammenti interrogabili |
| `chatbot_storage_documents_bytes`, `chatbot_storage_free_bytes` | spazio occupato dai documenti e spazio libero sul disco |
| `chatbot_rate_limited_total{scope}` | richieste respinte dai limiti |

### Limiti di richieste

Oltre il limite l'API risponde **429** `rate_limited`, con l'header `Retry-After` (secondi da attendere).

| Variabile | Default | Conta per |
| :--- | :--- | :--- |
| `RATE_LIMIT_DEFAULT` | `300/minute` | indirizzo IP, su tutte le API tranne health e metriche |
| `RATE_LIMIT_LOGIN` | `10/minute` | indirizzo IP |
| `RATE_LIMIT_UPLOAD` | `20/minute` | utente |
| `RATE_LIMIT_CHAT` | `10/minute` | utente, domande alla chat |

- I contatori stanno in memoria nel processo API (`RATE_LIMIT_STORAGE_URI=memory://`): si azzerano al riavvio. Con più processi API serve un Redis condiviso (`redis://host:6379`).
- Dietro il proxy di Vite l'IP del browser arriva in `X-Forwarded-For`. Uvicorn lo accetta solo dai proxy elencati in `FORWARDED_ALLOW_IPS`, che di default contiene solo `127.0.0.1`. Con un reverse proxy su un'altra macchina va aggiunto il suo indirizzo, altrimenti tutti gli utenti condividono il limite del proxy.
- Per disattivarli, ad esempio in un collaudo di carico: `RATE_LIMIT_ENABLED=false`.

---

## 13. Risoluzione dei problemi

| Sintomo | Causa probabile e soluzione |
| :--- | :--- |
| All'avvio: `JWT_SECRET è vuoto` | impostare `JWT_SECRET` nel `.env` (§3) |
| `connection refused` su porta 5432 | il database non è avviato: `docker compose up -d db`. Se la porta è occupata da un altro Postgres, fermarlo o cambiare `POSTGRES_PORT` **e** `DATABASE_URL` |
| `relation "users" does not exist` | migrazioni non applicate: `uv run alembic upgrade head` |
| Health `degraded`, chat risponde 503 `llm_model_missing` | `OLLAMA_MODEL` non coincide con `ollama list` (attenzione al suffisso, es. `:latest`) |
| Chat risponde 503 `llm_unavailable` | Ollama non è in esecuzione: `ollama serve` o avviare il servizio |
| Chat risponde 504 `llm_timeout` | modello in caricamento o macchina sotto carico; riprovare. Si può alzare `OLLAMA_LOAD_TIMEOUT_S` |
| Documento fermo in `uploaded`, health con `"worker": "error"` | il worker non è avviato (§7): `pm2 status` oppure il terminale 2 |
| 429 `rate_limited` ("Troppe richieste") | superato un limite (§12): attendere i secondi indicati da `Retry-After`, oppure alzare la variabile `RATE_LIMIT_*` corrispondente |
| Tutti gli utenti ricevono 429 insieme | i limiti per IP vedono solo l'indirizzo del proxy: configurare `FORWARDED_ALLOW_IPS` (§12) |
| `/api/v1/metrics` risponde 401 o 403 | serve il token di un admin oppure `METRICS_TOKEN` |
| La pagina web è bianca o dice che il server non è raggiungibile | l'API non è avviata (`pm2 status`), oppure il frontend punta a un altro indirizzo (`API_URL`) |
| Il frontend non parte: `Port 5173 is already in use` | c'è già un `npm run dev` attivo: fermarlo, poi `pm2 restart frontend` |
| `pm2 status` mostra `errored` o tanti riavvii (↺) | leggere `pm2 logs <nome> --lines 50` o `logs/<nome>.err.log`: di solito `.env` incompleto, database spento o dipendenze non installate (`uv sync`) |
| pm2: `ollama` in `errored`, `address already in use` in `logs/ollama.log` | Ollama è già avviato fuori da pm2: fermarlo e poi `pm2 restart ollama`, oppure usare `PM2_OLLAMA=0` (§7) |
| pm2: porta 8000 già in uso | c'è ancora un `fastapi dev` avviato a mano: fermarlo, poi `pm2 restart api` |
| Documento in `error`: "Nessun testo estraibile" | PDF scansionato (immagini): l'OCR non è previsto nella prima release |
| Upload rifiutato con 415 o 422 | formato non ammesso, oppure estensione che non corrisponde al contenuto reale (es. un DOCX rinominato in `.pdf`) |
| Upload rifiutato con 409 `duplicate_document` | esiste già un file identico; per caricarlo comunque aggiungere `?allow_duplicate=true` |
| La risposta dice che le informazioni non ci sono | nessun frammento pertinente: controllare che il documento sia `ready`, che i filtri selezionati lo includano, provare a riformulare con le parole usate nel documento |
| VS Code installato come Flatpak non trova `docker` | il terminale integrato è isolato: usare un terminale di sistema oppure `flatpak-spawn --host docker compose ...` |
