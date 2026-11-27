"""Parsing durations (45m, 1h30m), deadlines (5pm, tomorrow 18:00) and natural-language task text."""

import re
import math
from datetime import datetime, timedelta

from .clock import get_local_now


# 4. Deadline, Duration & Heatmap Formatter
def parse_duration_seconds(val: str) -> int | None:
    """
    Parses flexible duration inputs into exact integer seconds.
    Supports:
      - Compound: '1h30m', '1h 30m 15s', '25m 30s'
      - Fractional: '1.5h' (5400s), '0.5h' (1800s), '2.5m' (150s)
      - Plain seconds: '30s', '90s'
      - Plain numbers: '25' -> 25 minutes (1500s)
    Rejects:
      - Negative values ('-10m')
      - Non-positive totals (0s)
      - Floating-point overflow / infinity / NaN
      - Unrecognized formats
    """
    if not val:
        return None
    val = str(val).strip().lower()
    
    # Reject explicit negatives and non-finite floats
    if "-" in val or "inf" in val or "nan" in val:
        return None

    # Plain integer or float (default to minutes)
    try:
        n = float(val)
        if math.isinf(n) or math.isnan(n):
            return None
        # Clamp to reasonable bounds: maximum 1440 minutes (24 hours)
        if 0 < n <= 1440:
            return int(round(n * 60))
        return None
    except ValueError:
        pass

    # Normalize whitespace
    clean = val.replace(" ", "")
    
    # Regex matching optional float hours, optional float minutes, optional float seconds
    pattern = r'^(?:([0-9]+(?:\.[0-9]+)?)h)?(?:([0-9]+(?:\.[0-9]+)?)m)?(?:([0-9]+(?:\.[0-9]+)?)s)?$'
    match = re.match(pattern, clean)
    if match and (match.group(1) or match.group(2) or match.group(3)):
        try:
            h = float(match.group(1)) if match.group(1) else 0.0
            m = float(match.group(2)) if match.group(2) else 0.0
            s = float(match.group(3)) if match.group(3) else 0.0
            if any(math.isinf(x) or math.isnan(x) for x in (h, m, s)):
                return None
            total_sec = int(round(h * 3600 + m * 60 + s))
            if total_sec > 0:
                return total_sec
            return None
        except Exception:
            return None

    return None


def parse_duration(val: str) -> int | None:
    """Parses duration string into total minutes. Backward-compatible with existing commands."""
    sec = parse_duration_seconds(val)
    if sec is None:
        return None
    return max(1, int(round(sec / 60)))


