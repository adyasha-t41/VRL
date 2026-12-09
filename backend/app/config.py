from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TELEGRAM_PREFIX = "tg:"  # how a Telegram chat is stored in messages.phone


class Settings(BaseSettings):
    """App settings; secrets are read from .env, thresholds can be overridden there."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Secrets
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""  # with or without the "whatsapp:" prefix

    telegram_bot_token: SecretStr = SecretStr("")  # never printed or logged

    # Escalation contacts (single people, so they live here and not in a table)
    fleet_manager_phone: str = ""
    director_phone: str = ""
    demo_phone: str = ""  # when set, every WhatsApp recipient uses this number

    # Messaging channel: mock only logs, twilio is WhatsApp, telegram is a Telegram bot
    whatsapp_mode: Literal["mock", "twilio", "telegram"] = "mock"
    max_messages_per_run: int = 20  # safety cap on proactive messages per notify run
    twilio_inbound: Literal["poll", "webhook"] = "poll"  # how incoming messages reach the bot
    twilio_poll_seconds: int = 5
    inbound_max_age_minutes: int = 10  # polling ignores incoming messages older than this
    bot_max_replies_per_minute: int = 5  # loop guard for bot replies
    public_base_url: str = ""  # webhook mode: public address Twilio calls (ngrok)
    twilio_validate_signature: bool = True

    # Telegram (WHATSAPP_MODE=telegram). Recipients are chat ids, not phone numbers.
    telegram_demo_chat_id: str = ""  # when set, every role uses this chat (like demo_phone)
    telegram_fleet_manager_chat_id: str = ""
    telegram_director_chat_id: str = ""
    telegram_hub_chat_ids: dict[str, str] = {}  # hub name -> chat id, e.g. {"Pune": "123"}
    telegram_poll_seconds: int = 3
    telegram_auto_notify: bool = False  # true: the simulator's job also sends alerts (telegram)

    # Storage
    database_url: str = "sqlite:///./vrl.db"

    # CORS (Vite dev server; localhost and 127.0.0.1 are different origins)
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # Geofence
    geofence_radius_m: int = 500
    geofence_confirm_min: int = 10
    stopped_confirm_min: int = 10  # speed 0 outside every hub this long makes a truck "stopped"

    # Simulator (started only through POST /sim/start)
    sim_time_factor: float = 1  # simulated seconds per real second; 1 = real time
    sim_tick_seconds: int = 5
    sim_ping_interval_min: int = 5  # simulated minutes between pings of one truck

    # Idle and alert rules
    hub_idle_hours: float = 3
    departure_delayed_min: int = 60
    stopped_on_route_min: int = 60
    ready_not_dispatched_min: int = 60
    gps_offline_min: int = 30

    # Dashboard calculations
    avg_speed_kmph: int = 50
    on_time_grace_min: int = 15
    on_time_window_hours: int = 24

    # Escalation (hours since alert was raised)
    escalate_fleet_hours: float = 2
    escalate_fleet_no_reply_min: int = 30
    escalate_director_hours: float = 4

    @field_validator("telegram_hub_chat_ids", mode="before")
    @classmethod
    def _chat_ids_as_text(cls, value: object) -> object:
        """Accept numeric chat ids in the JSON (a chat id is stored as text)."""
        if isinstance(value, dict):
            return {str(name): str(chat_id) for name, chat_id in value.items()}
        return value

    def missing_twilio_settings(self) -> list[str]:
        """Names of the env variables twilio mode needs but lacks (never their values)."""
        needed = {
            "TWILIO_ACCOUNT_SID": self.twilio_account_sid,
            "TWILIO_AUTH_TOKEN": self.twilio_auth_token,
            "TWILIO_WHATSAPP_FROM": self.twilio_whatsapp_from,
        }
        if self.twilio_inbound == "webhook" and self.twilio_validate_signature:
            needed["PUBLIC_BASE_URL"] = self.public_base_url
        return [name for name, value in needed.items() if not value.strip()]

    def missing_telegram_settings(self) -> list[str]:
        """Names of the env variables telegram mode needs but lacks (never their values)."""
        if self.telegram_bot_token.get_secret_value().strip():
            return []
        return ["TELEGRAM_BOT_TOKEN"]

    def resolve_phone(self, phone: str) -> str:
        """Return demo_phone if set, else the given phone."""
        return self.demo_phone or phone

    def telegram_recipient(self, level: int, hub_name: str | None) -> str:
        """Stored address ('tg:<chat id>') for an escalation level; empty if no chat is set.

        The demo chat wins for every role. Otherwise level 0 is the hub's chat, 1 the fleet
        manager and 2 the director.
        """
        if self.telegram_demo_chat_id.strip():
            chat_id = self.telegram_demo_chat_id.strip()
        elif level == 0:
            chat_id = self.telegram_hub_chat_ids.get(hub_name or "", "")
        elif level == 1:
            chat_id = self.telegram_fleet_manager_chat_id
        else:
            chat_id = self.telegram_director_chat_id
        chat_id = chat_id.strip()
        return f"{TELEGRAM_PREFIX}{chat_id}" if chat_id else ""

    def telegram_chat_ids(self) -> set[str]:
        """Chats the bot may talk to: the demo chat alone if set, else every configured chat."""
        if self.telegram_demo_chat_id.strip():
            return {self.telegram_demo_chat_id.strip()}
        configured = {
            self.telegram_fleet_manager_chat_id,
            self.telegram_director_chat_id,
            *self.telegram_hub_chat_ids.values(),
        }
        return {chat_id.strip() for chat_id in configured if chat_id.strip()}

    def notifies_in_simulation(self) -> bool:
        """True if the simulator's job sends alerts: mock, or telegram with auto notify on."""
        return self.whatsapp_mode == "mock" or (
            self.whatsapp_mode == "telegram" and self.telegram_auto_notify
        )


settings = Settings()
