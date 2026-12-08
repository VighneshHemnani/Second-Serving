"""The app reads and shows times in New York, whatever timezone the database uses.

Form input is attached to America/New_York before it is sent to PostgreSQL.
Times coming back are converted to New York for display. A naive value from
the database is treated as UTC.
"""

from datetime import timezone
from zoneinfo import ZoneInfo

APP_TZ = ZoneInfo("America/New_York")


def attach_local(naive):
    """Interpret a naive datetime (typed by a user) as New York time."""
    return naive.replace(tzinfo=APP_TZ)


def to_local(value):
    """Convert a database datetime to New York time."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(APP_TZ)


def format_input_time(value):
    return "" if value is None else to_local(value).strftime("%Y-%m-%dT%H:%M")
