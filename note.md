# VRL Control Tower: how to test everything we have built

Everything here runs from the `backend/` folder unless it says otherwise. The backend is finished up to the simulator;
the frontend reads everything from it (section 11).

Contents: 0 Before you start, 1 Automated tests, 2 Seed and look at the data, 3 Read API tour, 4 Alerts and acknowledging,
5 WhatsApp bot in mock mode, 6 Rules and escalation, 7 Geofence by hand with `POST /pings`, 8 Simulation demo,
9 Real WhatsApp with Twilio, 10 Code quality checks, 11 Frontend, 12 Troubleshooting, 13 Quick reference.

---

## 0. Before you start

1. Open a terminal in `backend/` and activate the virtualenv: `source .venv/bin/activate`.
   First time only: `pip install -r requirements.txt -r requirements-dev.txt` and `cp .env.example .env`.
2. Always start the server and the scripts from `backend/`. The default database path (`./vrl.db`) is relative, so any
   other folder silently creates a different, empty database.
3. Open `.env` and check:
   - there is only **one** `WHATSAPP_MODE` line (a later duplicate wins),
   - for sections 2 to 8 use `WHATSAPP_MODE=mock` (nothing is sent anywhere),
   - `FLEET_MANAGER_PHONE` and `DIRECTOR_PHONE` hold numbers (placeholders are fine in mock mode; if they are empty the
     fleet and director messages are skipped and logged),
   - `DEMO_PHONE` is empty for sections 2 to 8 (when set, every role uses that one number; see section 9).
4. If the database schema ever changed (after pulling new code), delete the old file first, because tables are only
   created, never altered: stop the server, then `rm -f vrl.db vrl.db-shm vrl.db-wal`.
5. Handy viewer for JSON: add `| python3 -m json.tool` to any curl command.

---

## 1. Automated tests (the fastest check, no setup)

Backend (about 20 seconds, 327 tests, uses its own temporary database, never `vrl.db`):

```bash
pytest -q
```

Expected: `327 passed`. It covers the read API, rules and escalation, acknowledge, the WhatsApp notifier and replies, the
Twilio sender (with a fake client), the webhook, polling, geofence, `/pings`, the simulator and the `/sim` endpoints.
No test touches the network.

Backend code quality (same as CI):

```bash
ruff check .
ruff format --check .
```

Expected: `All checks passed!` and `... files already formatted`.

Frontend (from `frontend/`): `npm run lint` and `npm test` (67 tests pass). `npm run check` runs lint, typecheck,
format check and tests together.

---

## 2. Seed the database and look at the data

```bash
python -m app.sim.seed
```

Expected output (the numbers are fixed):

```
Cleared existing data and seeded: {'hubs': 5, 'drivers': 20, 'trucks': 25, 'consignments': 166, 'pings': 17,
'events': 25, 'alerts': 5, 'messages': 5}
```

`messages` is 5 in mock mode (the first notifications were logged). In twilio mode it is 0, because the seed never sends.

**What the demo data contains**

| Truck | Story | Alert it should produce |
|---|---|---|
| MH12AB1234 | Loaded at Pune, parked 6 hours | held at hub, to the Pune hub manager |
| KA25CD5678 | Hubballi, no driver, departure 90 min overdue | departure delayed and held at hub, to the Hubballi hub manager |
| KA22EF9012 | In the Bengaluru workshop, ready for 3 hours, not dispatched | ready not dispatched, Bengaluru hub manager |
| KA01JK7788 | Stopped on the highway (NH48) for 80 minutes | stopped on route, to the **fleet manager** |
| 13 others | In transit between hubs | none |
| 4 others | Loaded at a hub, about to leave | none yet |
| 4 others | Empty, parked at a hub | none |

Hubs: Hubballi, Pune, Bengaluru, Belgaum, Hyderabad. Hub manager phones (when `DEMO_PHONE` is empty):
Hubballi `+919000000001`, Pune `+919000000002`, Bengaluru `+919000000003`, Belgaum `+919000000004`, Hyderabad `+919000000005`.

**Look inside the database** (optional, needs the `sqlite3` command):

