# Architecture – VRL Control Tower (prototype)

## Problem
Trucks and parcels sit at VRL hubs for hours unnoticed. GPS shows where trucks are,
but no one is alerted when a truck stands still too long or why. Delays surface only
when customers call branches.

## Solution
Turn GPS pings into hub arrival/departure events (geofence), detect idle trucks,
alert the hub manager on WhatsApp, capture the reason, and escalate to the fleet
manager if unresolved. A dashboard shows it live to the director, hub and fleet managers.
Customer WhatsApp tracking is optional if time permits.

## Users
Director (dashboard), Hub manager (WhatsApp + dashboard),
Fleet manager (WhatsApp + dashboard), Customer (WhatsApp, optional).

## Tech stack
FastAPI, SQLModel + SQLite, APScheduler, Twilio WhatsApp sandbox + ngrok.
Frontend (separate team): React + Vite + shadcn, polls the API every 5s.

## Flow
GPS simulator → pings → rules engine (geofence, dwell, alerts) → SQLite
→ REST API → dashboard; alerts → Twilio WhatsApp ↔ hub/fleet manager replies.

## Tables
hubs, drivers, trucks, consignments, pings, events, alerts, messages.
- trucks: route (origin_hub_id, destination_hub_id, set while loaded), capacity_kg, arrived_at_hub,
  planned_departure, ready_at, last position and ping time.
- alerts: notified_level (highest level already messaged), last_notified_at.
- messages: the WhatsApp log (direction, phone, role, alert_id, body, status mock/sent/failed, provider_sid).
- consignments: weight_kg. events: planned_departure (copied at departure, for on-time %).

## Rules
- Geofence: 500 m radius; inside/outside for 10 min confirms arrived/departed.
- Idle: at hub, loaded, and there longer than 3 h (the same check as the held-at-hub alert).
- Alerts are raised by the rules engine (app/services/rules.py, evaluate(); safe to rerun):

| Alert | Raised when | Starts with |
|---|---|---|
| held_at_hub | at hub, loaded, there more than 3 h | hub manager (level 0) |
| departure_delayed | at hub, loaded, more than 60 min past planned_departure | hub manager (level 0) |
| ready_not_dispatched | in workshop, ready_at more than 60 min ago | hub manager (level 0) |
| stopped_on_route | status stopped, speed 0 in pings for at least 60 min | fleet manager (level 1) |
| gps_offline | no ping for more than 30 min | fleet manager (level 1) |

  A hub manager cannot act on a truck on the road, so road alerts start at level 1. At most one
  unresolved alert per truck and type. hub_id is the truck's current hub (empty on the road). An alert
  resolves itself (resolved_at set) when its condition stops holding; if it returns, a new alert is created.
- Escalation levels: 0 hub manager, 1 fleet manager, 2 director. Levels only go up.
  - Level 2 (director): the alert is 4 h old, for every type.
  - Level 1 (fleet manager): the alert is 2 h old, or (level 0 only) it was notified
    (last_notified_at) 30 min ago with no reason and no acknowledgement. That case records
    reason = no_reply unless a reason is already set.
  - "Age" always runs from the alert's created_at, the time the system first saw the condition,
    not from when the truck got stuck. The no-reply timer runs from last_notified_at.
  - Acknowledging stops the no-reply escalation only. The 2 h and 4 h timers keep running, because
    acknowledging does not fix the truck.
- Delay reasons (from hub manager via WhatsApp): waiting load, no driver, docks full,
  leaving now, ready, no reply.

- Parcel status follows its truck. A parcel becomes "delivered" when its truck is confirmed
  at the destination hub; truck_no stays on the row as a record of which truck carried it.

## API
Read endpoints (done): GET /health, GET /hubs, GET /trucks, GET /trucks/{truck_no} (404 if unknown),
GET /alerts (?status=), GET /kpis. /trucks, /alerts and /kpis take an optional ?hub_id= (trucks at,
from or heading to that hub). Field names are snake_case with our own status values.

Computed on read, never stored: minutes_at_hub, is_idle (at hub, loaded, past the idle threshold),
load_pct (kg of loaded or in-transit parcels / capacity_kg, capped at 100), eta_minutes (straight-line
distance to destination / avg_speed_kmph), age_minutes, KPI counts, on_time_departure_pct (departures in
the last 24 h that left within on_time_grace_min of plan; null if none), delay_reason_counts (idle trucks
whose newest unresolved alert has a reason) and reason_pending (idle trucks with no reason yet).

