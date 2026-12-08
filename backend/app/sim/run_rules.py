from sqlmodel import Session

from app.config import settings
from app.database import create_db_and_tables, engine
from app.services.notifier import notify
from app.services.rules import evaluate


def main() -> None:
    """Run the alert rules once, then (mock mode only) send notifications."""
    create_db_and_tables()
    with Session(engine) as session:
        print("Rules run:", evaluate(session))
        if settings.whatsapp_mode == "mock":
            print("Notifier:", notify(session))
        else:
            print("Notifier: skipped (whatsapp_mode is not mock)")
    engine.dispose()


if __name__ == "__main__":
    main()
