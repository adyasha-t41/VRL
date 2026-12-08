import argparse
import time

from sqlmodel import Session

from app import clock
from app.config import settings
from app.database import create_db_and_tables, engine
from app.services import poller
from app.services.sender import make_client, validate_twilio_config


def _show_dry_run(session: Session, client: object) -> None:
    """Print what a poll found and what it would do, without acting."""
    listed, candidates = poller.inspect_inbound(session, client)
    print(f"Listed {listed} message(s) sent to {settings.twilio_whatsapp_from}")
    for item in candidates:
        verdict = f"ignored: {item.reason}" if item.reason else "WOULD ANSWER"
        print(f"- {item.sid} from {item.phone} at {item.sent_at}: {item.body!r} -> {verdict}")
    print("\nDry run: nothing was answered. Add --yes to answer.")


def _show_result(result: poller.PollResult) -> None:
    """Print what a poll did."""
    print(f"Listed {result.listed}, answered {len(result.handled)}, ignored {len(result.ignored)}")
    for item in result.handled:
        print(f"- from {item.phone}: {item.body!r} -> {item.reply!r}")
    for sid, reason in result.ignored:
        print(f"- ignored {sid}: {reason}")
    if result.capped or result.reply_failed:
        print(f"capped {result.capped}, failed replies {result.reply_failed}")


def main(argv: list[str] | None = None) -> int:
    """Poll Twilio for incoming messages once (--once) or in a live loop."""
    parser = argparse.ArgumentParser(description="Poll Twilio for incoming WhatsApp messages.")
    parser.add_argument(
        "--once", action="store_true", help="poll one time (a dry run without --yes)"
    )
    parser.add_argument("--yes", action="store_true", help="with --once: really answer")
    args = parser.parse_args(argv)
    if settings.whatsapp_mode != "twilio":
        print("WHATSAPP_MODE is mock: there is nothing to poll.")
        return 1
    validate_twilio_config()
    create_db_and_tables()
    client = make_client()
    if args.once:
        with Session(engine) as session:
            if not args.yes:
                _show_dry_run(session, client)
                return 0
            _show_result(poller.poll_inbound(session, client))
        return 0
    started = clock.now()
    print(f"Polling every {settings.twilio_poll_seconds}s and answering live. Ctrl+C stops.")
    try:
        while True:
            result = poller.poll_safely(client, started)
            if result and (result.handled or result.capped):
                _show_result(result)
            time.sleep(settings.twilio_poll_seconds)
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
