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

## Alert rules

```bash
python -m app.sim.run_rules
```

Runs the alert rules once (creates, escalates and resolves alerts), then, in mock mode, the notifier. The seed
already does both once at the end. Nothing runs them on a schedule yet.

`app.clock.advance()` (used in tests to skip ahead) is for tests only: the offset lives inside one
process, so it does not affect a separately running server.

## WhatsApp bot (mock mode)

`WHATSAPP_MODE=mock` (the default) only logs messages to the `messages` table, so nothing is sent and
Twilio is not needed. Set `FLEET_MANAGER_PHONE` and `DIRECTOR_PHONE` in `.env` (or `DEMO_PHONE` to use one
number for everyone), otherwise those alerts are skipped and logged.

```bash
python -m app.sim.seed                      # seeds, raises alerts, sends the first (mock) messages
curl localhost:8000/messages                # the log, oldest first (?alert_id= ?phone=)
curl -X POST localhost:8000/whatsapp/mock/incoming \
  -H 'Content-Type: application/json' -d '{"from_phone": "+919000000002", "body": "2"}'
```

Replies: `2` (a reason number, when one alert is waiting), `12 2` (alert 12, reason 2), `12 no driver`, `ok`.
With several open alerts on one phone the bot asks for `<alert id> <choice>`. `POST /whatsapp/mock/incoming`
returns 404 when `WHATSAPP_MODE` is not `mock`. After a mock seed, unanswered hub alerts escalate to the fleet
manager 30 minutes later, once `python -m app.sim.run_rules` runs.

## Tests

```bash
pytest
```

Run from `backend/`. Tests use their own temporary database (never `vrl.db`) and reseed before every test.

## Checks (same as CI)

```bash
ruff check .
ruff format --check .
pytest -q
```