Write endpoints (done): POST /alerts/{id}/ack (optional reason; 404 unknown, 409 resolved, 422 bad reason).
WhatsApp, mock mode (done): GET /messages (oldest first, ?alert_id= ?phone=) and
POST /whatsapp/mock/incoming {"from_phone", "body"} -> {"reply"}; the second is 404 unless whatsapp_mode is "mock".

WhatsApp, twilio mode (done): POST /whatsapp/webhook (form-encoded from Twilio; 404 unless whatsapp_mode is "twilio"; 403 on a bad
X-Twilio-Signature; answers with TwiML).

GPS and simulation (done): POST /pings {"truck_no", "latitude", "longitude", "ts" (timezone required), "speed_kmph"?} ->
{"stored", "status", "current_hub_id", "events"} (404 unknown truck, 422 bad values or a naive ts). POST /sim/start
{"factor"?: 1-1000}, POST /sim/stop, POST /sim/reset and GET /sim/status all return {"running", "factor", "simulated_time"}.

## Geofence, simulator and scheduler
services/geofence.py process_ping(session, truck_no, lat, lng, ts, speed_kmph=None). Every time comes from the ping's ts,
never from the clock. It stores the ping (a ping already stored for the same truck and ts changes nothing), updates the truck's
last position and time (only forward in time), and decides the truck's state from the pings table.
- A ping is inside one hub's geofence (haversine within geofence_radius_m) or outside every hub.
- Arrived: the newest unbroken run of pings inside one hub spans at least geofence_confirm_min (10). It writes an arrived event
  at the run's first ping, sets at_hub, current_hub_id and arrived_at_hub. A truck already at that hub (also in_workshop) is left
  alone: no second event, arrived_at_hub unchanged.
- Departed: a truck at a hub whose newest unbroken run outside every hub spans 10 minutes. It writes a departed event at the run's
  first ping with planned_departure copied from the truck, then sets in_transit and clears current_hub_id, arrived_at_hub and
  planned_departure (so a later arrival does not inherit a stale plan).
- Stopped: outside every hub, the newest ping has speed 0 and the unbroken speed-0 run is at least stopped_confirm_min (10):
  status stopped. A ping with speed above 0 sets in_transit again; a ping without speed changes nothing. The stopped_on_route
  alert still needs 60 minutes of speed-0 pings (rules.stopped_since), so the status comes first and the alert follows.
- GPS jitter: a state change needs a stable run. A ping crossing the radius edge starts a new run, so a truck flapping at the
  boundary produces no events; it confirms only once it stays on one side for 10 minutes.
- Parcels follow the truck (its undelivered consignments): arrival makes them at_hub, or delivered at their destination hub
  (truck_no stays); departure makes them in_transit. If none are left and the hub is the truck's destination, the truck becomes
  empty: is_loaded false, origin, destination and planned_departure cleared (like the seeded parked trucks). at_hub parcels
  with a truck_no count towards load_pct.

app/sim/simulator.py tick(session, real_elapsed_s, factor) moves the clock by real_elapsed_s * (factor - 1) (on top of real time)
and then sends every truck the pings that are due, one per sim_ping_interval_min (5) of simulated time, only through
process_ping. At most 6 pings per truck per tick, so at a very high factor (above about 360 with the 5 s tick) trucks lag behind
the clock instead of jumping. Moving trucks (in_transit, with a destination) drive in a straight line at avg_speed_kmph with small
jitter and park inside the destination hub, so the arrival is confirmed. Loaded trucks at a hub leave at planned_departure plus a
seeded delay of 0 to 20 minutes. Everything else, including the four planted trucks (seed_data.PLANTED_TRUCKS), keeps pinging at
its own position with speed 0, so nothing goes gps_offline by itself and the planted alerts stay open. The jitter comes from
Random(seed:truck:ping number), so the same run always gives the same positions.

services/scheduler.py has one shared APScheduler BackgroundScheduler for the poller and the simulation. The simulation job runs
only after POST /sim/start (never at app startup), every sim_tick_seconds, with max_instances=1 and coalesce, and a tick lock so
a slow tick makes the next one skip. Each tick runs the simulator, then rules.evaluate(), then the notifier in mock mode only.
- Start while running only changes the factor. On start the clock catches up if the data is ahead of it (after a restart).
- Stop keeps the simulated time (going back would put pings in the future); reset waits for a tick in progress, stops the job,
  resets the clock and reseeds with notify, so the database equals a fresh seed.
- The clock offset (clock.advance) lives in the server process, so python -m app.sim.run_rules in another process runs on real
  time. Run the demo without --reload: a restart loses the offset (start catches up from the data).

