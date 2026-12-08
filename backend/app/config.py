from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App settings; secrets are read from .env, thresholds can be overridden there."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Secrets
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_whatsapp_from: str = ""  # with or without the "whatsapp:" prefix

    # Escalation contacts (single people, so they live here and not in a table)
    fleet_manager_phone: str = ""
    director_phone: str = ""
    demo_phone: str = ""  # when set, every WhatsApp recipient uses this number

    # WhatsApp
    whatsapp_mode: Literal["mock", "twilio"] = "mock"
    max_messages_per_run: int = 20  # safety cap on proactive messages per notify run
    twilio_inbound: Literal["poll", "webhook"] = "poll"  # how incoming messages reach the bot
    twilio_poll_seconds: int = 5
    inbound_max_age_minutes: int = 10  # polling ignores incoming messages older than this
    bot_max_replies_per_minute: int = 5  # loop guard for bot replies
    public_base_url: str = ""  # webhook mode: public address Twilio calls (ngrok)
    twilio_validate_signature: bool = True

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

    def resolve_phone(self, phone: str) -> str:
        """Return demo_phone if set, else the given phone."""
        return self.demo_phone or phone


settings = Settings()
