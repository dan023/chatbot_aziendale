# Chatbot Aziendale

Gestione documentale aziendale con chat AI basata sui documenti caricati, eseguita interamente in locale con [Ollama](https://ollama.com). Requisiti in [SRS.md](SRS.md).

## Requisiti

- Python 3.14 e [uv](https://docs.astral.sh/uv/)
- Docker (per PostgreSQL)
- Ollama con almeno un modello installato
- Node.js e pm2 (per frontend e gestione processi)

**Guida completa all'avvio, al primo utilizzo e alla risoluzione dei problemi: [docs/AVVIO.md](docs/AVVIO.md).**

## Avvio rapido

```bash
uv sync
cp .env.example .env          # impostare almeno JWT_SECRET e OLLAMA_MODEL
docker compose up -d db
uv run alembic upgrade head
uv run python -m chatbot_aziendale.cli create-admin --username admin
uv run fastapi dev                            # terminale 1: API
uv run python -m chatbot_aziendale.worker     # terminale 2: indicizzazione
```

- API: http://localhost:8000/api/v1
- Documentazione interattiva: http://localhost:8000/api/v1/docs
- Stato del servizio: http://localhost:8000/api/v1/health

## Test

```bash
uv run pytest                 # i test d'integrazione richiedono il Postgres di docker compose
uv run ruff check . && uv run ruff format --check .
```

Convenzioni di sviluppo e workflow git: vedi [CLAUDE.md](CLAUDE.md).
