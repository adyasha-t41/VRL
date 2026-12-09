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

## Demo run with the simulator

The simulation moves the trucks, confirms arrivals and departures, and runs the rules and the (mock) notifier on a timer.
It starts only when you ask for it, and it runs inside the server, so start the server **without `--reload`**.

```bash
# from backend/ (delete vrl.db* first if the schema changed)
python -m app.sim.seed                          # demo data: 5 alerts, 2 idle trucks
uvicorn app.main:app                            # no --reload
curl -X POST localhost:8000/sim/start -H 'Content-Type: application/json' -d '{"factor": 60}'
curl localhost:8000/sim/status                  # {"running": true, "factor": 60, "simulated_time": ...}
curl localhost:8000/trucks                      # watch positions, statuses and arrivals change
curl localhost:8000/alerts; curl localhost:8000/kpis; curl localhost:8000/messages
curl -X POST localhost:8000/sim/stop            # pause; simulated time stays where it is
curl -X POST localhost:8000/sim/reset           # back to a fresh seed, real clock, simulation stopped
```

- `factor` is simulated seconds per real second (1 = real time, up to 1000). With 60, one real hour is 60 simulated hours.
- The planted trucks stay planted (their five alerts stay open and escalate with time); the other trucks keep pinging, so
  nothing goes GPS-offline. Moving trucks arrive and their parcels become delivered; loaded trucks at a hub leave 0 to 20
  minutes after their planned time (so the on-time KPI moves). Some of those may raise a held-at-hub alert first.
- Each truck pings every 5 simulated minutes, at most 6 pings per tick. With the default 5 s tick, a factor above about
  360 means one tick covers more than 30 simulated minutes, so trucks lag behind the clock instead of keeping up.
- Mock WhatsApp mode only: the job runs the notifier in mock mode and never sends in twilio mode.
- The simulated clock lives in the server process: `python -m app.sim.run_rules` and other scripts see real time. If you
  restart the server mid-run, `POST /sim/start` moves the clock up to the newest ping, or call `POST /sim/reset`.
- You can also send your own pings: `POST /pings` with `truck_no`, `latitude`, `longitude`, `ts` (with a timezone) and
  optional `speed_kmph`.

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
returns 404 when `WHATSAPP_MODE` is not `mock`.
`python -m app.sim.notify` in mock mode just logs the messages, like the seed. After a mock seed, unanswered hub alerts escalate to the fleet
manager 30 minutes later, once `python -m app.sim.run_rules` runs.

## WhatsApp bot (Twilio)

`WHATSAPP_MODE=twilio` sends real messages through the Twilio WhatsApp sandbox. Mock mode is unchanged.
Nothing sends by accident: the seed and `run_rules` never send, and `notify` only sends with `--yes`.

There are two ways for incoming replies to reach the bot (`TWILIO_INBOUND`):

- `poll` (the default): the server asks Twilio for new messages every `TWILIO_POLL_SECONDS` (5). No ngrok and
  no webhook setting are needed. Use this on the new trial sandbox, which has no "when a message comes in" field.
- `webhook`: Twilio calls `POST /whatsapp/webhook` (needs ngrok, `PUBLIC_BASE_URL` and the sandbox webhook field).
  Only this mode understands swipe-replies (quoted messages); polling cannot see them and uses the normal matching
  (an alert id in your text, the one waiting alert, or the bot asks for `<alert id> <choice>`).

### Test with your phone in poll mode (no ngrok)

1. Join the sandbox: send the `join <code>` message from your phone to the sandbox number (Twilio console,
   Messaging, Try it out, WhatsApp). The join lasts 72 hours; send it again after that. Polling ignores
   `join ...` messages.
2. Set `.env` (restart the server after every change):

   ```
   WHATSAPP_MODE=twilio
   TWILIO_INBOUND=poll
   TWILIO_ACCOUNT_SID=...
   TWILIO_AUTH_TOKEN=...
   TWILIO_WHATSAPP_FROM=whatsapp:+17372508034     # your own sandbox number; polling lists messages sent TO it
   DEMO_PHONE=+91XXXXXXXXXX                       # your number, so every role messages you
   ```

   The server refuses to start in twilio mode if a Twilio variable is missing.
3. Check the setup with one message: `python -m app.sim.send_test +91XXXXXXXXXX "hello"`. It prints
   `status=sent sid=SM...` and writes nothing to the database.
4. Seed (delete `vrl.db*` first if the schema changed, and reseed after changing `DEMO_PHONE`), then look before
   sending: `python -m app.sim.seed`, `python -m app.sim.notify`. Without `--yes` this only prints who would get
   what, and how many against the cap (`MAX_MESSAGES_PER_RUN`).
5. Send for real: `python -m app.sim.notify --yes`. It stops at the first failed send.
6. Reply from your phone with `<alert id> <choice>`, for example `1 2`. First try one poll by hand:
   `python -m app.sim.poll --once` prints what Twilio listed and which messages it would answer, and answers none.
   `python -m app.sim.poll --once --yes` answers them.
7. Start the server (`uvicorn app.main:app` from `backend/`). It polls in the background and answers each new
   message once. Check `curl localhost:8000/messages`.