```bash
sqlite3 vrl.db ".tables"
sqlite3 -header -column vrl.db "select id, truck_no, type, status, escalation_level, notified_level from alerts;"
sqlite3 -header -column vrl.db "select id, direction, phone, role, alert_id, status, substr(body,1,50) from messages;"
sqlite3 -header -column vrl.db "select truck_no, status, current_hub_id, is_loaded from trucks limit 10;"
```

Expected: 8 tables (`alerts consignments drivers events hubs messages pings trucks`) and 5 alerts, ids 1 to 5.

---

## 3. Read API tour

Start the server (no `--reload`, so it also works for the simulation later):

```bash
uvicorn app.main:app
```

Leave it running in its own terminal and use another terminal for curl. Open http://localhost:8000/docs for the
interactive API page, where every endpoint can be tried from the browser.

| Command | What to check |
|---|---|
| `curl localhost:8000/health` | `{"status":"ok"}` or similar |
| `curl localhost:8000/hubs` | 5 hubs with id, name, latitude, longitude, manager name and phone |
| `curl localhost:8000/trucks` | 25 trucks with status, `is_idle`, `load_pct`, `eta_minutes`, `minutes_at_hub`, `delay_reason`, `owner_role` |
| `curl 'localhost:8000/trucks?hub_id=2'` | only trucks at, from or heading to hub 2 |
| `curl localhost:8000/trucks/MH12AB1234` | detail with its alerts and parcels; `minutes_at_hub` about 360, `is_idle` true |
| `curl localhost:8000/trucks/NOPE` | 404 |
| `curl localhost:8000/alerts` | 5 alerts, newest first, each with `owner_role`, `age_minutes`, `is_escalated` |
| `curl 'localhost:8000/alerts?status=open'` | the same 5 (all open) |
| `curl localhost:8000/kpis` | see below |

Seeded KPIs: `idle_trucks` 2, `open_alerts` 5, `acknowledged_alerts` 0, `escalated_alerts` 0, `in_transit` 13,
`at_hub` 10, `stopped` 1, `on_time_departure_pct` about 64 (from the 14 past departures), `reason_pending` 2.
All numbers are computed when you ask, from the current time; nothing derived is stored.

---

## 4. Alerts and acknowledging

Acknowledge alert 1 (the Pune truck) with a reason, directly through the API:

```bash
curl -X POST localhost:8000/alerts/1/ack -H 'Content-Type: application/json' -d '{"reason":"no_driver"}'
curl 'localhost:8000/alerts?status=acknowledged'
curl localhost:8000/kpis        # acknowledged_alerts is now 1, delay_reason_counts.no_driver is 1
```

Allowed reasons: `waiting_load`, `no_driver`, `docks_full`, `leaving_now`, `ready`, `no_reply`.

Error cases to try:

| Request | Expected |
|---|---|
| `POST /alerts/999/ack` | 404 |
| `POST /alerts/1/ack` with `{"reason":"banana"}` | 422 |
| acknowledge a resolved alert | 409 |

Acknowledging does not close the alert. The rules engine resolves it by itself when the condition clears (for example when
the truck leaves). Acknowledging only stops the "no reply" escalation (section 6).

---

## 5. WhatsApp bot in mock mode (nothing is sent)

In mock mode the bot only writes to the `messages` table, and you play the person replying with `curl`.

**1. See what was "sent"** (after a seed in mock mode):

```bash
curl localhost:8000/messages
curl 'localhost:8000/messages?alert_id=1'
curl 'localhost:8000/messages?phone=%2B919000000002'      # a '+' must be written %2B in a URL
```

Expected: 5 outbound messages, oldest first. Each starts with who it is for, e.g. `[To: Hub manager · Pune]`, then the
alert number, the truck, how long, and the reply instructions with the options `1 Waiting for load`, `2 No driver`,
`3 Docks full`, `4 Leaving now`, `5 Ready`. The stopped-truck message goes to the fleet manager and says `Reply OK`.

**2. Reply as the Pune hub manager** (one open alert, so a bare number works):

