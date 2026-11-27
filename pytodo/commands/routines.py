"""Routines: daily habits that are put back on your list after every midnight wipe."""

import re
import uuid
from datetime import datetime, timezone

from .. import runtime
from ..ansi import C_BOLD, C_B_GREEN, C_CYAN, C_DIM, C_GRAY, C_RED, C_RESET, C_YELLOW
from ..text import sanitize_text
from ..clock import get_local_date_str, get_local_now
from ..storage import (
    add_notice,
    get_local_todos,
    get_pairing_code,
    get_routines,
    register_rollover_hook,
    save_local_todos,
    save_routines,
)
from ..timeparse import parse_due_input, parse_duration, parse_natural_task

DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_SETS = {
    "daily": list(range(7)), "everyday": list(range(7)), "every": list(range(7)), "all": list(range(7)),
    "weekdays": [0, 1, 2, 3, 4], "workdays": [0, 1, 2, 3, 4],
    "weekends": [5, 6], "weekend": [5, 6],
}
MAX_ROUTINES = 20


def parse_days(spec: str):
    """'weekdays', 'weekends', 'daily' or a list like 'mon,wed,fri' -> sorted weekday numbers (Mon=0)."""
    spec = str(spec or "").strip().lower()
    if spec in DAY_SETS:
        return list(DAY_SETS[spec])
    days = set()
    for part in re.split(r"[,\s/]+", spec):
        if not part:
            continue
        key = part[:3]
        if key not in DAY_NAMES:
            return None
        days.add(DAY_NAMES.index(key))
    return sorted(days) or None


def clean_days(days) -> list:
    """Weekday numbers 0-6 from stored data (anything else means every day)."""
    if isinstance(days, list):
        good = sorted({d for d in days if isinstance(d, int) and 0 <= d <= 6})
        if good:
            return good
    return list(range(7))


def describe_days(days) -> str:
    days = clean_days(days)
    if days == list(range(7)):
        return "every day"
    if days == [0, 1, 2, 3, 4]:
        return "weekdays"
    if days == [5, 6]:
        return "weekends"
    return ", ".join(DAY_NAMES[d].capitalize() for d in days)


def instance_uuid(routine: dict, date_str: str) -> str:
    """The same routine on the same day gets the same task uuid on every device, so two
    linked devices that both have the routine don't end up with two copies after syncing."""
    key = f"pytodo-routine:{routine.get('title', '').strip().lower()}:{routine.get('due_time') or ''}:{date_str}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


def _make_task(routine: dict, today: str, todos: list):
    inst = instance_uuid(routine, today)
    if any(t.get("uuid") == inst for t in todos):
        return None
    now_iso = datetime.now(timezone.utc).isoformat()
    nums = [int(t["id"]) for t in todos if str(t.get("id", "")).isdigit()]
    task = {
        "id": str(max(nums, default=0) + 1),
        "uuid": inst,
        "pairing_code": get_pairing_code() or "",
        "task_date": today,
        "title": routine.get("title", ""),
        "due_time": routine.get("due_time"),
        "duration_minutes": routine.get("duration_minutes"),
        "done": False,
        "subtasks": [],
        "created_at": now_iso,
        "updated_at": now_iso,
        "synced": False,
        "routine_id": routine.get("id"),
    }
    todos.append(task)
    return task


def _sync():
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass


def spawn_due_routines(today=None) -> list:
    """Adds today's routine tasks (once per routine per day). Runs after every rollover check."""
    routines = get_routines()
    if not routines:
        return []
    today = today or get_local_date_str()
    try:
        weekday = datetime.strptime(today, "%Y-%m-%d").weekday()
    except ValueError:
        return []
    todos = None
    created = []
    changed = False
    for r in routines:
        if r.get("last_spawned") == today or weekday not in clean_days(r.get("days")) or not r.get("title"):
            continue
        if todos is None:
            todos = get_local_todos()
        task = _make_task(r, today, todos)
        r["last_spawned"] = today
        changed = True
        if task:
            created.append(task)
    if changed:
        save_routines(routines)
    if created:
        save_local_todos(todos)
        _sync()
        listed = ", ".join(f"[{t['id']}] {t['title']}" for t in created)
        add_notice(f"{C_CYAN}↻ Today's routines are on your list: {listed}{C_RESET}")
    return created


register_rollover_hook(spawn_due_routines)


def _routine_desc(r: dict) -> str:
    meta = []
    if r.get("due_time"):
        meta.append(f"at {r['due_time']}")
    if r.get("duration_minutes"):
        meta.append(f"{r['duration_minutes']}m")
    meta.append(describe_days(r.get("days")))
    return f"{r.get('title', '')} {C_DIM}({', '.join(meta)}){C_RESET}"


def _routine_line(r: dict) -> str:
    return f"  {C_CYAN}{r.get('id', '?'):<4}{C_RESET} {_routine_desc(r)}"


def _list() -> str:
    routines = get_routines()
    if not routines:
        return (
            f"{C_GRAY}No routines yet. Routines are tasks that come back every day after midnight.{C_RESET}\n"
            f"  e.g. {C_CYAN}routine add Gym at 6pm for 45m{C_RESET}   or   "
            f"{C_CYAN}routine add Standup at 9:30am --days weekdays{C_RESET}"
        )
    lines = [f"{C_BOLD}Routines (added to your list each day):{C_RESET}"]
    lines.extend(_routine_line(r) for r in routines)
    lines.append(f"{C_DIM}Remove one with 'routine rm <id>' (today's task stays). Routines are saved on this device.{C_RESET}")
    return "\n".join(lines)