def parse_due_input(val_str: str, now: datetime = None):
    """
    Parses complex due inputs into (date_str, time_str).
    Supports:
    - Special keywords: 'midnight' (23:59), 'noon' (12:00)
    - Relative offsets: 'in 2h', 'in 30m', 'in 1.5 hours', 'in 45 mins'
    - Times: '18:00', '6pm', '6:00pm', '6:00 pm', '6 pm', '9:30am'
    - Dates: 'tomorrow', 'today', '2026-09-19'
    - Combinations: 'tomorrow 6pm', '2026-09-19 18:00', 'today 18:30'
    """
    if not val_str:
        return (None, None)
    if now is None:
        now = get_local_now()

    val = str(val_str).strip().lower()
    res_date = None
    res_time = None

    # Date parsing
    if "tomorrow" in val:
        res_date = (now + timedelta(days=1)).strftime("%Y-%m-%d")
    elif "today" in val:
        res_date = now.strftime("%Y-%m-%d")
    else:
        dm = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', val)
        if dm:
            res_date = dm.group(1)

    # Relative offset parsing: 'in 2h', 'in 30m', 'in 1.5h', 'in 45 mins'
    rel_m = re.search(r'\bin\s+([0-9]+(?:\.[0-9]+)?)\s*(h|hr|hrs|hours?|m|min|mins|minutes?)\b', val)
    if rel_m:
        try:
            amt = float(rel_m.group(1))
            unit = rel_m.group(2)
            if not math.isinf(amt) and not math.isnan(amt) and amt > 0:
                if unit.startswith("h"):
                    target_dt = now + timedelta(hours=amt)
                else:
                    target_dt = now + timedelta(minutes=amt)
                if not res_date:
                    res_date = target_dt.strftime("%Y-%m-%d")
                res_time = target_dt.strftime("%H:%M")
                return (res_date, res_time)
        except Exception:
            pass

    # Keyword times: 'midnight' -> 23:59, 'noon' -> 12:00
    if "midnight" in val:
        res_time = "23:59"
    elif "noon" in val:
        res_time = "12:00"
    else:
        # Time parsing: 12h format (e.g. 6pm, 6:00pm, 6:00 pm, 6 pm)
        # Note: negative lookbehind ensures no leading negative sign or word char (e.g. rejects -6pm)
        m12 = re.search(r'(?<![-\w])([1-9]|1[0-2])(?::([0-5]\d))?\s*(am|pm)\b', val)
        if m12:
            h = int(m12.group(1))
            m = int(m12.group(2)) if m12.group(2) else 0
            p = m12.group(3)
            if p == "pm" and h != 12:
                h += 12
            elif p == "am" and h == 12:
                h = 0
            res_time = f"{h:02d}:{m:02d}"
        else:
            # 24h format (e.g. 18:00, 09:30, 23:45)
            # Rejects negative values like -18:00 and ignores if followed by am/pm (like 0:00pm)
            m24 = re.search(r'(?<![-\w])([01]?\d|2[0-3]):([0-5]\d)(?!\s*(?:am|pm|[a-zA-Z]))\b', val)
            if m24:
                h = int(m24.group(1))
                m = int(m24.group(2))
                res_time = f"{h:02d}:{m:02d}"

    return (res_date, res_time)


def parse_due_time(val: str):
    """Normalizes due time strings ('18:30', '6pm', '6:00 pm', '4:15pm') to 24-hour 'HH:MM'."""
    _, t = parse_due_input(val)
    return t


_DURATION_REGEX = re.compile(
    r'\b(?:for|duration|dur)\s+([0-9]+(?:\.[0-9]+)?\s*(?:h|hr|hrs|hours?|m|min|mins|minutes?|s|sec|seconds?)(?:\s*(?:and\s*)?[0-9]+(?:\.[0-9]+)?\s*(?:m|min|mins|minutes?|s|sec|seconds?))?)\b',
    re.IGNORECASE
)


_PREP_DUE_REGEX = re.compile(
    r'\b(?:by|due|before)\s+('
    r'(?:today|tomorrow|\d{4}-\d{2}-\d{2})(?:\s+(?:at\s+)?(?:[01]?\d|2[0-3]):[0-5]\d|\s+(?:at\s+)?(?:[1-9]|1[0-2])(?::[0-5]\d)?\s*(?:am|pm)|midnight|noon)?'
    r'|(?:[01]?\d|2[0-3]):[0-5]\d(?!\s*(?:am|pm|[a-zA-Z]))'
    r'|(?:[1-9]|1[0-2])(?::[0-5]\d)?\s*(?:am|pm)'
    r'|midnight|noon'
    r')\b'
    r'|'
    r'\bat\s+('
    r'(?:[01]?\d|2[0-3]):[0-5]\d(?!\s*(?:am|pm|[a-zA-Z]))'
    r'|(?:[1-9]|1[0-2])(?::[0-5]\d)?\s*(?:am|pm)'
    r'|midnight|noon'
    r')\b'
    r'|'
    r'\b(in\s+[0-9]+(?:\.[0-9]+)?\s*(?:h|hr|hrs|hours?|m|min|mins|minutes?))\b',
    re.IGNORECASE
)


