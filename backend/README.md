# VRL Control Tower – backend

FastAPI + SQLModel + SQLite.

> **Always start the server from `backend/`.** The default database path is relative,
> so starting it from another folder creates a different, empty database.

## Setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cp .env.example .env      # then fill in real values
```

## Run

```bash
uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for the API docs, or http://localhost:8000/health.

## Checks (same as CI)

```bash
ruff check .
ruff format --check .
```
