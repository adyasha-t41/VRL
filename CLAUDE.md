# VRL Control Tower – rules for Claude

Read docs/architecture.md before starting any task.

## Git
- Never run git commit, push, reset, checkout, rebase or merge. I handle all git myself.
- You may run git status and git diff.

## Scope
- I own /backend only. Do not touch /frontend.
- Build only what the current task asks. No extra features, no over-engineering.
- Ask before adding a new dependency.

## Code
- Python 3.11+, FastAPI, SQLModel, SQLite.
- Structure: app/api (routes), app/models, app/services (rules, geofence, whatsapp), app/sim (GPS simulator), app/config.py.
- All thresholds (radius, dwell hours, escalation times) live in app/config.py.
- Type hints and short docstrings. Keep functions small.
- Secrets only in .env (never hard-code Twilio keys).
- clock.advance() is used by tests and by the simulator (which runs inside the server process): the time offset lives inside one process and does not affect a separately running script such as python -m app.sim.run_rules.
- Always start the server from backend/ (the default SQLite path is relative, so another folder creates a different database).

## Workflow
- Before coding, state a short plan and wait for my OK.
- After a change, tell me how to run or test it.
