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

Later: POST /whatsapp/webhook (Twilio, part 2), POST /sim/start, POST /sim/reset.

## WhatsApp bot (part 1: mock mode, nothing is sent)
whatsapp_mode is "mock" (default, messages are only written to the messages table) or "twilio" (part 2).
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

## Mocked vs real
Mocked: GPS, trucks, drivers, parcels. Real: geofence logic, rules, WhatsApp flow.

## Future scope
- Parcels are modelled as a single trip from origin to destination on one truck.
  Transfers between trucks at a hub (multi-leg parcels) are a later phase.
