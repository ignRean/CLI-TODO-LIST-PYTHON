"""Reminders: browser notifications, a calendar (.ics) file with alarms, and email reminders.

* Browser notifications ('config notifications on', web app): js/notify.js asks
  get_reminder_schedule() what's coming up and shows a notification 15 minutes before
  each deadline, plus at 23:00 and 23:45 while tasks are still open. With a pairing key the
  device also signs up for push (js/push.js), and the server sends the same reminders when
  PyTodo is closed (db/migrations/2026-12-12-push-notifications.sql, supabase/functions/
  pytodo-push). Without one they only work while PyTodo is open (a background tab is fine).
* Calendar file ('calendar', or 'export ics'): timed tasks as calendar events with an
  alarm 15 minutes before the deadline, so the phone's own calendar rings.
* Email ('config email you@example.com'): the server sends deadline reminders and an
  end-of-day summary (see db/migrations/2026-11-27-task-meta-and-email.sql and
  supabase/functions/pytodo-email). Needs a pairing key, and a confirmed address.
"""

import inspect
import json
import re
from datetime import datetime, timedelta, timezone

from .. import runtime
from ..ansi import C_BOLD, C_CYAN, C_GRAY, C_GREEN, C_RED, C_RESET, C_YELLOW
from ..clock import get_local_date_str, get_local_now
from ..storage import get_local_todos, get_pairing_code

LEAD_MINUTES = 15
MIDNIGHT_WARNINGS = ((60, "1 hour"), (15, "15 minutes"))
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[A-Za-z]{2,}$")


def _today_open():
    today = get_local_date_str()
    return today, [t for t in get_local_todos() if (t.get("task_date") or today) == today and not t.get("done")]


