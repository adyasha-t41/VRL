import argparse

from app.config import settings
from app.models.enums import MessageStatus
from app.services.sender import get_sender


def main(argv: list[str] | None = None) -> int:
    """Send one test message to check the setup; writes nothing to the database."""
    parser = argparse.ArgumentParser(description="Send one test WhatsApp or Telegram message.")
    parser.add_argument(
        "phone", help="twilio: E.164 number, e.g. +919876543210; telegram: the chat id"
    )
    parser.add_argument("text")
    args = parser.parse_args(argv)
    if settings.whatsapp_mode == "mock":
        print("WHATSAPP_MODE is mock: nothing was sent. Set WHATSAPP_MODE=twilio or telegram.")
        return 1
    result = get_sender().send(args.phone, args.text)
    print(f"status={result.status.value} sid={result.provider_sid}")
    return 0 if result.status == MessageStatus.SENT else 1


if __name__ == "__main__":
    raise SystemExit(main())
