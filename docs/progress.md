# Progress – VRL Control Tower

Last updated: 2026-12-08

## Phase 1: Foundation (complete)

### Repo and tooling
- `CLAUDE.md` with working rules; `docs/architecture.md` as the reference.
- `.gitignore` covers venv, `.env`, SQLite files (`*.db`, `-wal`, `-shm`), `node_modules`, `dist`.
- CI (`.github/workflows/ci.yml`) on pull requests to `main`:
  - `backend`: ruff lint, ruff format check, import check (Python 3.11).
  - `frontend`: `npm ci`, lint, build (Node 22).
- Frontend scaffolded: React + Vite (JavaScript). shadcn not set up yet.

### Backend (`/backend`)
- **Config** (`app/config.py`): all thresholds and secrets in one `Settings` class, overridable from `.env`.
  - Geofence 500 m / 10 min, idle at hub 3 h, stopped on route 60 min, GPS offline 30 min.
  - Escalation: fleet manager at 2 h (or 30 min with no reply), director at 4 h.
  - Twilio keys, fleet manager and director phones, database URL, CORS origins.
- **Clock** (`app/clock.py`): `now()` returns UTC. Rules must use it, never `datetime.now()`.
- **Models** (`app/models/`, one file per table, all seven done):
  hubs, drivers, trucks, alerts, events, pings, consignments.
  - String enums in `enums.py`: `TruckStatus`, `EventType`, `AlertType`, `AlertStatus`,
    `DelayReason`, `ConsignmentStatus`.
  - `UtcDateTime` column type (`types.py`): stores timezone-aware UTC, rejects naive datetimes.
  - Indexes: pings `(truck_no, ts)`, events `(truck_no, occurred_at)`,
    alerts `(truck_no, status)` and `status`, consignments `truck_no`.
- **Database** (`app/database.py`): SQLite engine (`check_same_thread=False`),
  foreign keys and WAL on every connection, `create_db_and_tables()`, `get_session()`.
- **App** (`app/main.py`): "VRL Control Tower", tables created on startup, CORS for
  `localhost:5173` and `127.0.0.1:5173`.
- **API**: `GET /health` (runs `SELECT 1`, 503 on database errors). Router pattern in `app/api/health.py`.
- **Seed data** (`app/sim/seed.py`, `seed_data.py`): `python -m app.sim.seed` from `backend/`.
  Clears all tables and loads 5 hubs, 20 drivers, 25 trucks, 40 parcels, 17 pings, 11 events (no alerts).
  Times are relative to now, random seed fixed (42). `DEMO_PHONE` routes all WhatsApp contacts to one phone.
  - Planted demo trucks: MH12AB1234 (held at Pune 6 h), KA25CD5678 (Hubballi, no driver, departure 90 min overdue),
    KA22EF9012 (workshop, ready 3 h, not dispatched), KA01JK7788 (stopped on the highway 80 min).
  - Reseed right before a demo or test: after 30 min without pings, GPS-offline would flag every moving truck.
- `Truck.ready_at` added for the ready-not-dispatched rule (threshold `ready_not_dispatched_min = 60`).
- **WhatsApp bot, part 1 (mock mode)** (`services/notifier.py`, `inbound.py`, `templates.py`, `sender.py`,
  `message_log.py`, `api/messages.py`): the notifier messages the owner of each alert's current level once;
  replies (`2`, `12 2`, `ok`) acknowledge through `alert_actions`. New: `messages` table, `Alert.notified_level`,
  `whatsapp_mode`, `max_messages_per_run`. `GET /messages`, `POST /whatsapp/mock/incoming` (404 outside mock mode).
  Nothing is sent yet; Twilio is part 2.
- **Acknowledge** (`app/services/alert_actions.py`, `POST /alerts/{id}/ack`): first ack sets status and
  `acknowledged_at`, a reason replaces any earlier one (even `no_reply`), never changes the level or resolves.
  Acknowledging with `no_reply` is accepted and stops the no-reply escalation (known behaviour, tested).
- **Rules engine** (`app/services/rules.py`, `app/sim/run_rules.py`): `evaluate(session)` raises, escalates and
  resolves the five alert types; seed runs it once. Road alerts start at level 1, others at level 0.
  `clock.advance()` / `reset()` added for tests. New config: `departure_delayed_min = 60`.
