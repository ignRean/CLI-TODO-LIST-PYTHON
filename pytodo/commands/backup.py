"""Backup commands: export and import."""

import json
import uuid
from datetime import datetime, timezone

from .. import runtime
from ..ansi import C_CYAN, C_GRAY, C_GREEN, C_RED, C_RESET
from ..text import sanitize_text
from ..clock import get_local_date_str
from ..storage import (
    get_daily_log,
    get_history_todos,
    get_local_todos,
    get_max_tasks,
    get_pairing_code,
    get_retention_days,
    get_routines,
    get_streak_data,
    normalize_and_migrate_todos,
    save_daily_log,
    save_history_todos,
    save_local_todos,
    save_routines,
    save_streak_data,
)
from ..timeparse import parse_due_time, parse_duration

APP_VERSION = "2.8.0"


def clean_task_extras(t: dict) -> dict:
    """The optional task fields added in v2.8 (notes, top-3 rank, focus time, routine),
    checked and trimmed. Used for backups and for tasks arriving from the cloud."""
    out = {}
    notes = t.get("notes")
    if isinstance(notes, list):
        clean = [sanitize_text(n)[:500] for n in notes if isinstance(n, str) and sanitize_text(n)]
        if clean:
            out["notes"] = clean[:20]
    if t.get("mit") in (1, 2, 3):
        out["mit"] = t["mit"]
    try:
        focus = int(t.get("focus_sec") or 0)
        if 0 < focus <= 7 * 86400:
            out["focus_sec"] = focus
    except (TypeError, ValueError):
        pass
    rid = t.get("routine_id")
    if isinstance(rid, str) and len(rid) <= 10:
        out["routine_id"] = sanitize_text(rid)
    return out


def cli_export(args):
    """
    Syntax: export [pretty]   (or: export ics, for a calendar file)
    Exports all tasks, subtasks, overdue history, streak records, routines and settings to JSON.
    Triggers browser file download or returns JSON.
    """
    if args and args[0].lower() in ("ics", "calendar", "cal", "ical"):
        from .reminders import cli_calendar
        return cli_calendar(args[1:])

    todos = get_local_todos()
    history = get_history_todos()
    streak = get_streak_data()
    retention = get_retention_days()
    theme = "classic"
    try:
        theme = str(runtime.window.PyTodoBridge.getTheme()).lower()
    except Exception:
        pass

    payload = {
        "version": APP_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "pairing_code": get_pairing_code() or "",
        "todos": todos,
        "history": history,
        "streak": streak,
        "routines": get_routines(),
        "daily_log": get_daily_log(),
        "config": {
            "retention_days": retention,
            "theme": theme,
            "max_tasks": get_max_tasks()
        }
    }
    dumped = json.dumps(payload, indent=2)
    filename = f"pytodo_backup_{get_local_date_str()}.json"
    downloaded = False
    is_raw = any(a.lower() in ("json", "--raw", "--json", "-j") for a in (args or []))
    if not is_raw:
        try:
            if hasattr(runtime.window, "PyTodoBridge") and hasattr(runtime.window.PyTodoBridge, "downloadJSON"):
                runtime.window.PyTodoBridge.downloadJSON(filename, dumped)
                downloaded = True
        except Exception:
            pass

    if downloaded:
        total_hist = sum(len(v) for v in history.values()) if isinstance(history, dict) else 0
        return (
            f"{C_GREEN}[✔] Backup exported successfully:{C_RESET} {C_CYAN}{filename}{C_RESET}\n"
            f"{C_GRAY}Contains {len(todos)} active tasks and {total_hist} history tasks.{C_RESET}"
        )
    return dumped