Polling rules, so history is never replayed and the bot never loops:
- only messages sent TO your sandbox number with direction `inbound` are answered, so it never answers itself;
- messages older than `INBOUND_MAX_AGE_MINUTES` (10), or older than the moment the server started, are ignored
  (keep the PC clock in sync: if it runs ahead of Twilio's, a message sent right after startup can be skipped);
  `--once` skips the start-time rule so you can send first and poll after;
- `join ...` messages and any MessageSid already stored as an inbound row are skipped;
- at most `BOT_MAX_REPLIES_PER_MINUTE` (5) replies per minute; the rest wait for a later poll;
- a failed reply is logged and never retried; a failed poll is logged (error type only) and the next one runs.

Run only one poller, and uvicorn with a single worker: `python -m app.sim.poll` (loop mode, live) and the server's
own poller must not run at the same time, or a message could be answered twice.

Each exchange (your reply and the bot's answer) uses about 2 of the trial's free messages, so keep the cap low.

### Webhook mode (needs ngrok)

Set `TWILIO_INBOUND=webhook` and `PUBLIC_BASE_URL=https://pulp-reviving-rack.ngrok-free.dev` (exactly the address
Twilio calls, no trailing path: the signature is checked against it). In the sandbox settings set "When a message
comes in" to `https://pulp-reviving-rack.ngrok-free.dev/whatsapp/webhook` with method POST.
`TWILIO_VALIDATE_SIGNATURE=false` turns the check off for debugging only. A message Twilio delivers twice is
answered once.

### If a send failed

A failed send shows as status `failed` in `/messages` (the reason is in the server log, usually Twilio error
63016). The alert stays marked as notified and is **not** re-sent automatically. Fix the cause, then:

```bash
python -m app.sim.notify --retry-failed          # dry run: shows the retries
python -m app.sim.notify --yes --retry-failed    # re-sends alerts whose latest message failed
```

Retries only cover open alerts, count against the same cap and stop at the first failure.

WhatsApp only delivers free-form messages within 24 hours of your last message to the number. Outside that
window sends fail (error 63016), so message the sandbox first. The bot's replies are sent like any other message.

## Telegram bot

`WHATSAPP_MODE=telegram` sends alerts to a real Telegram chat through a bot and reads replies back through the
same parser and acknowledge path as WhatsApp. Only one channel is active at a time (`mock`, `twilio` or `telegram`);
mock is unchanged. It uses polling only (`getUpdates`): no webhook, no ngrok, no public URL, and no new package.
Messages are plain text (no parse mode).

`.env` names (the token lives only in `.env` and is never printed or logged):

| Name | Meaning |
|---|---|
| `WHATSAPP_MODE=telegram` | turns the channel on |
| `TELEGRAM_BOT_TOKEN` | the token BotFather gives you (secret) |
| `TELEGRAM_DEMO_CHAT_ID` | demo: every role (hub, fleet, director) uses this one chat, like `DEMO_PHONE` |
| `TELEGRAM_FLEET_MANAGER_CHAT_ID`, `TELEGRAM_DIRECTOR_CHAT_ID` | their chats, when no demo chat is set |
| `TELEGRAM_HUB_CHAT_IDS` | JSON, hub name to chat id, e.g. `{"Pune": "111", "Hubballi": "222"}` |
| `TELEGRAM_POLL_SECONDS` | how often to ask Telegram for replies (default 3) |
| `TELEGRAM_AUTO_NOTIFY` | default `false` (see below) |

Chat ids are stored in `messages.phone` as `tg:<chat id>`, with the usual `role`, so `/messages` and the dashboard
log work as before. A person must message the bot first (Telegram does not let a bot start a chat), so:

```bash
# 1. In Telegram, talk to @BotFather, send /newbot, copy the token into .env (TELEGRAM_BOT_TOKEN)
# 2. Set WHATSAPP_MODE=telegram in .env (keep only one WHATSAPP_MODE line)
# 3. Open your new bot in Telegram, press Start and send any text
# 4. With the server stopped (two programs reading one bot conflict), from backend/:
python -m app.sim.telegram_chats              # prints your chat id; it does not consume the messages
# 5. Put it in .env as TELEGRAM_DEMO_CHAT_ID=<chat id>, then check the setup:
python -m app.sim.send_test <chat id> "hello" # one message, writes nothing to the database
python -m app.sim.seed                        # in telegram mode the seed sends nothing
python -m app.sim.notify                      # dry run: shows what would be sent
python -m app.sim.notify --yes                # sends the alerts to your chat
uvicorn app.main:app                          # starts the poller; reply "1 2" in Telegram
```

Sending follows the Twilio rules: the message row and the alert's `notified_level` are saved before the call, a
failed send is never retried by itself (`notify --yes --retry-failed`), a run sends at most `MAX_MESSAGES_PER_RUN`
and stops at the first failure. By default alerts go out only through `notify --yes`. With
`TELEGRAM_AUTO_NOTIFY=true` (telegram mode only) the simulator's scheduled job also sends them, with the same cap
and stop-after-first-failure; leave it off unless you want the demo to message the chat by itself.

Replies: the bot ignores messages older than `INBOUND_MAX_AGE_MINUTES` or than the app start, messages from bots,
non-text updates, updates it already handled (also after a restart), and chats that are not configured, silently.
`/start` gets a short welcome from anyone. Replies are capped at `BOT_MAX_REPLIES_PER_MINUTE`, and an explicit
alert id only works for an alert that chat was actually messaged about. `GET /config` reports the channel, and the
dashboard shows its mock reply box only in mock mode.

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
