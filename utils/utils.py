from datetime import datetime, time as dt_time
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_date as dj_parse_date


def safe_div(a, b):
    try:
        if a is None or b is None or b == 0:
            return None
        return a / b
    except Exception:
        return None

def parse_date(s: str | None):
    """Parse YYYY-MM-DD into an inclusive [start, end] datetime range in current TZ."""
    if not s:
        return None
    d = dj_parse_date(s)  # tolerant parsing of 'YYYY-MM-DD'
    if not d:
        return None
    start = datetime.combine(d, dt_time.min)
    end = datetime.combine(d, dt_time.max)
    if settings.USE_TZ:
        tz = timezone.get_current_timezone()
        start = timezone.make_aware(start, tz)
        end = timezone.make_aware(end, tz)
    return start, end

def minutes_to_seconds(s: str | None):
    """Convert minutes (string) to seconds (int)."""
    if not s:
        return None
    try:
        return int(s) * 60
    except Exception:
        return None