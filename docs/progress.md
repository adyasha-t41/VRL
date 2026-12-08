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
- Empty package ready: `app/services/`.
- `.env.example`, `README.md`, `requirements.txt` (full pinned freeze), `requirements-dev.txt` (ruff, httpx2, pytest).

### Verified
- Ruff and import checks pass.
- Models: in-memory save/read tests, naive datetimes rejected, all seven tables created together.
- Database: foreign keys enforced, WAL on, repeat table creation safe.
- App: `/health` returns ok, CORS headers correct, 503 on database errors, real server run from `backend/`.
- Clean install from `requirements.txt` plus `.env.example` works on Python 3.14.

## API endpoints

Planned in `docs/architecture.md`. Only `/health` exists so far.

| Endpoint | Purpose | Status |
|---|---|---|
| `GET /health` | Liveness plus a database check (503 if the database is down) | Done |
| `GET /kpis` | Dashboard numbers for the director (trucks held, open alerts, and so on) | Not started |
| `GET /trucks` | All trucks with status, hub, driver and alert state | Not started |
| `GET /trucks/{truck_no}` | One truck with its parcels, events and alerts | Not started |
| `GET /alerts` | Alerts, filterable by status | Not started |
| `POST /alerts/{id}/ack` | Acknowledge an alert from the dashboard | Not started |
| `POST /whatsapp/webhook` | Twilio calls this with hub manager replies; captures the delay reason | Not started |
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
- No tests exist yet (pytest and httpx2 are installed for when they are written).
- Viewing `vrl.db` in a SQLite viewer did not work on the dev machine (VS Code extension needs the `sqlite3`
  tool). Parked; the data is verified present via Python. Revisit later.
- A database created before `ready_at` must be deleted before reseeding.
- Always start the server from `backend/`.

## Not started
- GPS simulator (`app/sim/`).
- Geofence and rules engine (`app/services/`), scheduler (APScheduler).
- The API endpoints in the table above, except `/health`.
- WhatsApp flow (Twilio): sending alerts, `/whatsapp/webhook`, reason capture, escalation.
- Frontend dashboard.