def cli_import(args):
    """
    Syntax: import <json_string> (or import merge <json_string> / import replace <json_string>)
    Restores tasks, history, and streak from JSON backup.
    """
    if not args:
        return f"{C_RED}Error: JSON backup data required. Usage: import <json_string> or import merge/replace <json_string>{C_RESET}"

    mode = "merge"
    raw_str = " ".join(args)
    if args[0].lower() in ("merge", "--merge"):
        mode = "merge"
        raw_str = " ".join(args[1:])
    elif args[0].lower() in ("replace", "--replace", "overwrite"):
        mode = "replace"
        raw_str = " ".join(args[1:])

    try:
        data = json.loads(raw_str)
    except Exception as e:
        return f"{C_RED}Error: Malformed JSON: {e}{C_RESET}"

    if not isinstance(data, dict):
        return f"{C_RED}Error: Invalid backup format. Root must be a JSON object.{C_RESET}"

    new_todos = data.get("todos", [])
    if not isinstance(new_todos, list):
        return f"{C_RED}Error: Backup 'todos' field must be an array.{C_RESET}"

    # Clean and sanitize incoming tasks
    cleaned_todos = []
    now_iso = datetime.now(timezone.utc).isoformat()
    today_str = get_local_date_str()
    for t in new_todos:
        if not isinstance(t, dict):
            continue
        title = sanitize_text(t.get("title", ""))
        if not title:
            continue
        c_subs = []
        for s in t.get("subtasks", []):
            if isinstance(s, dict):
                stitle = sanitize_text(s.get("title", ""))
                if stitle:
                    sub = {
                        "id": str(s.get("id", "")),
                        "title": stitle,
                        "done": bool(s.get("done", False)),
                        "updated_at": str(s.get("updated_at") or now_iso)
                    }
                    if s.get("due_time"):
                        sub["due_time"] = parse_due_time(str(s["due_time"]))
                    if s.get("duration_minutes"):
                        sub["duration_minutes"] = parse_duration(str(s["duration_minutes"]))
                    c_subs.append(sub)
        cleaned_todos.append(dict({
            "id": str(t.get("id", "")),
            "uuid": str(t.get("uuid") or uuid.uuid4()),
            "pairing_code": get_pairing_code() or "",
            "task_date": str(t.get("task_date") or today_str),
            "title": title,
            "due_time": parse_due_time(str(t.get("due_time", ""))) if t.get("due_time") else None,
            "duration_minutes": parse_duration(str(t.get("duration_minutes", ""))) if t.get("duration_minutes") else None,
            "done": bool(t.get("done", False)),
            "subtasks": c_subs,
            "created_at": str(t.get("created_at") or now_iso),
            "updated_at": str(t.get("updated_at") or now_iso),
            "synced": False
        }, **clean_task_extras(t)))

    if mode == "replace":
        todos = normalize_and_migrate_todos(cleaned_todos)
    else:
        existing = get_local_todos()
        todos = normalize_and_migrate_todos(existing + cleaned_todos)

    save_local_todos(todos)

    # Optionally restore history / streak if present
    if "history" in data and isinstance(data["history"], dict):
        if mode == "replace":
            save_history_todos(data["history"])
        else:
            curr_h = get_history_todos()
            for dk, dlist in data["history"].items():
                if isinstance(dlist, list):
                    curr_h.setdefault(dk, []).extend(dlist)
            save_history_todos(curr_h)

    if "streak" in data and isinstance(data["streak"], dict) and mode == "replace":
        save_streak_data(data["streak"])

    # Routines and the daily log (backups from v2.8 on)
    if isinstance(data.get("routines"), list):
        incoming = [r for r in data["routines"] if isinstance(r, dict) and sanitize_text(r.get("title", ""))]
        if mode == "replace":
            save_routines(incoming[:20])
        else:
            current = get_routines()
            known = {(r.get("title", "").strip().lower(), r.get("due_time")) for r in current}
            nums = [int(str(r.get("id", "R0"))[1:]) for r in current if str(r.get("id", "")).startswith("R") and str(r.get("id", ""))[1:].isdigit()]
            for r in incoming:
                key = (sanitize_text(r.get("title", "")).lower(), r.get("due_time"))
                if key in known or len(current) >= 20:
                    continue
                nums.append(max(nums, default=0) + 1)
                current.append({
                    "id": f"R{nums[-1]}",
                    "title": sanitize_text(r.get("title", ""))[:200],
                    "due_time": parse_due_time(str(r["due_time"])) if r.get("due_time") else None,
                    "duration_minutes": parse_duration(str(r["duration_minutes"])) if r.get("duration_minutes") else None,
                    "days": r.get("days") if isinstance(r.get("days"), list) else list(range(7)),
                    "created_at": str(r.get("created_at") or now_iso),
                    "last_spawned": None,
                })
                known.add(key)
            save_routines(current)
    if isinstance(data.get("daily_log"), dict):
        log = {} if mode == "replace" else get_daily_log()
        for d, rec in data["daily_log"].items():
            if isinstance(d, str) and isinstance(rec, dict) and (mode == "replace" or d not in log):
                log[d] = rec
        save_daily_log(log)

    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass

    return f"{C_GREEN}[✔] Backup successfully imported ({mode} mode):{C_RESET} {len(todos)} active tasks loaded."
