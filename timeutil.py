"""All times in the app are shown in Nigerian time (Africa/Lagos)."""
from datetime import datetime
from zoneinfo import ZoneInfo

LAGOS = ZoneInfo("Africa/Lagos")


def now_lagos() -> datetime:
    return datetime.now(LAGOS)


def to_lagos(value) -> datetime:
    """Accepts an ISO string from Supabase (UTC) or a datetime."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return value.astimezone(LAGOS)


def fmt(value) -> str:
    if not value:
        return "—"
    return to_lagos(value).strftime("%d %b %Y, %I:%M %p")