```bash
curl -X POST localhost:8000/whatsapp/mock/incoming -H 'Content-Type: application/json' \
  -d '{"from_phone": "+919000000002", "body": "2"}'
```

Expected: a confirmation naming the truck and "No driver". Check `curl localhost:8000/alerts` (alert 1 is
`acknowledged` with reason `no_driver`).

**3. Try the other forms**

| Body | From | Expected |
|---|---|---|
| `2` | Hubballi `+919000000001` | two alerts are open for Hubballi (2 and 3), so the bot lists their ids and asks for `<id> <choice>` |
| `2 2` | Hubballi | alert 2 gets reason "No driver" |
| `3 no driver` | Hubballi | words work as well as numbers |
| `#3 docks full` | Hubballi | a `#` is fine |
| `ok` | Bengaluru `+919000000003` (one open alert) | a hub manager must give a reason: the bot asks for one and lists the options |
| `ok` | Hubballi | two alerts are open, so the bot asks for the alert id first |
| `ok` | the fleet manager phone from `.env` | the stopped-truck alert (5) is acknowledged |
| `7` or `hello` | anyone | the bot answers with a help message |
| `1` | `+919999999999` (unknown phone) | "There is no open alert for this number." |
| `4 1` | Pune (alert 4 is Bengaluru's) | "Alert 4 isn't assigned to this number." |

The reply is also written to `/messages` (an inbound row and the bot's reply row, both status `mock`).

---

## 6. Rules and escalation

The rules run in three places: after the seed, with `python -m app.sim.run_rules`, and inside the simulation job. They
raise, escalate and resolve alerts, then (mock mode) the notifier messages whoever the alert now sits with.

Thresholds (all in `app/config.py`, overridable in `.env`): idle after 3 hours, departure delayed after 60 minutes, stopped
on route after 60 minutes of speed 0, ready-not-dispatched after 60 minutes, GPS offline after 30 minutes without a ping.

Escalation, counted from when the alert was created:

| Time | Owner |
|---|---|
| start | hub manager (level 0); road alerts (stopped, GPS offline) start with the fleet manager (level 1) |
| 30 min after the hub manager was messaged with no reply | fleet manager, reason set to `no_reply` |
| 2 hours | fleet manager |
| 4 hours | director |

Levels only go up. An acknowledgement (any reason) stops the 30-minute no-reply escalation but not the 2 and 4 hour ones.

You cannot wait hours, so watch escalation by speeding up time in section 8 (at factor 60, 30 minutes take 30 real seconds,
2 hours take 2 real minutes). Each escalation shows up as a new message in `GET /messages`, addressed to the new owner.

`python -m app.sim.run_rules` runs on **real** time only; the simulated clock lives inside the server process.

---

## 7. Geofence by hand with `POST /pings`

You can act as a GPS device. A truck's state changes only after **10 minutes of unbroken pings** on one side of the 500 m
circle, so send three pings 5 minutes apart. Do this on a freshly seeded database and keep the server running.

**a) Arrival.** Pick an in-transit truck, find where it is heading, then send pings at that hub:

```bash
curl localhost:8000/trucks/KA01AB2101                       # note destination_hub_name, is_loaded true
curl localhost:8000/hubs                                    # note that hub's id, latitude, longitude
LAT=18.5204; LNG=73.8567                                    # put the destination hub's coordinates here
for m in 1 6 11; do
  TS=$(date -u -d "+${m} minutes" +%Y-%m-%dT%H:%M:%SZ)
  curl -s -X POST localhost:8000/pings -H 'Content-Type: application/json' \
    -d "{\"truck_no\":\"KA01AB2101\",\"latitude\":$LAT,\"longitude\":$LNG,\"ts\":\"$TS\",\"speed_kmph\":0}"; echo
done
```

Expected: the first two replies have `"events":[]`, the third has `"events":["arrived"]` and `"status":"at_hub"`.
Then `curl localhost:8000/trucks/KA01AB2101`: status `at_hub`, `is_loaded` false, parcels `delivered`.
Check the event: `sqlite3 -header -column vrl.db "select * from events where truck_no='KA01AB2101' order by id desc limit 1;"`
(the database stores the event type in capitals, e.g. `ARRIVED`).

**b) Departure.** Pick a loaded truck waiting at a hub (for example `KA25BC6614`), find its hub coordinates, then ping
about 5 km north of the hub (add `0.05` to the latitude) at minutes 1, 6 and 11. The third reply shows
`"events":["departed"]` and `"status":"in_transit"`. The new `events` row carries the truck's old `planned_departure`
(that is what the on-time KPI uses); the truck's `planned_departure` is cleared and its parcels become `in_transit`.

