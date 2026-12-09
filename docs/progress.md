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
  Nothing is sent in mock mode.
- **WhatsApp bot, part 2 (Twilio)**: `TwilioSender`, `POST /whatsapp/webhook` (signature checked, TwiML reply,
  quoted replies, webhook retry guard), `python -m app.sim.notify [--yes] [--retry-failed]` and
  `python -m app.sim.send_test`. A row is committed before the network call, a failed send is never retried
  automatically and stops the run. New settings `public_base_url`, `twilio_validate_signature`; new statuses
  `queued`, `received`, `reply`. Tested with a fake Twilio client only: not yet tried against the real sandbox.
- **Geofence, simulator and scheduler**: `services/geofence.py` (`process_ping`, arrivals, departures with planned time,
  stopped, parcel cascade, empty truck after delivery), `POST /pings`, `app/sim/simulator.py` (moving and leaving trucks,
  planted trucks stay put, seeded jitter, `sim_time_factor` through `clock.advance`), a shared APScheduler in
  `services/scheduler.py` and `POST /sim/start|stop|reset`, `GET /sim/status`. No schema change. `fleet.ON_TRUCK` now includes
  `at_hub` parcels. New settings `stopped_confirm_min`, `sim_time_factor`, `sim_tick_seconds`, `sim_ping_interval_min`.
- **WhatsApp part 2b (polling)**: the trial sandbox has no incoming-message webhook, so `services/poller.py` asks
  Twilio for new messages every few seconds (`TWILIO_INBOUND=poll`, default), run by an APScheduler job started in the
  app lifespan (`services/scheduler.py`). Skips old, pre-start, `join ` and already-handled messages, never answers
  its own messages, caps replies per minute. `python -m app.sim.poll [--once] [--yes]`. New settings
  `twilio_inbound`, `twilio_poll_seconds`, `inbound_max_age_minutes`, `bot_max_replies_per_minute`. Quoted replies
  stay webhook-only. `make_client()` added; tests can no longer build a real Twilio client.
- **Telegram channel** (`WHATSAPP_MODE=telegram`): `services/telegram_api.py` (stdlib HTTP, token never in errors or
  logs, `SecretStr` in config), `TelegramSender`, `services/telegram_poller.py` (getUpdates with a tracked offset;
  ignores old, bot, non-text, duplicate and unknown-chat updates; `/start` welcome; reply cap) run by the
  `poll_telegram` scheduler job, same parser and acknowledge path as WhatsApp. Chats are stored as `tg:<chat id>` in
  `messages.phone` (no schema change). `python -m app.sim.telegram_chats` prints chat ids; `notify` and `send_test`
  work in this mode. `TELEGRAM_AUTO_NOTIFY` (default false) lets the simulator's job send alerts. `/config` reports
  the channel and the dashboard panel title is now "Messages". Fake Bot API in tests; no test touches the network.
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
| `GET /config` | The active channel only: `{"whatsapp_mode": "mock\|twilio\|telegram"}` (no phones or secrets) | Done |
| `GET /hubs` | The five hubs | Done |
| `GET /kpis` | Dashboard numbers for the director (trucks held, open alerts, and so on) | Done |
| `GET /trucks` | All trucks with status, hub, driver and alert state | Done |
| `GET /trucks/{truck_no}` | One truck with its parcels, events and alerts | Done |
| `GET /alerts` | Alerts newest first, filterable by status | Done |
| `POST /alerts/{id}/ack` | Acknowledge an alert, optional `{"reason"}`; 404 unknown, 409 resolved, 422 bad reason | Done |
| `GET /messages` | Message log (WhatsApp or Telegram; Telegram recipients appear as `tg:<chat id>`) (oldest first, `?alert_id=`, `?phone=`) | Done |
| `POST /whatsapp/mock/incoming` | Pretend incoming message, mock mode only (404 otherwise) | Done |
| `POST /whatsapp/webhook` | Twilio calls this with incoming replies (form-encoded, signature checked); answers with TwiML; 404 outside twilio mode | Done (untried with real Twilio) |
| `POST /pings` | A GPS ping `{truck_no, latitude, longitude, ts, speed_kmph?}`; the geofence confirms arrivals, departures and stops | Done |
| `POST /sim/start` | Start the simulation, optional `{"factor": 1-1000}`; returns `{running, factor, simulated_time}` | Done |
| `POST /sim/stop` | Stop it; simulated time stays | Done |
| `POST /sim/reset` | Stop, reset the clock and reseed (equals a fresh seed) | Done |
| `GET /sim/status` | `{running, factor, simulated_time}` | Done |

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
- Tests: `pytest` in `backend/tests/` (327 tests: read API, rules, escalation, acknowledge, notifier, replies, Twilio sender, webhook, notify CLI, poller, geofence, pings, simulator, sim endpoints, Telegram sender, poller and config). They use a temp database and run in CI.
- Viewing `vrl.db` in a SQLite viewer did not work on the dev machine (VS Code extension needs the `sqlite3`
  tool). Parked; the data is verified present via Python. Revisit later.
- The schema changed again (`messages` table, `Alert.notified_level`): delete `vrl.db*` before reseeding.
- Always start the server from `backend/`.

## Not started
- Running the rules and the notifier on a timer outside the simulation; today they run in the simulation job or from `python -m app.sim.run_rules` and `python -m app.sim.notify`.
- Re-loading arrived trucks with new parcels (they park empty after delivering).
- Frontend dashboard.
