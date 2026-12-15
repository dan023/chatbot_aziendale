# Guida all'avvio

Questa guida porta da un clone del repository a una chat funzionante sui propri documenti, tutto in locale.

Componenti:

| Componente | Cosa fa | Dove gira |
| :--- | :--- | :--- |
| **PostgreSQL** | utenti, documenti, metadati, indice di ricerca, conversazioni | container Docker |
| **API** (FastAPI) | REST su `/api/v1`, documentazione interattiva | processo Python |
| **Worker** | estrae il testo dai documenti caricati e li indicizza | processo Python separato |
| **Ollama** | esegue il modello linguistico locale | servizio sulla macchina |

> Il **frontend** React/PrimeReact è il prossimo passo della roadmap: questa guida verrà aggiornata quando sarà disponibile. Nel frattempo si usa la documentazione interattiva delle API.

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

---

## 7. Avviare API e worker

Due modi: **con pm2** (un solo comando, processi in background riavviati in caso di crash) oppure **a mano** in due terminali, comodo durante lo sviluppo.

### Con pm2

```bash
pm2 start ecosystem.config.cjs     # avvia api (porta 8000) e worker
pm2 status                         # stato dei processi
pm2 logs                           # log in tempo reale (anche in logs/*.log)
pm2 logs worker                    # solo un processo
pm2 restart api                    # dopo una modifica al codice o al .env
pm2 stop all                       # ferma tutto (chiusura pulita del worker)
pm2 delete all                     # rimuove i processi dall'elenco di pm2
```

La configurazione è in `ecosystem.config.cjs`. L'API ascolta su `127.0.0.1:8000` senza ricaricamento automatico. Quando esisterà la cartella `frontend/`, pm2 avvierà anche il processo `frontend`. Le impostazioni dell'applicazione restano nel `.env`: dopo averle cambiate serve `pm2 restart all`.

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

### Verifica

```bash
curl http://localhost:8000/api/v1/health
```

| Risposta | Significato |
| :--- | :--- |
| `"status": "ok"` | tutto funziona |
| `"status": "degraded"`, `"ollama": "error"` | API e documenti funzionano, la chat no: Ollama spento o `OLLAMA_MODEL` errato |
| HTTP 503, `"status": "error"` | database o cartella di storage non disponibili |

---

## 8. Primo utilizzo dalla documentazione interattiva

Aprire **http://localhost:8000/api/v1/docs**.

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

## 9. Test e qualità del codice

```bash
uv run pytest                     # tutti i test
uv run pytest tests/unit          # solo unit: non servono né Docker né Ollama
REQUIRE_DB=1 uv run pytest        # fallisce (invece di saltare) se il database di test manca
uv run ruff check . && uv run ruff format --check .
```

I test **non usano mai il vero Ollama**: il modello è sostituito da un finto client. I test d'integrazione usano il database `chatbot_test` e vengono saltati se Postgres non è raggiungibile.

---

## 10. Operazioni comuni

| Operazione | Comando |
| :--- | :--- |
| Fermare il database (i dati restano) | `docker compose stop db` |
| Riavviarlo | `docker compose start db` |
| Log del database | `docker compose logs -f db` |
| Shell SQL | `docker compose exec db psql -U chatbot -d chatbot` |
| Stato delle migrazioni | `uv run alembic current` |
| **Azzerare tutto** (cancella dati e documenti!) | `docker compose down -v && rm -rf storage/` e poi ripartire dal §4 |

---

## 11. Risoluzione dei problemi

| Sintomo | Causa probabile e soluzione |
| :--- | :--- |
| All'avvio: `JWT_SECRET è vuoto` | impostare `JWT_SECRET` nel `.env` (§3) |
| `connection refused` su porta 5432 | il database non è avviato: `docker compose up -d db`. Se la porta è occupata da un altro Postgres, fermarlo o cambiare `POSTGRES_PORT` **e** `DATABASE_URL` |
| `relation "users" does not exist` | migrazioni non applicate: `uv run alembic upgrade head` |
| Health `degraded`, chat risponde 503 `llm_model_missing` | `OLLAMA_MODEL` non coincide con `ollama list` (attenzione al suffisso, es. `:latest`) |
| Chat risponde 503 `llm_unavailable` | Ollama non è in esecuzione: `ollama serve` o avviare il servizio |
| Chat risponde 504 `llm_timeout` | modello in caricamento o macchina sotto carico; riprovare. Si può alzare `OLLAMA_LOAD_TIMEOUT_S` |
| Documento fermo in `uploaded` | il worker non è avviato (§7): `pm2 status` oppure il terminale 2 |
| `pm2 status` mostra `errored` o tanti riavvii (↺) | leggere `pm2 logs <nome> --lines 50` o `logs/<nome>.err.log`: di solito `.env` incompleto, database spento o dipendenze non installate (`uv sync`) |
| pm2: porta 8000 già in uso | c'è ancora un `fastapi dev` avviato a mano: fermarlo, poi `pm2 restart api` |
| Documento in `error`: "Nessun testo estraibile" | PDF scansionato (immagini): l'OCR non è previsto nella prima release |
| Upload rifiutato con 415 o 422 | formato non ammesso, oppure estensione che non corrisponde al contenuto reale (es. un DOCX rinominato in `.pdf`) |
| Upload rifiutato con 409 `duplicate_document` | esiste già un file identico; per caricarlo comunque aggiungere `?allow_duplicate=true` |
| La risposta dice che le informazioni non ci sono | nessun frammento pertinente: controllare che il documento sia `ready`, che i filtri selezionati lo includano, provare a riformulare con le parole usate nel documento |
| VS Code installato come Flatpak non trova `docker` | il terminale integrato è isolato: usare un terminale di sistema oppure `flatpak-spawn --host docker compose ...` |