_TRAILING_DUE_REGEX = re.compile(
    r'\s+('
    r'(?:today|tomorrow|\d{4}-\d{2}-\d{2})(?:\s+(?:at\s+)?(?:[01]?\d|2[0-3]):[0-5]\d|\s+(?:at\s+)?(?:[1-9]|1[0-2])(?::[0-5]\d)?\s*(?:am|pm)|midnight|noon)?'
    r'|(?:at\s+|@\s+)?(?:[01]?\d|2[0-3]):[0-5]\d(?!\s*(?:am|pm|[a-zA-Z]))'
    r'|(?:at\s+|@\s+)?(?:[1-9]|1[0-2])(?::[0-5]\d)?\s*(?:am|pm)'
    r'|in\s+[0-9]+(?:\.[0-9]+)?\s*(?:h|hr|hrs|hours?|m|min|mins|minutes?)'
    r'|midnight|noon'
    r')([.!?])?$',
    re.IGNORECASE
)


def normalize_duration_str(raw_dur: str) -> str:
    s = raw_dur.lower()
    s = re.sub(r'\band\b', ' ', s)
    s = re.sub(r'\bhours?\b|\bhrs?\b', 'h', s)
    s = re.sub(r'\bminutes?\b|\bmins?\b', 'm', s)
    s = re.sub(r'\bseconds?\b|\bsecs?\b', 's', s)
    s = re.sub(r'\s+', '', s)
    return s


def parse_natural_task(
    raw_title: str,
    explicit_due: str | None = None,
    explicit_duration: int | None = None,
    now: datetime | None = None
) -> dict:
    if now is None:
        now = get_local_now()

    working_title = raw_title.strip()
    extracted_date = None
    extracted_time = None
    extracted_duration = None

    # 1. Duration extraction (if not explicitly overridden by --duration)
    if explicit_duration is None:
        dur_match = _DURATION_REGEX.search(working_title)
        if dur_match:
            raw_dur_str = dur_match.group(1)
            norm_dur = normalize_duration_str(raw_dur_str)
            parsed_dur = parse_duration(norm_dur)
            if parsed_dur is not None:
                extracted_duration = parsed_dur
                match_end = dur_match.end()
                trailing_p = ""
                if match_end < len(working_title) and working_title[match_end] in ".!?":
                    trailing_p = working_title[match_end]
                    match_end += 1
                working_title = (working_title[:dur_match.start()] + trailing_p + " " + working_title[match_end:]).strip()

    # 2. Due extraction (if not explicitly overridden by --due)
    if explicit_due is None:
        while True:
            due_match = _PREP_DUE_REGEX.search(working_title)
            if due_match:
                candidate = next(g for g in due_match.groups() if g is not None).strip()
                p_date, p_time = parse_due_input(candidate, now=now)
                if p_date or p_time:
                    if p_date:
                        extracted_date = p_date
                    if p_time:
                        extracted_time = p_time
                    match_end = due_match.end()
                    trailing_p = ""
                    if match_end < len(working_title) and working_title[match_end] in ".!?":
                        trailing_p = working_title[match_end]
                        match_end += 1
                    working_title = (working_title[:due_match.start()] + trailing_p + " " + working_title[match_end:]).strip()
                    continue
            break

        if not extracted_time and not extracted_date:
            trail_match = _TRAILING_DUE_REGEX.search(working_title)
            if trail_match:
                candidate = trail_match.group(1).strip()
                punc = trail_match.group(2) or ""
                p_date, p_time = parse_due_input(candidate, now=now)
                if p_date or p_time:
                    extracted_date = p_date
                    extracted_time = p_time
                    working_title = working_title[:trail_match.start()].strip() + punc

    # Clean parentheses left empty e.g. "()" or "( )"
    clean_title = re.sub(r'\(\s*\)', '', working_title)
    clean_title = re.sub(r'\s+', ' ', clean_title).strip()
    clean_title = re.sub(r'\s+([.!?,])', r'\1', clean_title)

    if not clean_title and raw_title.strip():
        clean_title = raw_title.strip()

    return {
        "title": clean_title,
        "due_date": extracted_date,
        "due_time": extracted_time,
        "duration_minutes": explicit_duration if explicit_duration is not None else extracted_duration
    }