def get_reminder_schedule() -> str:
    """Today's notification plan as JSON, for js/notify.js. Each entry has a stable 'key'
    (so it's shown once), the local deadline 'due' and 'lead_min' (how long before it)."""
    today, open_tasks = _today_open()
    events = []
    for t in open_tasks:
        items = [(t, None)] + [(t, s) for s in t.get("subtasks", []) if isinstance(s, dict) and not s.get("done")]
        for parent, sub in items:
            item = sub or parent
            due = str(item.get("due_time") or "")
            if not _HHMM.match(due):
                continue
            label = f"[{item.get('id')}] {item.get('title', '')}"
            if sub is not None:
                label += f" (in {parent.get('title', '')})"
            events.append({
                "key": f"due:{item.get('uuid') or item.get('id')}:{today}:{due}",
                "kind": "due",
                "title": f"Due at {due}",
                "body": label,
                "due": f"{today}T{due}:00",
                "lead_min": LEAD_MINUTES,
                "task_id": str(item.get("id")),
            })
    if open_tasks:
        try:
            next_day = (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")
        except ValueError:
            next_day = None
        if next_day:
            names = ", ".join(f"[{t['id']}] {t.get('title', '')}" for t in open_tasks[:4])
            if len(open_tasks) > 4:
                names += f" and {len(open_tasks) - 4} more"
            n = len(open_tasks)
            for lead, label in MIDNIGHT_WARNINGS:
                events.append({
                    "key": f"midnight:{today}:{lead}",
                    "kind": "midnight",
                    "title": f"{label} to midnight",
                    "body": f"{n} open task{'s move' if n != 1 else ' moves'} to history at midnight: {names}",
                    "due": f"{next_day}T00:00:00",
                    "lead_min": lead,
                })
    return json.dumps(events)


async def _maybe_await(value):
    return (await value) if inspect.isawaitable(value) else value


_NOTIFY_STATES = ("on", "off", "blocked", "unsupported")

# Why reminders only come while PyTodo is open, per js/push.js pushState()
_PUSH_REASONS = {
    "no-key": "link a pairing key ('link generate') to get them with PyTodo closed",
    "unsupported": "this browser can't receive push; on iPhone, add PyTodo to the Home Screen",
    "not-configured": "push isn't set up for this site",
    "server-missing": "push isn't set up on the server yet",
    "error": "couldn't sign this device up for push; it tries again when PyTodo starts",
}


def _push_state(bridge):
    """js/push.js pushState(), or None for a web client without push."""
    try:
        state = str(bridge.getPushState())
    except Exception:
        return None
    return state if state == "active" or state in _PUSH_REASONS else None


async def notifications_command(subargs):
    """config notifications [on|off|test]"""
    bridge = getattr(runtime.window, "PyTodoBridge", None)
    try:
        state = str(bridge.getNotifications())
    except Exception:
        state = None
    if state not in _NOTIFY_STATES:
        return (f"{C_YELLOW}[i] Notifications only work in the web app.{C_RESET} "
                f"{C_GRAY}In a terminal, 'calendar' gives you phone alarms instead.{C_RESET}")
    what = f"15 minutes before each deadline, and at 23:00 / 23:45 while tasks are open"
    if not subargs:
        push = _push_state(bridge)
        on_msg = f"{C_GREEN}[●] Notifications are on:{C_RESET} {what}."
        if push == "active":
            on_msg += " They arrive even with PyTodo closed."
        elif push:
            on_msg = f"{C_GREEN}[●] Notifications are on:{C_RESET} {what}, only while PyTodo is open ({_PUSH_REASONS[push]})."
        msgs = {
            "on": on_msg,
            "off": f"{C_GRAY}[○] Notifications are off. 'config notifications on' turns them on.{C_RESET}",
            "blocked": f"{C_YELLOW}[!] This site's notifications are blocked in your browser settings. Allow them there, then run 'config notifications on'.{C_RESET}",
            "unsupported": f"{C_YELLOW}[!] This browser can't show notifications. On iPhone, add PyTodo to the Home Screen first.{C_RESET}",
        }
        return msgs[state]
    choice = subargs[0].lower()
    if choice in ("on", "yes", "true", "1", "enable"):
        result = str(await _maybe_await(bridge.setNotifications("on")))
        if result == "on":
            push = _push_state(bridge)
            if push == "active":
                more = "They arrive even with PyTodo closed. 'config notifications test' sends one through the server."
            elif push:
                more = f"They need PyTodo open in a tab ({_PUSH_REASONS[push]}). 'config notifications test' sends one now."
            else:
                more = "They need PyTodo open in a tab (it can be in the background). 'config notifications test' sends one now."
            return f"{C_GREEN}[✔] Notifications on:{C_RESET} {what}.\n{C_GRAY}{more}{C_RESET}"
        if result == "blocked":
            return f"{C_YELLOW}[!] The browser blocked notifications for this site. Allow them in the site settings, then try again.{C_RESET}"
        if result == "unsupported":
            return f"{C_YELLOW}[!] This browser can't show notifications. On iPhone, add PyTodo to the Home Screen first.{C_RESET}"
        return f"{C_YELLOW}[!] Notifications weren't allowed (the permission prompt was dismissed). Run 'config notifications on' to ask again.{C_RESET}"
    if choice in ("off", "no", "false", "0", "disable"):
        await _maybe_await(bridge.setNotifications("off"))
        return f"{C_GRAY}[○] Notifications off.{C_RESET}"
    if choice == "test":
        result = str(await _maybe_await(bridge.testNotification()))
        if result == "sent":
            return f"{C_GREEN}[✔] Test notification sent.{C_RESET}"
        if result == "queued":
            return f"{C_GREEN}[✔] Test sent through the server. It arrives within a minute, even if you close PyTodo now.{C_RESET}"
        if result == "limit":
            return f"{C_YELLOW}[!] That's enough test notifications for today. Try again tomorrow.{C_RESET}"
        return f"{C_YELLOW}[!] Couldn't show a notification ({result}). Run 'config notifications on' first.{C_RESET}"
    return f"{C_RED}Error: Use 'config notifications on', 'off' or 'test'.{C_RESET}"


# --- Calendar file (.ics) ---
def _ics_escape(text: str) -> str:
    return (str(text).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _ics_fold(line: str) -> str:
    """Lines longer than 75 bytes continue on the next line after a space (RFC 5545),
    without splitting a multi-byte character."""
    if len(line.encode("utf-8")) <= 75:
        return line
    parts, cur, limit = [], b"", 75
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > limit:
            parts.append(cur.decode("utf-8"))
            cur, limit = b"", 74
        cur += b
    parts.append(cur.decode("utf-8"))
    return "\r\n ".join(parts)


def _ics_time(dt: datetime) -> str:
    return dt.strftime("%Y%m%dT%H%M%S")  # floating local time: the calendar's own time zone


def build_calendar() -> tuple:
    """(ics text, number of events) for open tasks with a deadline, today and later."""
    today = get_local_date_str()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    events = []
    untimed_today = []
    for t in get_local_todos():
        date = t.get("task_date") or today
        if t.get("done") or date < today:
            continue
        items = [(t, None)] + [(t, s) for s in t.get("subtasks", []) if isinstance(s, dict) and not s.get("done")]
        timed = False
        for parent, sub in items:
            item = sub or parent
            due = str(item.get("due_time") or "")
            if not _HHMM.match(due):
                continue
            timed = timed or sub is None
            try:
                due_dt = datetime.strptime(f"{date} {due}", "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            est = item.get("duration_minutes") if isinstance(item.get("duration_minutes"), int) else None
            start = due_dt - timedelta(minutes=est or LEAD_MINUTES)
            title = item.get("title", "")
            summary = title if sub is None else f"{title} ({parent.get('title', '')})"
            desc = f"PyTodo task [{item.get('id')}], due {due}"
            if est:
                desc += f", estimate {est}m"
            notes = parent.get("notes") if sub is None else None
            if notes:
                desc += "\n" + "\n".join(f"- {n}" for n in notes[:10])
            ev = [
                "BEGIN:VEVENT",
                f"UID:{item.get('uuid') or item.get('id')}-{date}@pytodo",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_ics_time(start)}",
                f"DTEND:{_ics_time(due_dt)}",
                f"SUMMARY:{_ics_escape(summary)}",
                f"DESCRIPTION:{_ics_escape(desc)}",
                "BEGIN:VALARM",
                "ACTION:DISPLAY",
                f"DESCRIPTION:{_ics_escape(f'{summary} is due at {due}')}",
                f"TRIGGER;RELATED=END:-PT{LEAD_MINUTES}M",
                "END:VALARM",
            ]
            if est and est > LEAD_MINUTES:
                ev += ["BEGIN:VALARM", "ACTION:DISPLAY",
                       f"DESCRIPTION:{_ics_escape(f'Time to start: {summary} ({est}m, due {due})')}",
                       "TRIGGER:PT0S", "END:VALARM"]
            ev.append("END:VEVENT")
            events.append(ev)
        if not timed and date == today:
            untimed_today.append(t)
    if untimed_today:
        try:
            d0 = datetime.strptime(today, "%Y-%m-%d")
        except ValueError:
            d0 = None
        if d0:
            names = "\n".join(f"- [{t['id']}] {t.get('title', '')}" for t in untimed_today[:15])
            events.append([
                "BEGIN:VEVENT",
                f"UID:midnight-{today}@pytodo",
                f"DTSTAMP:{stamp}",
                f"DTSTART:{_ics_time(d0 + timedelta(hours=23, minutes=45))}",
                f"DTEND:{_ics_time(d0 + timedelta(hours=23, minutes=59))}",
                f"SUMMARY:{_ics_escape(f'PyTodo: {len(untimed_today)} open task(s) expire at midnight')}",
                f"DESCRIPTION:{_ics_escape(names)}",
                "BEGIN:VALARM", "ACTION:DISPLAY",
                f"DESCRIPTION:{_ics_escape('15 minutes to midnight in PyTodo')}",
                "TRIGGER:PT0S", "END:VALARM",
                "END:VEVENT",
            ])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//PyTodo CLI//PyTodo 2.8.0//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH", "X-WR-CALNAME:PyTodo"]
    for ev in events:
        lines += ev
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n", len(events)


def cli_calendar(args):
    """
    Syntax: calendar   (or ics / export ics)
    Downloads your open tasks that have deadlines as a calendar file (.ics), each with an
    alarm 15 minutes before the deadline. Open the file on your phone (or import it into
    Google / Apple / Outlook calendar) to get the phone's own alarms. Untimed tasks for
    today get one reminder at 23:45. Export again after you change deadlines.
    """
    content, count = build_calendar()
    if count == 0:
        return (f"{C_GRAY}No open tasks with deadlines to put in a calendar.{C_RESET} "
                f"Give one a time first, e.g. {C_CYAN}add Report by 5pm{C_RESET} or {C_CYAN}edit 1 --due 17:00{C_RESET}.")
    filename = f"pytodo_{get_local_date_str()}.ics"
    if any(a.lower() in ("--raw", "raw", "-r") for a in args):
        return content
    try:
        save = runtime.window.PyTodoBridge.downloadFile
    except Exception:
        save = None
    if save is None:
        return content
    try:
        save(filename, content, "text/calendar")
    except Exception as err:
        return f"{C_RED}Error: Couldn't save the calendar file: {err}{C_RESET}"
    return (f"{C_GREEN}[✔] Calendar file saved:{C_RESET} {C_CYAN}{filename}{C_RESET} ({count} event{'s' if count != 1 else ''})\n"
            f"{C_GRAY}Open it on your phone or import it into your calendar app to get alarms 15 minutes before each deadline.{C_RESET}")


# --- Email reminders (server side: Supabase) ---
async def _rpc(fn: str, params: dict):
    """(data, error) from a Supabase RPC through the bridge."""
    try:
        call = runtime.window.PyTodoBridge.supabaseRpc
    except Exception:
        return None, "cloud sync isn't available here"
    try:
        raw = await _maybe_await(call(fn, json.dumps(params)))
    except Exception as err:
        return None, str(err)
    if not isinstance(raw, str):
        return None, "cloud sync isn't available here"
    try:
        res = json.loads(raw)
    except ValueError:
        return None, "unexpected reply from the server"
    return res.get("data"), res.get("error")


def _time_zone():
    """(IANA zone name or None, minutes ahead of UTC) for the server's schedule."""
    name = None
    try:
        val = runtime.window.PyTodoBridge.getTimeZone()
        name = val if isinstance(val, str) and re.fullmatch(r"[A-Za-z_]+(?:/[A-Za-z0-9_+\-]+)*", val) else None
    except Exception:
        pass
    now = get_local_now()
    offset = round((now - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds() / 60 / 15) * 15
    return name, int(max(-14 * 60, min(14 * 60, offset)))


def _server_error(err: str) -> str:
    low = str(err).lower()
    if "could not find the function" in low or "does not exist" in low or "schema cache" in low:
        return (f"{C_YELLOW}[!] Email reminders aren't set up on the server yet.{C_RESET} {C_GRAY}(The app owner needs to run "
                f"db/migrations/2026-11-27-task-meta-and-email.sql and deploy supabase/functions/pytodo-email.){C_RESET}")
    if "rate" in low or "too many" in low:
        return f"{C_YELLOW}[!] Too many requests. Try again later.{C_RESET}"
    return f"{C_YELLOW}[!] Couldn't reach the server: {err}{C_RESET}"


async def email_command(subargs):
    """config email [<address> | verify <code> | digest <HH:MM|off> | off | unsubscribe <token>]"""
    if subargs and subargs[0].lower() == "unsubscribe":
        # From the link in a reminder email (the web app fills this in); works without a key
        token = subargs[1].strip().lower() if len(subargs) > 1 else ""
        if not re.fullmatch(r"[0-9a-f]{64}", token):
            return f"{C_RED}Error: That unsubscribe link looks incomplete. Copy the whole link from the email.{C_RESET}"
        data, err = await _rpc("pytodo_email_unsubscribe", {"p_token": token})
        if err:
            return _server_error(err)
        if data is True:
            return f"{C_GREEN}[✔] Unsubscribed. PyTodo won't email you again, and the address was deleted.{C_RESET}"
        return f"{C_GRAY}Already unsubscribed: no reminders are being sent to that address.{C_RESET}"

    code = get_pairing_code()
    if not code:
        return (f"{C_YELLOW}[!] Email reminders are tied to your pairing key.{C_RESET} "
                f"Run {C_CYAN}link generate{C_RESET} first, then {C_CYAN}config email you@example.com{C_RESET}.")
    if not subargs or subargs[0].lower() in ("status", "info"):
        data, err = await _rpc("pytodo_email_status", {"p_code": code})
        if err:
            return _server_error(err)
        if not isinstance(data, dict) or not data.get("email"):
            return (f"{C_GRAY}[○] No email reminders.{C_RESET} Set them up with {C_CYAN}config email you@example.com{C_RESET}: "
                    f"a reminder {LEAD_MINUTES} minutes before each deadline and a summary at 22:00 if tasks are still open.")
        if not data.get("verified"):
            return (f"{C_YELLOW}[◐] Waiting for confirmation of {data['email']}.{C_RESET} "
                    f"Enter the code from the email: {C_CYAN}config email verify <code>{C_RESET}")
        digest = data.get("digest_time") or "off"
        return (f"{C_GREEN}[●] Email reminders go to {data['email']}{C_RESET} "
                f"{C_GRAY}(deadlines: {LEAD_MINUTES} min before · end-of-day summary: {digest}). "
                f"'config email off' stops them and deletes the address.{C_RESET}")

    sub = subargs[0].lower()
    if sub in ("off", "stop", "delete", "remove", "unsubscribe"):
        _, err = await _rpc("pytodo_email_remove", {"p_code": code})
        if err:
            return _server_error(err)
        return f"{C_GRAY}[○] Email reminders stopped and your address was deleted from the server.{C_RESET}"
    if sub == "verify":
        digits = subargs[1].strip() if len(subargs) > 1 else ""
        if not re.fullmatch(r"\d{6}", digits):
            return f"{C_RED}Error: Enter the 6-digit code from the email, e.g. config email verify 123456{C_RESET}"
        data, err = await _rpc("pytodo_email_verify", {"p_code": code, "p_digits": digits})
        if err:
            return _server_error(err)
        if data is True:
            return f"{C_GREEN}[✔] Email confirmed. Reminders are on.{C_RESET}"
        return f"{C_RED}That code didn't match (or it expired). Check the email, or send a new one with 'config email <address>'.{C_RESET}"
    if sub == "digest":
        val = subargs[1].strip().lower() if len(subargs) > 1 else ""
        if val not in ("off", "none") and not _HHMM.match(val):
            return f"{C_RED}Error: Use a time like 21:30, or 'off': config email digest 21:30{C_RESET}"
        _, err = await _rpc("pytodo_email_set_digest", {"p_code": code, "p_time": None if val in ("off", "none") else val})
        if err:
            return _server_error(err)
        return f"{C_GREEN}[✔] End-of-day summary: {'off' if val in ('off', 'none') else val}.{C_RESET}"

    address = subargs[0].strip()
    if len(address) > 254 or not _EMAIL.match(address):
        return f"{C_RED}Error: '{address}' doesn't look like an email address.{C_RESET}"
    tz_name, offset = _time_zone()
    _, err = await _rpc("pytodo_email_subscribe", {"p_code": code, "p_email": address, "p_tz": tz_name, "p_utc_offset_min": offset})
    if err:
        return _server_error(err)
    return (f"{C_GREEN}[✔] Check your inbox:{C_RESET} we're sending a 6-digit code to {address}.\n"
            f"Confirm with {C_CYAN}config email verify <code>{C_RESET} within 30 minutes. "
            f"{C_GRAY}Nothing is sent until you confirm.{C_RESET}")