**c) Stopped.** Ping an in-transit truck at one spot outside every hub with `"speed_kmph":0` at minutes 1, 6 and 11. The
third reply says `"status":"stopped"`. Send one more ping five minutes later (minute 16) with `"speed_kmph":40` and it returns to `in_transit`. Use a fresh truck
for each experiment, because leftover pings from an earlier try change the result.
(The stopped-on-route alert still needs 60 minutes of speed-0 pings.)

**d) Things that must not change anything**

| Request | Expected |
|---|---|
| the same ping twice (same truck and `ts`) | second reply `"stored": false` |
| pings inside the hub a truck is already at | no event, `arrived_at_hub` unchanged |
| a ping that flips in and out of the 500 m edge every 5 minutes | no event until it stays on one side for 10 minutes |
| unknown truck | 404 |
| `ts` without a timezone (`2030-01-01T10:00:00`), latitude 91, negative speed | 422 |

When you finish experimenting, reset (`POST /sim/reset`, section 8), because the test pings sit a few minutes in the future.

---

## 8. Simulation demo (the main show)

The simulation moves the trucks, confirms arrivals and departures, raises and escalates alerts and logs the WhatsApp
messages, all on a clock you can speed up. It starts only when you ask. Start the server **without `--reload`**
(a reload would drop the simulated clock).

```bash
# stop any old server, then:
rm -f vrl.db vrl.db-shm vrl.db-wal                  # only needed if the schema changed
python -m app.sim.seed
uvicorn app.main:app
```

In another terminal:

```bash
curl localhost:8000/sim/status                      # {"running":false,"factor":1.0,"simulated_time":...}
curl localhost:8000/kpis                            # note idle_trucks 2, open_alerts 5
curl -X POST localhost:8000/sim/start -H 'Content-Type: application/json' -d '{"factor": 60}'
```

Right after start the KPIs must still equal the seeded values. Then watch (repeat every 10 or 20 seconds):

```bash
curl localhost:8000/sim/status                      # simulated_time races ahead: 60 simulated seconds per real second
curl localhost:8000/trucks | python3 -c "import sys,json; from collections import Counter; print(Counter(t['status'] for t in json.load(sys.stdin)))"
curl localhost:8000/kpis
curl localhost:8000/alerts
curl localhost:8000/messages
```

What you should see over the first few real minutes (at factor 60, one real minute is one simulated hour):

- in-transit trucks get closer and arrive; the number `in_transit` falls and `at_hub` rises; their parcels turn `delivered`
  and the trucks become empty (`is_loaded` false);
- loaded trucks waiting at hubs leave 0 to 20 simulated minutes after their planned time; `on_time_departure_pct` moves;
- the four planted trucks stay put and their five alerts stay open;
- some leaving trucks may raise a `held_at_hub` alert if they wait more than 3 hours, which resolves when they leave;
- after 30 simulated minutes (30 real seconds) with no reply, the hub alerts get reason `no_reply` and a message goes to
  the fleet manager; after 2 and 4 simulated hours the fleet manager and then the director are messaged;
- `gps_offline` never appears (every truck keeps pinging).

Reply to a message while the simulation runs (section 5, step 2) and watch the alert become `acknowledged`
and the no-reply escalation stop.

Controls:

| Command | Effect |
|---|---|
| `curl -X POST localhost:8000/sim/start -d '{"factor": 120}' -H 'Content-Type: application/json'` | changes the speed while running |
| `curl -X POST localhost:8000/sim/stop` | pause; `simulated_time` stays where it is |
| `curl -X POST localhost:8000/sim/start` | resume with the last factor |
| `curl -X POST localhost:8000/sim/reset` | stop, real clock again, database equals a fresh seed |

