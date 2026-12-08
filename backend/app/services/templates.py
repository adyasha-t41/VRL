from app.models.enums import AlertType, DelayReason

REASON_OPTIONS: list[tuple[int, str, DelayReason]] = [
    (1, "Waiting for load", DelayReason.WAITING_LOAD),
    (2, "No driver", DelayReason.NO_DRIVER),
    (3, "Docks full", DelayReason.DOCKS_FULL),
    (4, "Leaving now", DelayReason.LEAVING_NOW),
    (5, "Ready", DelayReason.READY),
]
HUB_SIDE_TYPES = (
    AlertType.HELD_AT_HUB,
    AlertType.DEPARTURE_DELAYED,
    AlertType.READY_NOT_DISPATCHED,
)


def fmt_duration(minutes: int) -> str:
    """Minutes as '45m' or '6h 5m'."""
    hours, mins = divmod(max(minutes, 0), 60)
    return f"{hours}h {mins}m" if hours else f"{mins}m"


def reason_label(reason: DelayReason) -> str:
    """Readable name of a delay reason."""
    labels = {r: label for _, label, r in REASON_OPTIONS}
    return labels.get(reason, reason.value.replace("_", " ").capitalize())


def context_line(alert_type: AlertType, truck_no: str, hub_name: str | None, minutes: int) -> str:
    """One sentence saying what is wrong with the truck."""
    held = fmt_duration(minutes)
    lines = {
        AlertType.HELD_AT_HUB: f"{truck_no} held at {hub_name} for {held}.",
        AlertType.DEPARTURE_DELAYED: f"{truck_no} at {hub_name} is {held} past planned departure.",
        AlertType.READY_NOT_DISPATCHED: (
            f"{truck_no} in the workshop at {hub_name} has been ready for {held}, not dispatched."
        ),
        AlertType.STOPPED_ON_ROUTE: f"{truck_no} has been stopped on route for {held}.",
        AlertType.GPS_OFFLINE: f"{truck_no} has had no GPS signal for {held}.",
    }
    return lines[alert_type]


def _options() -> str:
    return "\n".join(f"{number} {label}" for number, label, _ in REASON_OPTIONS)


def _reason_hint(alert_id: int) -> str:
    return (
        f'Reply with the alert number and the reason number, e.g. "{alert_id} 2" for No driver.\n'
        f"{_options()}"
    )


def hub_manager_message(alert_id: int, hub_name: str, context: str) -> str:
    """First message: asks the hub manager for a reason."""
    return f"[To: Hub manager · {hub_name}]\nAlert #{alert_id}: {context}\n{_reason_hint(alert_id)}"


def fleet_message(alert_id: int, context: str, asks_reason: bool, note: str | None) -> str:
    """Message to the fleet manager; asks for a reason only on hub-side alerts."""
    lines = [f"[To: Fleet manager]\nAlert #{alert_id}: {context}"]
    if note:
        lines.append(note)
    if asks_reason:
        lines.append("Reply OK to acknowledge, or give the reason.")
        lines.append(_reason_hint(alert_id))
    else:
        lines.append(f'Reply OK to acknowledge (or "{alert_id} OK" if several alerts are open).')
    return "\n".join(lines)


def director_message(alert_id: int, context: str, age_minutes: int) -> str:
    """Short summary for the director."""
    return (
        f"[To: Director]\nAlert #{alert_id} unresolved for {fmt_duration(age_minutes)}: {context}\n"
        f"The fleet manager was notified. Reply OK to acknowledge."
    )


def help_text() -> str:
    """Reply to text the bot does not understand."""
    return (
        "Sorry, I did not understand that.\n"
        'Reply with the alert number and the reason number, e.g. "12 2" for No driver, '
        "or OK to acknowledge.\n"
        f"{_options()}\n"
        "If only one alert is waiting, the reason number alone works."
    )


def ambiguity_text(alert_ids: list[int]) -> str:
    """Several alerts are waiting; ask which one."""
    ids = ", ".join(f"#{i}" for i in alert_ids)
    return (
        f"You have {len(alert_ids)} open alerts: {ids}.\n"
        'Reply with the alert number and your answer, e.g. "' + f'{alert_ids[0]} 2".'
    )


def reason_needed_text(alert_id: int) -> str:
    """A hub manager said OK without a reason."""
    return f"Please give a reason for alert #{alert_id}.\n{_reason_hint(alert_id)}"


def confirmation_text(alert_id: int, truck_no: str, reason: DelayReason | None) -> str:
    """The reply was recorded."""
    what = f"reason {reason_label(reason)}" if reason else "no reason given"
    return f"Thanks. Alert #{alert_id} ({truck_no}) acknowledged, {what}."


def not_assigned_text(alert_id: int) -> str:
    """An explicit id that was never sent to this number."""
    return f"Alert {alert_id} isn't assigned to this number."


def resolved_text(alert_id: int) -> str:
    """The alert is already resolved."""
    return f"Alert #{alert_id} is already resolved. Thank you."


def no_open_alert_text() -> str:
    """Nothing is waiting for this number."""
    return "There is no open alert for this number."