def _add(args) -> str:
    days = list(range(7))
    explicit_due = None
    explicit_dur = None
    words = []
    i = 0
    while i < len(args):
        a = args[i]
        low = a.lower()
        if low in ("--days", "-days", "--on") and i + 1 < len(args):
            parsed = parse_days(args[i + 1])
            if parsed is None:
                return f"{C_RED}Error: Unknown days '{args[i + 1]}'. Use daily, weekdays, weekends or e.g. mon,wed,fri.{C_RESET}"
            days = parsed
            i += 2
        elif low in ("--due", "--at") and i + 1 < len(args):
            _, explicit_due = parse_due_input(args[i + 1])
            if not explicit_due:
                return f"{C_RED}Error: Invalid time '{args[i + 1]}'. Use 7am, 18:30 or 6:15pm.{C_RESET}"
            i += 2
        elif low == "--duration" and i + 1 < len(args):
            explicit_dur = parse_duration(args[i + 1])
            if not explicit_dur:
                return f"{C_RED}Error: Invalid duration '{args[i + 1]}'. Use 30m, 1h or 1h30m.{C_RESET}"
            i += 2
        elif low in ("weekdays", "weekends", "daily") and i == len(args) - 1 and words:
            days = DAY_SETS[low]
            i += 1
        else:
            words.append(a)
            i += 1

    raw = sanitize_text(" ".join(words))
    if not raw:
        return f"{C_RED}Error: Routine title required. Usage: routine add <title> [at 7am] [for 30m] [--days weekdays]{C_RESET}"
    parsed = parse_natural_task(raw, explicit_due="explicit" if explicit_due else None,
                                explicit_duration=explicit_dur, now=get_local_now())
    title = parsed["title"][:200]
    due_time = explicit_due or parsed["due_time"]
    duration = parsed["duration_minutes"]

    routines = get_routines()
    if len(routines) >= MAX_ROUTINES:
        return f"{C_RED}Error: You already have {MAX_ROUTINES} routines. Remove one first ('routine rm <id>').{C_RESET}"
    for r in routines:
        if r.get("title", "").strip().lower() == title.lower() and (r.get("due_time") or None) == (due_time or None):
            return f"{C_YELLOW}You already have this routine: {r.get('id')} {r.get('title')}.{C_RESET}"

    nums = [int(str(r.get("id", ""))[1:]) for r in routines if re.fullmatch(r"R\d+", str(r.get("id", "")))]
    routine = {
        "id": f"R{max(nums, default=0) + 1}",
        "title": title,
        "due_time": due_time,
        "duration_minutes": duration,
        "days": days,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "last_spawned": None,
    }

    today = get_local_date_str()
    note = ""
    try:
        runs_today = datetime.strptime(today, "%Y-%m-%d").weekday() in days
    except ValueError:
        runs_today = False
    if runs_today:
        routine["last_spawned"] = today
        now_hm = get_local_now().strftime("%H:%M")
        if due_time and due_time <= now_hm:
            note = f"\n{C_GRAY}Today's {due_time} has already passed, so it starts next time.{C_RESET}"
        else:
            todos = get_local_todos()
            task = _make_task(routine, today, todos)
            if task:
                save_local_todos(todos)
                _sync()
                note = f"\n{C_GRAY}Also added to today's list as [{task['id']}].{C_RESET}"
    routines.append(routine)
    save_routines(routines)
    return f"{C_B_GREEN}↻ Routine {routine['id']} added:{C_RESET} {_routine_desc(routine)}{note}"


def _remove(args) -> str:
    if not args:
        return f"{C_RED}Error: Routine ID required, e.g. routine rm R1 ('routine ls' lists them).{C_RESET}"
    want = args[0].strip().upper()
    if want.isdigit():
        want = f"R{want}"
    routines = get_routines()
    keep = [r for r in routines if str(r.get("id", "")).upper() != want]
    if len(keep) == len(routines):
        known = ", ".join(str(r.get("id")) for r in routines) or "none yet"
        return f"{C_RED}Error: Routine '{want}' not found. Your routines: {known}.{C_RESET}"
    removed = next(r for r in routines if str(r.get("id", "")).upper() == want)
    save_routines(keep)
    return (f"{C_YELLOW}[-] Routine {want} removed:{C_RESET} {removed.get('title', '')}\n"
            f"{C_GRAY}It won't be added again. Any task it already added today stays on your list.{C_RESET}")


def cli_routine(args):
    """
    Syntax: routine add <title> [at 7am] [for 30m] [--days weekdays|weekends|mon,wed,fri]
            routine ls                (or just 'routine')
            routine rm <id>           (e.g. routine rm R2)
    Daily habits that are added to your list again every day after the midnight wipe.
    Routines are saved on this device; the tasks they add sync like any other task.
    """
    sub = args[0].lower() if args else "ls"
    if sub in ("ls", "list", "show"):
        return _list()
    if sub in ("add", "new", "a"):
        return _add(args[1:])
    if sub in ("rm", "del", "delete", "remove"):
        return _remove(args[1:])
    return (f"{C_RED}Error: Unknown routine command '{args[0]}'.{C_RESET} "
            f"{C_GRAY}Use 'routine add <title>', 'routine ls' or 'routine rm <id>'.{C_RESET}")
