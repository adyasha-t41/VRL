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
- Empty packages ready: `app/services/`, `app/sim/`.
- `.env.example`, `README.md`, `requirements.txt` (full pinned freeze), `requirements-dev.txt` (ruff, httpx2, pytest).

### Verified
- Ruff and import checks pass.
- Models: in-memory save/read tests, naive datetimes rejected, all seven tables created together.
- Database: foreign keys enforced, WAL on, repeat table creation safe.
- App: `/health` returns ok, CORS headers correct, 503 on database errors, real server run from `backend/`.
- Clean install from `requirements.txt` plus `.env.example` works on Python 3.14.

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
- Always start the server from `backend/`.

## Not started
- Seed data (hubs, trucks, drivers, consignments, planted demo scenarios such as KA22EF9012).
- GPS simulator (`app/sim/`) and `/sim/start`, `/sim/reset`.
- Geofence and rules engine (`app/services/`), scheduler (APScheduler).
- API endpoints: `/kpis`, `/trucks`, `/trucks/{truck_no}`, `/alerts`, `/alerts/{id}/ack`.
- WhatsApp flow (Twilio): sending alerts, `/whatsapp/webhook`, reason capture, escalation.
- Frontend dashboard.
