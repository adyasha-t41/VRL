import argparse
import textwrap

from sqlmodel import Session

from app.config import settings
from app.database import create_db_and_tables, engine
from app.services.notifier import Plan, notify, plan
from app.services.sender import get_sender


def format_plan(todo: Plan, cap: int) -> str:
    """Describe exactly what a run would send."""
    lines = [
        f"Would send {len(todo.send)} message(s) (cap {cap} per run); "
        f"{len(todo.capped)} over the cap, {len(todo.skipped)} skipped for no phone."
    ]
    for item in todo.send:
        retry = " (RETRY of a failed send)" if item.is_retry else ""
        lines.append(f"- alert #{item.alert.id} to {item.role.value} {item.phone}{retry}")
        lines.append(textwrap.indent(item.body, "    "))
    for item in todo.capped:
        lines.append(f"- over the cap, not sent: alert #{item.alert.id} to {item.phone}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Notify owners; in twilio and telegram mode only a dry run unless --yes is given."""
    parser = argparse.ArgumentParser(description="Send alert notifications.")
    parser.add_argument("--yes", action="store_true", help="really send (twilio or telegram)")
    parser.add_argument(
        "--retry-failed", action="store_true", help="also re-send alerts whose last message failed"
    )
    args = parser.parse_args(argv)
    create_db_and_tables()
    with Session(engine) as session:
        if settings.whatsapp_mode != "mock":
            print(format_plan(plan(session, args.retry_failed), settings.max_messages_per_run))
            if not args.yes:
                print("\nDry run: nothing was sent. Add --yes to send.")
                return 0
        result = notify(session, get_sender(), args.retry_failed)
        print("Notifier:", result)
    engine.dispose()
    return 1 if result.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
