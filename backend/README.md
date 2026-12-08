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

Open http://localhost:8000/docs for the API docs and to try every endpoint
(`/health`, `/hubs`, `/trucks`, `/trucks/{truck_no}`, `/alerts`, `/kpis`).
Seed first, or the lists are empty. Alerts stay empty until the rules engine exists.

## Demo data

```bash
python -m app.sim.seed
```

Clears **all** tables (including alerts) and loads the demo hubs, trucks, drivers and parcels,
with every time set relative to now. Run it from `backend/`.

**Reseed right before a demo or test.** The data is a snapshot of "now": after 30 minutes without
new pings the GPS-offline rule flags every moving truck. The simulator keeps pings fresh once it runs.

Set `DEMO_PHONE` in `.env` to send every WhatsApp message to one phone. Reseed after changing it.

The schema has changed since the first version (trucks: `ready_at`, route, `capacity_kg`;
consignments: `weight_kg`; events: `planned_departure`), and SQLite will not add columns to an
existing table. **Delete `vrl.db`, `vrl.db-wal` and `vrl.db-shm` before seeding** if you have an older
database, then run the seed.

## Checks (same as CI)

```bash
ruff check .
ruff format --check .
```
