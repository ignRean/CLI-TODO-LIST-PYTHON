"""Local date and time (the browser's clock when running in Pyodide)."""

from datetime import datetime, timezone, timedelta

from . import runtime


# 2. Local Time & Date Utilities
def get_local_now():
    """Returns local wall-clock datetime using JS date interop for accuracy across timezones."""
    try:
        now_ms = int(runtime.window.Date.now())
        offset_min = int(runtime.window.Date.new().getTimezoneOffset())
        utc_dt = datetime.fromtimestamp(now_ms / 1000.0, timezone.utc)
        local_dt = (utc_dt - timedelta(minutes=offset_min)).replace(tzinfo=None)
        return local_dt
    except Exception:
        return datetime.now()


def utc_to_local(dt: datetime) -> datetime:
    """A UTC (or timezone-aware) datetime as local wall-clock time, without tzinfo."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        offset_min = int(runtime.window.Date.new().getTimezoneOffset())
        return (dt.astimezone(timezone.utc) - timedelta(minutes=offset_min)).replace(tzinfo=None)
    except Exception:
        return dt.astimezone().replace(tzinfo=None)


def get_local_date_str() -> str:
    """Returns current local calendar date string 'YYYY-MM-DD'."""
    try:
        raw_date = str(runtime.window.PyTodoBridge.getLocalISODate())
        if raw_date and len(raw_date) == 10:
            return raw_date
    except Exception:
        pass
    return get_local_now().strftime("%Y-%m-%d")
