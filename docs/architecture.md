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
hubs, drivers, trucks, consignments, pings, events, alerts.

## Rules
- Geofence: 500 m radius; inside/outside for 10 min confirms arrived/departed.
- Idle: at hub > 3 h or past planned departure.
- Alerts: held at hub, departure delayed, stopped on route (speed 0 for 60 min
  outside hubs), ready not dispatched (workshop work finished, ready_at, but not dispatched
  for 60 min), GPS offline (30 min).
  Escalate to fleet manager after 2 h (or 30 min with no reply), director after 4 h.
- Delay reasons (from hub manager via WhatsApp): waiting load, no driver, docks full,
  leaving now, ready, no reply.

- Parcel status follows its truck. A parcel becomes "delivered" when its truck is confirmed
  at the destination hub; truck_no stays on the row as a record of which truck carried it.

## API (first cut)
GET /kpis, GET /trucks, GET /trucks/{truck_no}, GET /alerts,
POST /alerts/{id}/ack, POST /whatsapp/webhook, POST /sim/start, POST /sim/reset

## Mocked vs real
Mocked: GPS, trucks, drivers, parcels. Real: geofence logic, rules, WhatsApp flow.

## Future scope
- Parcels are modelled as a single trip from origin to destination on one truck.
  Transfers between trucks at a hub (multi-leg parcels) are a later phase.