Good to know: `factor` runs from 1 to 1000 (0 or 2000 gives 422). Above about 360, one 5-second tick covers more than 30
simulated minutes, so trucks lag behind the clock (each truck sends at most 6 pings per tick). If you restart the server
in the middle of a run, `POST /sim/start` moves the clock up to the newest ping, or just call `POST /sim/reset`.
The job runs the notifier in mock mode only; it never sends real messages.

---

## 9. Real WhatsApp with Twilio

This is the only part that touches the outside world and uses your trial balance (each exchange uses about 2 free
messages). Mock mode keeps working exactly as before when you switch back. Because the new trial sandbox has no
"when a message comes in" field, the bot **polls** Twilio for your replies instead of being called.

**One-time setup**

1. On your phone, send `join <your-sandbox-code>` to your sandbox WhatsApp number (Twilio console, Messaging, Try it out,
   WhatsApp). The join lasts 72 hours; send it again after that. WhatsApp only accepts bot messages within 24 hours of
   your last message to the sandbox number, so send it (or any text) shortly before testing.
2. `.env` (one line each, restart the server after every change):

   ```
   WHATSAPP_MODE=twilio
   TWILIO_INBOUND=poll
   TWILIO_ACCOUNT_SID=...
   TWILIO_AUTH_TOKEN=...
   TWILIO_WHATSAPP_FROM=whatsapp:+<your sandbox number>
   DEMO_PHONE=+91XXXXXXXXXX            # your own number: every role (hub, fleet, director) messages you
   ```

   In twilio mode the app refuses to start and names the missing variable if one is absent. The token is never printed.
3. Reseed after changing `DEMO_PHONE` (hub manager numbers are stored at seed time): stop the server,
   `rm -f vrl.db vrl.db-shm vrl.db-wal`, then `python -m app.sim.seed`. It prints `'messages': 0`, because the seed never
   sends in twilio mode.

**Step 1. One message to check the setup**

```bash
python -m app.sim.send_test +91XXXXXXXXXX "hello from the control tower"
```

Expected: `status=sent sid=SM...` and the text arrives on your phone. `status=failed` means the reason is in the log
(error 63016 = outside the 24-hour window or not joined: message the sandbox first). It writes nothing to the database.

**Step 2. Preview, then send the alerts**

```bash
python -m app.sim.notify                 # dry run: prints who gets what, how many against the cap of 20; sends nothing
python -m app.sim.notify --yes           # really sends 5 messages; the first failure stops the run
```

Expected: 5 WhatsApp messages on your phone, `[To: Hub manager · Pune]` and so on. Check `curl localhost:8000/messages`
(status `sent`, with a Twilio `provider_sid`).

**Step 3. Reply, in two ways**

First by hand, one poll at a time:

```bash
# reply on WhatsApp first, e.g.  1 2   (alert 1, reason 2 = No driver)
python -m app.sim.poll --once            # dry run: lists what Twilio returned and which messages it WOULD answer
python -m app.sim.poll --once --yes      # answers them
```

`Listed N message(s)` on the first line shows whether Twilio returned your reply. If it says `Listed 0` while your reply
is in the Twilio console log, send me that output (the `to` filter for WhatsApp numbers is the one thing not confirmed).

Then live: `uvicorn app.main:app` polls every 5 seconds in the background. Reply on WhatsApp and the answer comes back
within a few seconds. Check `curl localhost:8000/alerts` (the alert is acknowledged with your reason).

Do not run `python -m app.sim.poll` (loop mode) at the same time as the server, and use one uvicorn worker.

What the poller deliberately does: answers each incoming message once; ignores messages older than 10 minutes or from before
the server started; ignores `join ...` messages and its own messages; allows at most 5 bot replies per minute; never
retries a failed reply. With several open alerts on your one number, reply with the alert id (`1 2`). Swipe-replies (quoting
a message) only work in webhook mode.

**If a send failed:** the alert stays marked as notified and is not re-sent automatically.