- **Read API** (`app/api/`: `hubs`, `trucks`, `alerts`, `kpis`, `schemas`, `deps`; logic in `app/services/fleet.py`,
  `kpis.py`, `geo.py`): computed on read from `clock.now()` and config. New config: `avg_speed_kmph`,
  `on_time_grace_min`, `on_time_window_hours`. Seed now has Belgaum instead of Mumbai, 166 parcels sized to
  each truck's load, truck capacities, routes and 14 departed events (64% on time).
- `.env.example`, `README.md`, `requirements.txt` (full pinned freeze), `requirements-dev.txt` (ruff, httpx2, pytest).

### Verified
- Ruff and import checks pass.
- Models: in-memory save/read tests, naive datetimes rejected, all seven tables created together.
- Database: foreign keys enforced, WAL on, repeat table creation safe.
- App: `/health` returns ok, CORS headers correct, 503 on database errors, real server run from `backend/`.
- Clean install from `requirements.txt` plus `.env.example` works on Python 3.14.

## API endpoints

Planned in `docs/architecture.md`. Read endpoints are done; `/kpis`, `/trucks` and `/alerts` take `?hub_id=`, `/alerts` also `?status=`.

| Endpoint | Purpose | Status |
|---|---|---|
| `GET /health` | Liveness plus a database check (503 if the database is down) | Done |
| `GET /hubs` | The five hubs | Done |
| `GET /kpis` | Dashboard numbers for the director (trucks held, open alerts, and so on) | Done |
| `GET /trucks` | All trucks with status, hub, driver and alert state | Done |
| `GET /trucks/{truck_no}` | One truck with its parcels, events and alerts | Done |
| `GET /alerts` | Alerts newest first, filterable by status | Done |
| `POST /alerts/{id}/ack` | Acknowledge an alert, optional `{"reason"}`; 404 unknown, 409 resolved, 422 bad reason | Done |
| `GET /messages` | WhatsApp message log (oldest first, `?alert_id=`, `?phone=`) | Done |
| `POST /whatsapp/mock/incoming` | Pretend incoming message, mock mode only (404 otherwise) | Done |
| `POST /whatsapp/webhook` | Twilio calls this with hub manager replies; captures the delay reason | Not started (part 2) |
| `POST /sim/start` | Start the GPS simulator | Not started |
| `POST /sim/reset` | Stop the simulator and reseed the demo data | Not started |

The dashboard polls the read endpoints every 5 seconds.

## Decisions made
- Timestamps are timezone-aware UTC everywhere.
- Idle is derived (at hub, loaded, past threshold), not stored as a status.
- "No driver" is a delay reason from the hub manager, not an alert type.
- Escalation is `Alert.escalation_level` (0 hub manager, 1 fleet manager, 2 director), not a status.
- Parcels are a single trip on one truck; multi-leg transfers are a later phase.
- Fleet manager and director phones live in `.env`; hub manager phone is on `Hub`.

## Open items
- CI uses Python 3.11 but the pins were frozen on 3.14. Check the first PR run; if install fails,
  either change the CI Python version or re-pin.
- After the first PR run, mark `backend` and `frontend` as required checks on `main`.
- Tests: `pytest` in `backend/tests/` (123 tests: read API, rules, escalation, acknowledge, notifier, replies). They use a temp database and run in CI.
- Viewing `vrl.db` in a SQLite viewer did not work on the dev machine (VS Code extension needs the `sqlite3`
  tool). Parked; the data is verified present via Python. Revisit later.
- The schema changed again (`messages` table, `Alert.notified_level`): delete `vrl.db*` before reseeding.
- Always start the server from `backend/`.

## Not started
- GPS simulator (`app/sim/`).
- Geofence service (`app/services/`) and the scheduler (APScheduler) that runs the rules on a timer.
- Write endpoints: `/whatsapp/webhook`, `/sim/*` (see table above).
- WhatsApp part 2: the Twilio sender, `/whatsapp/webhook`, running the notifier on a timer.
- Frontend dashboard.