## WhatsApp bot (part 1: mock mode, nothing is sent)
whatsapp_mode is "mock" (default, messages are only written to the messages table) or "twilio" (sends through Twilio; see the end of this section).
- Notifier (services/notifier.py, runs after the rules): for each unresolved alert whose notified_level is
  empty or below escalation_level, message the owner of the current level only: hub manager of the alert's hub
  (level 0), fleet manager (1), director (2). The message row, notified_level and last_notified_at are written in
  one commit, so nothing is sent twice. last_notified_at starts the 30-minute no-reply timer. A level jump
  (0 to 2) messages only the director. A missing phone is skipped and logged. At most max_messages_per_run
  (default 20) proactive messages per run. Phones go through DEMO_PHONE when it is set.
- Every message says who it is for ("[To: Hub manager · Pune]") and, when it asks for a reason, tells the person
  to reply with the alert number and the reason number, e.g. "12 2": 1 Waiting for load, 2 No driver,
  3 Docks full, 4 Leaving now, 5 Ready. Road alerts (stopped, offline) ask the fleet manager for OK only.
- Replies (services/inbound.py) accept: a number 1-5 or the option words; "<alert id> <choice>" (optional #);
  "ok" or "ack" with an optional id (fleet manager and director; a hub manager saying OK is asked for a reason).
  They call alert_actions.acknowledge, the same code as the API.
- Which alert a reply is about: an explicit id wins, but only if that phone was sent a message about it
  ("Alert N isn't assigned to this number" otherwise). With no id: if exactly one alert is waiting (open, not
  acknowledged) for that phone, that one; if several, the bot lists the ids and asks for "<id> <choice>" (this
  happens when DEMO_PHONE makes every role share one phone); if none, the alert of the most recent message to that
  phone if it is unresolved, so a later reply can change an earlier reason. Unknown text gets a help message.
- Acknowledging with the reason "no_reply" is accepted like any reason and, because it sets acknowledged_at, stops
  the no-reply escalation.
- The seed and python -m app.sim.run_rules call the notifier only in mock mode.

### Twilio mode (part 2)
- Settings: TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_WHATSAPP_FROM, TWILIO_INBOUND (poll or webhook), and for
  webhook mode PUBLIC_BASE_URL (the ngrok address) and TWILIO_VALIDATE_SIGNATURE (default true). Twilio mode fails at
  startup, naming the missing variables, if any is absent (PUBLIC_BASE_URL only matters in webhook mode). The auth
  token is never logged.
- Sending (services/sender.py): TwilioSender sends from TWILIO_WHATSAPP_FROM to "whatsapp:" + phone. The messages
  table keeps the plain +91 number and the Twilio SID in provider_sid. A send never raises and is never retried.
- At-most-once: the notifier writes the message row (status queued) and notified_level, commits, and only then calls
  Twilio; the row becomes sent or failed afterwards. A crash mid-send leaves a queued row that is not re-sent.
  A run stops at the first failed send; alerts it did not reach stay untouched and go out in the next run.
- A failed alert stays marked as notified. It is re-sent only by python -m app.sim.notify --yes --retry-failed, which
  covers open alerts whose latest outbound message (bot replies excluded) failed, respects the cap and stops at
  the first failure. Failure reasons are only in the log.
- Statuses: mock, queued, sent, failed for outbound messages; received for an incoming Twilio message; reply for the
  bot's TwiML answer (its provider_sid is the incoming MessageSid).
- Webhook: the form is parsed from the raw body (no extra dependency). The signature is checked with Twilio's
  RequestValidator against PUBLIC_BASE_URL + path. "whatsapp:" is stripped from From. A MessageSid already answered
  returns the earlier reply and is not processed again.
- Quoted replies: Twilio sends OriginalRepliedMessageSid (only for a quote of a message less than 7 days old). It is
  matched to messages.provider_sid and its alert is used when the text has no id; an id typed in the text wins. The
  usual "was this phone messaged about it" check still applies. A failed message does not count as messaged.
- Nothing sends by accident: the seed and run_rules never send in twilio mode. python -m app.sim.notify prints the
  plan (to whom, how many, against the cap) and sends only with --yes. python -m app.sim.send_test <phone> "<text>"
  sends one message to check the setup.
- WhatsApp only delivers free-form messages within 24 hours of the person's last message; the sandbox join expires
  after 72 hours.

## Mocked vs real
Mocked: GPS, trucks, drivers, parcels. Real: geofence logic, rules, WhatsApp flow.

## Future scope
- Parcels are modelled as a single trip from origin to destination on one truck.
  Transfers between trucks at a hub (multi-leg parcels) are a later phase.

### Polling for incoming messages (part 2b)
The new Twilio trial sandbox has no "when a message comes in" field, so Twilio cannot call us. With
TWILIO_INBOUND=poll (default) the app asks Twilio instead; the webhook above stays in the code for later.
- services/poller.py: poll_inbound lists messages sent TO the sandbox number (taken from TWILIO_WHATSAPP_FROM,
  limit 20; the REST date filter is day-level, so the exact cut-off is applied client-side) and answers each new one
  through inbound.handle_incoming, exactly like the webhook (whatsapp: prefix stripped, same rows: received + reply).
  The reply goes out through TwilioSender. The reply row stays status "reply" whatever happens to the send, so a failed
  reply is never mistaken for a failed alert notification; failures are only logged and never retried.
- Ignored: direction other than inbound, messages from our own number (the bot never answers itself), older than
  INBOUND_MAX_AGE_MINUTES, older than the app start (not applied by python -m app.sim.poll --once), bodies starting
  with "join ", and any MessageSid already stored as an inbound row (the same dedupe as the webhook).
- Loop guard: at most BOT_MAX_REPLIES_PER_MINUTE bot replies in any 60 seconds, counted from the reply rows (so it
  survives restarts and includes webhook replies). Messages over the cap are left unprocessed for a later poll.
- Quoted replies: the REST Message resource (twilio SDK 9.14) has no OriginalRepliedMessageSid; Twilio documents it only
  as a webhook parameter. Polling therefore uses the normal matching; quote matching is webhook-only.
- Background job (services/scheduler.py): an APScheduler BackgroundScheduler started in the app lifespan only when
  whatsapp_mode is twilio and twilio_inbound is poll, one interval job (max_instances=1, coalesce) every
  TWILIO_POLL_SECONDS, shut down with the app. A failed tick is logged (exception type only) and the next one runs.
  The same scheduler can host the rules job later. Run a single uvicorn worker and a single poller.
- python -m app.sim.poll --once lists and classifies without acting; --once --yes answers; without --once it loops
  live. The bot's reply text cannot be previewed, because computing it records the answer.

### Telegram mode (WHATSAPP_MODE=telegram)
A third channel next to mock and twilio; only one is active. Polling only, standard library HTTP, plain text.
- services/telegram_api.py: call(method, params) posts JSON to the Bot API. It raises TelegramError whose text never
  holds the token or the URL (the token is scrubbed and the original exception is suppressed); urllib does not log.
  The token is a SecretStr in config, so printing the settings masks it.
- TelegramSender (services/sender.py): same Sender interface; returns sent with "<chat>:<message_id>" as the
  provider_sid, or failed (logged as exception type, code and Telegram's description). No retry. The notifier is
  unchanged: it still saves the row and notified_level before the call, honours MAX_MESSAGES_PER_RUN and stops at the
  first failed send. Only its recipient lookup is channel aware (config.telegram_recipient).
- Chat id to role: outgoing, TELEGRAM_DEMO_CHAT_ID wins for every role; otherwise level 0 uses TELEGRAM_HUB_CHAT_IDS
  by hub name, level 1 the fleet manager chat, level 2 the director chat; a missing chat is "skipped for no
  recipient". The chat is stored in messages.phone as "tg:<chat id>" (no schema change; the prefix keeps numeric ids
  from being read as phone numbers). Incoming, the role is never guessed from the id: handle_incoming picks the alert
  from the alerts that chat was messaged about and takes the role from its escalation level.
- services/telegram_poller.py: TelegramPoller asks getUpdates (timeout 0, message updates only) and keeps the next
  offset, which confirms earlier updates; an update over the reply cap is not confirmed and is asked for again.
  Ignored, with a reason: not a message, from a bot, no text, older than INBOUND_MAX_AGE_MINUTES or the app start
  (real time, not the simulator clock), already stored as an inbound row (provider_sid "tg:update:<id>", so a restart
  that loses the offset cannot answer twice), and chats outside config.telegram_chat_ids() (the demo chat alone if
  set). /start is answered with a welcome for anyone and logged as an exchange, so it counts toward the reply cap.
  Replies use inbound.handle_incoming, the same code as WhatsApp. Job id poll_telegram, every TELEGRAM_POLL_SECONDS.
- Sending: seed and run_rules never send in telegram mode, and notify needs --yes. TELEGRAM_AUTO_NOTIFY=true makes
  the simulator tick also call the notifier (config.notifies_in_simulation), still capped and stopping at a failure.
- python -m app.sim.telegram_chats lists chat ids without confirming updates; send_test and notify also work here.
- GET /config returns whatsapp_mode (mock, twilio or telegram); the dashboard hides its mock reply box unless mock.