```bash
python -m app.sim.notify --retry-failed          # dry run
python -m app.sim.notify --yes --retry-failed    # re-sends alerts whose latest message failed
```

**Webhook mode (later, needs ngrok):** `TWILIO_INBOUND=webhook`, `PUBLIC_BASE_URL=https://<your-ngrok-address>`, and the
webhook URL `<that>/whatsapp/webhook` (POST) in the sandbox settings, if your Twilio account has that field. A wrong
signature returns 403.

Switch back to mock mode any time by setting `WHATSAPP_MODE=mock` and restarting. You can also run the simulation in
twilio mode, but the job never sends messages there; use `python -m app.sim.notify --yes` when you want them to go out.

---

## 9b. Telegram instead of WhatsApp (optional, uses no Twilio balance)

Full setup and the `.env` names are in `backend/README.md` ("Telegram bot"). The short manual test with your phone:

1. Telegram, search **@BotFather**, send `/newbot`, copy the token into `.env` as `TELEGRAM_BOT_TOKEN`.
   Set `WHATSAPP_MODE=telegram` (one line only). Never paste the token anywhere else.
2. Open your new bot, press **Start**, send any text.
3. Stop the server, then from `backend/`: `python -m app.sim.telegram_chats` prints your chat id.
   Put it in `.env` as `TELEGRAM_DEMO_CHAT_ID=<id>` (every role then uses your chat).
4. `python -m app.sim.send_test <id> "hello"` should print `status=sent` and the text arrives on your phone.
5. `python -m app.sim.seed`, then `python -m app.sim.notify` (dry run, lists 5 messages to `tg:<id>`), then
   `python -m app.sim.notify --yes`: the 5 alerts arrive in Telegram.
6. `uvicorn app.main:app`, then reply `1 2` in Telegram. Within about 3 seconds the bot confirms, alert 1 is
   Acknowledged in `/alerts` and in the dashboard feed, and the Messages panel shows your reply with its role.
   `curl localhost:8000/config` says `telegram`, so the mock reply box is hidden.
7. Safeguards to try: `/start` gets a welcome, `ok 99` is refused as not assigned, and a message from another
   Telegram account is ignored without an answer.
8. Optional: `TELEGRAM_AUTO_NOTIFY=true` plus Reset demo and 60x makes the simulator send the alerts by itself.
   Leave it `false` normally. Set `WHATSAPP_MODE=mock` again to go back to the offline demo.

---

## 10. Quick pass/fail checklist

- [ ] `pytest -q` shows 327 passed; `ruff check .` and `ruff format --check .` are clean
- [ ] Seed prints 5 alerts; `/kpis` shows `idle_trucks` 2 and `open_alerts` 5
- [ ] `/alerts` shows the five planted alerts with the right owners
- [ ] A mock reply `2` from Pune acknowledges alert 1; Hubballi `2` asks for an id
- [ ] Three pings at a hub, 5 minutes apart, give an `arrived` event, delivered parcels and an empty truck
- [ ] `POST /sim/start` with factor 60 moves `simulated_time`; trucks arrive; planted alerts stay open; no `gps_offline`
- [ ] After 30 simulated minutes the no-reply escalation messages the fleet manager
- [ ] `POST /sim/reset` returns the database to the seeded state
- [ ] (Twilio) `send_test` arrives, `notify --yes` sends 5, a reply on WhatsApp is acknowledged within seconds

---

## 11. Frontend (reads from the backend)

The dashboard has no data of its own. It polls the backend every 5 seconds: `/hubs`, `/trucks`, `/alerts`, `/kpis`
and `/sim/status`, and the hub dropdown adds `?hub_id=`.

1. Terminal 1, from `backend/`: `uvicorn app.main:app --reload` (seed first: `python -m app.sim.seed`).
2. Terminal 2: `cd frontend && npm install && npm run dev`, then open http://localhost:5173.
   The backend address is `VITE_API_BASE_URL` (see `frontend/.env.example`; default `http://localhost:8000`).
