from sqlmodel import Session

from app.database import create_db_and_tables, engine
from app.services.rules import evaluate


def main() -> None:
    """Run the alert rules once and print what changed."""
    create_db_and_tables()
    with Session(engine) as session:
        result = evaluate(session)
    engine.dispose()
    print("Rules run:", result)


if __name__ == "__main__":
    main()
