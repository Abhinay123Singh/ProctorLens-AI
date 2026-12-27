"""Display aware timestamps in the workstation's configured report timezone."""
from datetime import datetime, timedelta, timezone
import os
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def local_clock(value):
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return str(value)
    if stamp.tzinfo is None:
        return str(value)
    try:
        zone = ZoneInfo(os.getenv("PL_TIMEZONE", "Asia/Kolkata"))
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone(timedelta(hours=5, minutes=30))
    try:
        return stamp.astimezone(zone).isoformat(sep=" ", timespec="milliseconds")
    except (ValueError, OverflowError):
        return str(value)


def chronological_key(value):
    """Order absolute times together, then legacy wall times by their recorded values."""
    if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}-\d{2}[T ]", value):
        return 0, datetime.min
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is not None:
            return 2, stamp.astimezone(timezone.utc).replace(tzinfo=None)
        return 1, stamp
    except (ValueError, OverflowError):
        return 0, datetime.min