3. Compare with curl on a fresh seed: Idle trucks 2, Open alerts 5, On-time departures 64 %, Avg hours at hub about 2 h (1.9 to 2.0, it varies a little between seeds).
4. Hub dropdown: pick Pune. The KPI cards, alert feed and inbound list narrow to Pune. "Pune" means trucks at,
   from or heading to Pune, so the idle table can include a truck parked at Hubballi that is heading to Pune.
5. Acknowledge alert 1 with the curl from section 4. Within 5 seconds the feed shows it as Acknowledged and the
   Open alerts card says "1 acknowledged".
6. Demo speed: **Pause** calls `/sim/stop`, **60x** and **300x** call `/sim/start`. The header badge shows Live while it
   runs, and the clock is the simulated time. Use 300x at most: 600x makes trucks fall behind the clock.
7. **Reset demo** calls `/sim/reset` and goes back to the seeded numbers from step 3.
8. Stop the backend: the badge turns red (Offline) and a banner says it can't reach the backend, while the last data
   stays on screen. Start it again and the page recovers by itself.

9. **Messages** panel at the bottom lists `/messages`, newest first. In mock mode it also has a reply box:
   pick "Send as" (the dropdown lists each phone that outgoing messages were sent to, labelled by role), type e.g.
   `ack 1`, press Send and the bot's reply appears under the box. Try `ack 1`, then the reason number it asks for,
   and watch alert 1 change in the feed. If `.env` sets `DEMO_PHONE`, every message goes to one number, so the
   dropdown has a single entry labelled with all its roles.
10. `curl localhost:8000/config` returns only `{"whatsapp_mode":"mock"}`. With `WHATSAPP_MODE=twilio` the reply box
    is not shown at all (real people reply on their phones).

The dashboard has no Ack button: acknowledging happens through WhatsApp (or curl), the feed just reflects it.

---

## 12. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `no such column` or `no such table` errors, empty alerts | old database from before a schema change: stop the server, `rm -f vrl.db vrl.db-shm vrl.db-wal`, reseed |
| Empty lists from the API | you seeded or started the server from a different folder: always run from `backend/` |
| Seed prints `messages: 0` | expected in twilio mode; in mock mode check `.env` for a duplicate `WHATSAPP_MODE` line |
| Fleet or director never messaged | `FLEET_MANAGER_PHONE` or `DIRECTOR_PHONE` empty (skipped and logged), or `DEMO_PHONE` unset in twilio mode |
| Mock reply answers "There is no open alert for this number" | that phone was never messaged: take the phone from `GET /messages` |
| `/whatsapp/mock/incoming` returns 404 | `WHATSAPP_MODE` is not `mock` |
| Twilio mode: server will not start | a Twilio variable is missing; the error names it |
| `status=failed`, error 63016 | outside the 24-hour window or sandbox not joined: send `join <code>` / any text to the sandbox first |
| `poll --once` says `Listed 0` | your reply is older than 10 minutes, it was sent before you started, or the `to` filter problem: send me the output |
| Simulation seems frozen at factor 1 | real time: each truck pings every 5 simulated minutes; use factor 60 |
| After a server restart the sim looks odd | `POST /sim/start` re-syncs the clock to the data, or `POST /sim/reset` |
| Port already in use | an old server is still running: `pgrep -fa uvicorn`, stop it |
| `POST /pings` gives 422 | `ts` needs a timezone (`...Z`), latitude within ±90, longitude within ±180, speed 0 or more |

---

## 13. Quick reference

Endpoints: `GET /health /hubs /trucks /trucks/{truck_no} /alerts /kpis /messages /sim/status`,
`POST /alerts/{id}/ack /pings /sim/start /sim/stop /sim/reset /whatsapp/mock/incoming` (mock mode),
`POST /whatsapp/webhook` (twilio mode, webhook inbound).

Commands (from `backend/`): `python -m app.sim.seed`, `python -m app.sim.run_rules`, `python -m app.sim.notify [--yes] [--retry-failed]`,
`python -m app.sim.send_test <phone> "<text>"`, `python -m app.sim.poll [--once] [--yes]`, `uvicorn app.main:app`, `pytest -q`.

More detail: `docs/architecture.md` (design), `docs/progress.md` (what is done), `backend/README.md`.
