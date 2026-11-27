"""Saved data: tasks, pairing code, deletion log, undo record, history, streak, daily log,
routines, and the midnight rollover (streak, mercy tokens, notices for the new day)."""

import json
import uuid
from datetime import datetime, timedelta

from . import runtime
from .ansi import C_B_GREEN, C_B_RED, C_CYAN, C_GRAY, C_RESET, C_YELLOW
from .clock import get_local_date_str, get_local_now


STORAGE_KEY = "py_pwa_todos"


PAIRING_STORAGE_KEY = "py_todo_pairing_code"


HISTORY_STORAGE_KEY = "py_todo_history"


STREAK_STORAGE_KEY = "py_todo_streak"


RETENTION_STORAGE_KEY = "py_todo_retention_days"


THEME_STORAGE_KEY = "py_todo_theme"


TOMBSTONES_STORAGE_KEY = "py_todo_tombstones"


# Ivy Lee cap on open tasks per day ('config max.tasks'): a number, or "off".
MAX_TASKS_STORAGE_KEY = "py_todo_max_tasks"


# Daily habits recreated after the midnight wipe ('routine').
ROUTINES_STORAGE_KEY = "py_todo_routines"


# One summary per finished day (done, given up, estimates, focus time) for 'stats' / 'retro'.
DAILY_LOG_STORAGE_KEY = "py_todo_daily_log"


# Default ambient sound for focus sessions ('config focus.noise'), web app only.
FOCUS_NOISE_STORAGE_KEY = "py_todo_focus_noise"


DEFAULT_MAX_TASKS = 6
MAX_TOKENS = 2            # mercy tokens you can hold at once
TOKEN_EVERY_DAYS = 7      # one token per 7 days in a row at 100%
MERCY_DEADLINE_HOUR = 12  # a broken streak can be rescued until 12:00 the next day
DAILY_LOG_KEEP_DAYS = 120


def _load_json(key: str, kind: type):
    """Reads a JSON value of the given type (dict or list) from storage, or an empty one."""
    try:
        raw = runtime.window.localStorage.getItem(key)
        data = json.loads(raw) if raw else None
        if isinstance(data, kind):
            return data
    except Exception:
        pass
    return kind()


def _save_json(key: str, value, what: str):
    try:
        runtime.window.localStorage.setItem(key, json.dumps(value))
    except Exception as err:
        _report_storage_error(what, err)


# 3. Storage Utilities & Ephemeral Midnight Rollover
def get_pairing_code():
    try:
        val = runtime.window.localStorage.getItem(PAIRING_STORAGE_KEY)
        return str(val).strip() if val else None
    except Exception:
        return None


def set_pairing_code(code: str):
    try:
        if code:
            runtime.window.localStorage.setItem(PAIRING_STORAGE_KEY, str(code).strip())
        else:
            runtime.window.localStorage.removeItem(PAIRING_STORAGE_KEY)
    except Exception as err:
        _report_storage_error("pairing code", err)


def normalize_and_migrate_todos(todos):
    """
    Guarantees that every task has:
    1. A persistent backend uuid for Supabase synchronization.
    2. A clean, human-friendly sequential display ID ('1', '2', '3'...).
    3. Dot-notation subtask IDs ('1.1', '1.2'...).
    Automatically migrates legacy hex UUIDs from previous versions.
    """
    if not isinstance(todos, list):
        return []
    changed = False
    used_ids = set()
    next_id = 1

    todos = [t for t in todos if isinstance(t, dict)]
    for t in todos:
        if not t.get("uuid"):
            t["uuid"] = str(t.get("id") or uuid.uuid4())
            changed = True

        cur_id = str(t.get("id", "")).strip()
        if not cur_id.isdigit() or int(cur_id) <= 0 or cur_id in used_ids:
            while str(next_id) in used_ids:
                next_id += 1
            t["id"] = str(next_id)
            used_ids.add(t["id"])
            next_id += 1
            changed = True
        else:
            used_ids.add(cur_id)
            if int(cur_id) >= next_id:
                next_id = int(cur_id) + 1

        parent_id = t["id"]
        subtasks = t.get("subtasks", [])
        if isinstance(subtasks, list):
            valid_subs = [s for s in subtasks if isinstance(s, dict)]
            if len(valid_subs) != len(subtasks):
                t["subtasks"] = valid_subs
                subtasks = valid_subs
                changed = True
            for idx, s in enumerate(subtasks):
                cur_sub_id = str(s.get("id", "")).strip()
                if not cur_sub_id or not cur_sub_id.startswith(f"{parent_id}."):
                    s["id"] = f"{parent_id}.{idx + 1}"
                    changed = True
                if not s.get("uuid"):
                    s["uuid"] = str(uuid.uuid4())
                    changed = True

    if changed:
        try:
            runtime.window.localStorage.setItem(STORAGE_KEY, json.dumps(todos))
        except Exception:
            pass
    return todos


def get_local_todos():
    try:
        raw = runtime.window.localStorage.getItem(STORAGE_KEY)
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, list):
            return normalize_and_migrate_todos(data)
        return []
    except Exception:
        return []


# Storage write failures (e.g. browser storage full, disk not writable) are
# collected here and reported after the command instead of being hidden.
_STORAGE_ERRORS = []


def _report_storage_error(what: str, err: Exception):
    msg = f"could not save {what}: {err}"
    if msg not in _STORAGE_ERRORS:
        _STORAGE_ERRORS.append(msg)


def save_local_todos(todos):
    try:
        runtime.window.localStorage.setItem(STORAGE_KEY, json.dumps(todos))
    except Exception as err:
        _report_storage_error("tasks", err)


def get_tombstones() -> list:
    try:
        raw = runtime.window.localStorage.getItem(TOMBSTONES_STORAGE_KEY)
        if not raw:
            return []
        data = json.loads(raw)
        if isinstance(data, list):
            return [str(x) for x in data]
        return []
    except Exception:
        return []


def save_tombstones(tombstones: list):
    try:
        # Keep unique, bounded to last 500 records
        cleaned = list(dict.fromkeys(str(x) for x in tombstones))[-500:]
        runtime.window.localStorage.setItem(TOMBSTONES_STORAGE_KEY, json.dumps(cleaned))
    except Exception as err:
        _report_storage_error("deletion log", err)


def add_tombstone(task_uuid: str):
    if not task_uuid:
        return
    current = get_tombstones()
    if task_uuid not in current:
        current.append(str(task_uuid))
        save_tombstones(current)


# Single-level undo for 'rm': the last removed task or subtask is kept here.
UNDO_STORAGE_KEY = "py_todo_undo"


UNDO_HINT = f"\n{C_GRAY}Type 'undo' to restore it.{C_RESET}"


def get_undo_record():
    try:
        raw = runtime.window.localStorage.getItem(UNDO_STORAGE_KEY)
        data = json.loads(raw) if raw else None
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def save_undo_record(record: dict):
    try:
        runtime.window.localStorage.setItem(UNDO_STORAGE_KEY, json.dumps(record))
    except Exception as err:
        _report_storage_error("undo record", err)


def clear_undo_record():
    try:
        runtime.window.localStorage.removeItem(UNDO_STORAGE_KEY)
    except Exception:
        pass


def open_ids_hint(todos, subtasks: bool = False) -> str:
    """Short hint listing the IDs the user can use instead of the one not found."""
    if subtasks:
        ids = [s["id"] for t in todos for s in t.get("subtasks", []) if not s.get("done")]
        label = "Open subtasks"
    else:
        ids = [t["id"] for t in todos if not t.get("done")]
        label = "Open tasks"
    if not ids:
        if not todos:
            return f"\n{C_GRAY}You have no tasks today. Add one with: add <title>{C_RESET}"
        return f"\n{C_GRAY}No open {'subtasks' if subtasks else 'tasks'} left. Type 'ls' to see everything.{C_RESET}"
    shown = ", ".join(str(i) for i in ids[:10]) + (", …" if len(ids) > 10 else "")
    return f"\n{C_GRAY}{label}: {shown}{C_RESET}"


def get_retention_days() -> int:
    """Returns configured retention days for overdue tasks (1 to 7, default 3)."""
    try:
        val = runtime.window.PyTodoBridge.getRetentionDays()
        d = int(val)
        if 1 <= d <= 7:
            return d
    except Exception:
        pass
    try:
        val = runtime.window.localStorage.getItem(RETENTION_STORAGE_KEY)
        if val:
            d = int(val)
            if 1 <= d <= 7:
                return d
    except Exception:
        pass
    return 3


def set_retention_days(days: int) -> bool:
    """Sets retention days for overdue tasks (clamped to 1..7)."""
    days = max(1, min(7, int(days)))
    try:
        runtime.window.PyTodoBridge.setRetentionDays(days)
    except Exception:
        try:
            runtime.window.localStorage.setItem(RETENTION_STORAGE_KEY, str(days))
        except Exception:
            pass
    return True


def get_history_todos() -> dict:
    """Returns the overdue history dictionary: { 'YYYY-MM-DD': [task_dict, ...] }."""
    try:
        raw = runtime.window.localStorage.getItem(HISTORY_STORAGE_KEY)
        if raw:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_history_todos(history: dict):
    """Persists the overdue history dictionary."""
    try:
        runtime.window.localStorage.setItem(HISTORY_STORAGE_KEY, json.dumps(history))
    except Exception as err:
        _report_storage_error("history", err)


def get_streak_data() -> dict:
    """Returns discipline streak state dictionary.

    tokens        mercy tokens held (0..MAX_TOKENS)
    frozen_dates  days protected with 'freeze'
    last_reset    {"date", "streak_before", "rescued"} for the most recent reset ('mercy')
    """
    default_data = {
        "current_streak": 0,
        "highest_streak": 0,
        "last_evaluated_date": "",
        "history_log": {},
        "tokens": 0,
        "frozen_dates": [],
        "last_reset": None,
    }
    try:
        raw = runtime.window.localStorage.getItem(STREAK_STORAGE_KEY)
        if raw:
            data = json.loads(raw)
            if isinstance(data, dict):
                for k, v in default_data.items():
                    if k not in data:
                        data[k] = v
                return data
    except Exception:
        pass
    return default_data


def save_streak_data(data: dict):
    """Persists discipline streak state dictionary."""
    try:
        runtime.window.localStorage.setItem(STREAK_STORAGE_KEY, json.dumps(data))
    except Exception as err:
        _report_storage_error("streak", err)


def prune_history_retention(history: dict, retention_days: int, today_str: str):
    """Prunes history dates strictly older than (today - retention_days)."""
    try:
        today_dt = datetime.strptime(today_str, "%Y-%m-%d").date()
    except Exception:
        today_dt = get_local_now().date()
    cutoff_date = (today_dt - timedelta(days=retention_days)).strftime("%Y-%m-%d")
    pruned_count = 0
    cleaned = {}
    for d, tasks in history.items():
        if d >= cutoff_date:
            cleaned[d] = tasks
        else:
            pruned_count += len(tasks)
    return (cleaned, pruned_count)


def get_daily_log() -> dict:
    """Per-day summaries written at the rollover: { 'YYYY-MM-DD': {total, done, gave_up, ...} }."""
    return _load_json(DAILY_LOG_STORAGE_KEY, dict)


def save_daily_log(log: dict):
    keep = sorted(k for k in log if isinstance(k, str))[-DAILY_LOG_KEEP_DAYS:]
    _save_json(DAILY_LOG_STORAGE_KEY, {k: log[k] for k in keep}, "daily log")


def get_routines() -> list:
    return [r for r in _load_json(ROUTINES_STORAGE_KEY, list) if isinstance(r, dict)]


def save_routines(routines: list):
    _save_json(ROUTINES_STORAGE_KEY, routines, "routines")


def get_max_tasks():
    """Open-task cap per day ('config max.tasks'): an int, or None when switched off."""
    try:
        raw = runtime.window.localStorage.getItem(MAX_TASKS_STORAGE_KEY)
    except Exception:
        raw = None
    if not isinstance(raw, str) or not raw.strip():
        return DEFAULT_MAX_TASKS
    raw = raw.strip().lower()
    if raw in ("off", "none", "0"):
        return None
    try:
        n = int(raw)
    except ValueError:
        return DEFAULT_MAX_TASKS
    return n if 1 <= n <= 50 else DEFAULT_MAX_TASKS


def set_max_tasks(value):
    """Saves the cap: an int 1..50, or None / "off" to switch it off."""
    stored = "off" if value in (None, "off") else str(int(value))
    try:
        runtime.window.localStorage.setItem(MAX_TASKS_STORAGE_KEY, stored)
    except Exception as err:
        _report_storage_error("task limit", err)


# --- Things to tell the user after the rollover ("new day" summary, routines added) ---
# handle_command() shows them before the next command's output; the web client also
# prints them right after its background midnight check.
_NOTICES = []


def add_notice(text: str):
    if text and text not in _NOTICES:
        _NOTICES.append(text)


def pop_notices() -> list:
    out = list(_NOTICES)
    _NOTICES.clear()
    return out


def pop_notices_text() -> str:
    """The pending notices as one block of text ('' if none). Called by the web client."""
    return "\n".join(pop_notices())


# Functions run after every rollover check, e.g. creating today's routine tasks.
# Registered by the modules that own them, so storage.py doesn't import them.
_ROLLOVER_HOOKS = []


def register_rollover_hook(fn):
    if fn not in _ROLLOVER_HOOKS:
        _ROLLOVER_HOOKS.append(fn)


def _days_to_evaluate(last_eval, today_dt) -> list:
    """Finished days not yet scored for the streak, oldest first."""
    yesterday_dt = today_dt - timedelta(days=1)
    if not last_eval:
        return [yesterday_dt.strftime("%Y-%m-%d")]
    try:
        last_dt = datetime.strptime(str(last_eval), "%Y-%m-%d").date()
    except Exception:
        return [yesterday_dt.strftime("%Y-%m-%d")]
    gap = (yesterday_dt - last_dt).days
    if gap <= 0:
        return []  # clock moved back, or already scored
    gap = min(gap, 400)
    return [(yesterday_dt - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(gap - 1, -1, -1)]


def summarize_day(day_tasks: list, gave_up: list) -> dict:
    """Numbers for one day, used by the daily log and 'stats': done/total, give-ups,
    estimates vs. focus time on finished tasks, and top-3 (MIT) results."""
    done_tasks = [t for t in day_tasks if t.get("done")]
    planned = actual = est_tasks = 0
    for t in done_tasks:
        est = t.get("duration_minutes")
        spent = int(t.get("focus_sec") or 0)
        if isinstance(est, (int, float)) and est > 0 and spent > 0:
            planned += int(est)
            actual += spent
            est_tasks += 1
    mits = [t for t in day_tasks + gave_up if t.get("mit")]
    return {
        "total": len(day_tasks) + len(gave_up),
        "done": len(done_tasks),
        "gave_up": len(gave_up),
        "focus_min": round(sum(int(t.get("focus_sec") or 0) for t in day_tasks + gave_up) / 60),
        "planned_min": planned,
        "actual_min": round(actual / 60),
        "est_tasks": est_tasks,
        "mit_total": len(mits),
        "mit_done": sum(1 for t in mits if t.get("done")),
    }


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _new_day_notice(results: list, streak_data: dict, wiped_count: int, earned: int) -> str:
    """One short summary for the first command of a new day."""
    lines = []
    if wiped_count > 0:
        lines.append(f"{C_B_RED}[!] MIDNIGHT WIPED: {_plural(wiped_count, 'unfinished task')} moved to history "
                     f"('history' to see, 'revive' to bring back).{C_RESET}")
    if results:
        d, outcome, summary, before = results[-1]
        cur = streak_data.get("current_streak", 0)
        total, done, gave_up = summary["total"], summary["done"], summary["gave_up"]
        tally = f"{done}/{total} done" + (f", {gave_up} given up" if gave_up else "")
        away = len(results) - 1
        prefix = f"New day (you were away {_plural(away, 'day')})." if away > 0 else "New day."
        if outcome == "success":
            lines.append(f"{C_B_GREEN}{prefix} Yesterday: {tally} → streak {cur} 🔥{C_RESET}")
        elif outcome == "frozen":
            lines.append(f"{C_CYAN}{prefix} Yesterday was frozen ❄ ({tally if total else 'no tasks'}) → streak kept at {cur}.{C_RESET}")
        else:
            what = f"Yesterday: {tally}" if total else "No tasks were planned yesterday"
            if before > 0:
                tokens = int(streak_data.get("tokens") or 0)
                if tokens > 0 and len(results) == 1:
                    hint = f" Rescue it with 'mercy' before {MERCY_DEADLINE_HOUR}:00 ({_plural(tokens, 'token')} left)."
                else:
                    hint = ""
                lines.append(f"{C_YELLOW}{prefix} {what} → streak reset (was {before}).{hint}{C_RESET}")
            elif total:
                lines.append(f"{C_GRAY}{prefix} {what}.{C_RESET}")
    if earned:
        tokens = int(streak_data.get("tokens") or 0)
        lines.append(f"{C_B_GREEN}★ {TOKEN_EVERY_DAYS} days in a row at 100%: you earned a mercy token "
                     f"({tokens}/{MAX_TOKENS}). Spend it with 'freeze' or 'mercy'.{C_RESET}")
    if any(summary["total"] for _, _, summary, _ in results):
        lines.append(f"{C_GRAY}Start the day with 'plan' to pick your top 3.{C_RESET}")
    return "\n".join(lines)


def enforce_day_rollover() -> int:
    """
    Synchronous Day Transition & Rollover Engine:
    1. Extracts uncompleted tasks from past calendar days into History Graveyard.
    2. Scores every finished day not scored yet, oldest first:
       - every task done (given-up tasks count as not done) -> streak +1, and a mercy
         token every 7 days in a row (you hold at most 2);
       - a day protected with 'freeze' that wasn't finished -> streak kept as it is;
       - otherwise (unfinished tasks, or no tasks at all) -> streak resets to 0, and the
         reset is remembered so 'mercy' can undo it until noon.
    3. Writes a per-day summary to the daily log ('stats', 'retro').
    4. Prunes history older than retention_days (default 3, max 7).
    5. Keeps today's active tasks clean, then runs the rollover hooks (routines).
    """
    todos = get_local_todos()
    today = get_local_date_str()
    history = get_history_todos()
    streak_data = get_streak_data()
    retention_days = get_retention_days()

    past_tasks = []
    active_todos = []
    for t in todos:
        t_date = t.get("task_date") or t.get("date") or today
        if t_date < today:
            past_tasks.append(t)
        else:
            active_todos.append(t)

    wiped_count = 0
    past_by_date = {}
    for t in past_tasks:
        t_date = t.get("task_date") or t.get("date")
        if not t_date:
            continue
        if t_date not in past_by_date:
            past_by_date[t_date] = []
        past_by_date[t_date].append(t)

    for d, d_tasks in past_by_date.items():
        if d not in history:
            history[d] = []
        existing_ids = {t["id"] for t in history[d] if isinstance(t, dict)}
        for p in d_tasks:
            if not p.get("done", False):
                if p["id"] not in existing_ids:
                    history[d].append(p)
                    wiped_count += 1

    # Streak state machine
    last_eval = streak_data.get("last_evaluated_date")
    try:
        today_dt = datetime.strptime(today, "%Y-%m-%d").date()
    except Exception:
        today_dt = get_local_now().date()

    yesterday_dt = today_dt - timedelta(days=1)
    yesterday_str = yesterday_dt.strftime("%Y-%m-%d")

    results = []
    earned = 0
    if last_eval != yesterday_str and last_eval != today:
        if not isinstance(streak_data.get("history_log"), dict):
            streak_data["history_log"] = {}
        frozen = set(str(x) for x in (streak_data.get("frozen_dates") or []))
        daily_log = get_daily_log()
        played_streak = False
        for d in _days_to_evaluate(last_eval, today_dt):
            day_tasks = past_by_date.get(d, [])
            gave_up = [h for h in history.get(d, []) if isinstance(h, dict) and h.get("gave_up")]
            summary = summarize_day(day_tasks, gave_up)
            total, done = summary["total"], summary["done"]
            before = int(streak_data.get("current_streak") or 0)
            if total > 0 and done == total:
                outcome = "success"
                streak_data["current_streak"] = before + 1
                streak_data["highest_streak"] = max(int(streak_data.get("highest_streak") or 0), before + 1)
                if (before + 1) % TOKEN_EVERY_DAYS == 0 and int(streak_data.get("tokens") or 0) < MAX_TOKENS:
                    streak_data["tokens"] = int(streak_data.get("tokens") or 0) + 1
                    earned += 1
                if not played_streak:
                    played_streak = True
                    try:
                        runtime.window.PyTodoBridge.playSound("streak")
                    except Exception:
                        pass
            elif d in frozen:
                outcome = "frozen"
            else:
                outcome = "fail" if total > 0 else "empty"
                if before > 0:
                    streak_data["last_reset"] = {"date": d, "streak_before": before, "rescued": False}
                streak_data["current_streak"] = 0
            if total > 0 or d in frozen:
                entry = {"total": total, "done": done, "success": outcome == "success"}
                if summary["gave_up"]:
                    entry["gave_up"] = summary["gave_up"]
                if d in frozen:
                    entry["frozen"] = True
                streak_data["history_log"][d] = entry
                daily_log[d] = dict(summary, frozen=d in frozen)
            results.append((d, outcome, summary, before))

        streak_data["last_evaluated_date"] = yesterday_str
        cutoff = (today_dt - timedelta(days=30)).strftime("%Y-%m-%d")
        streak_data["frozen_dates"] = sorted(x for x in frozen if x >= cutoff)
        save_daily_log(daily_log)

    history, _ = prune_history_retention(history, retention_days, today)

    if wiped_count > 0 or len(active_todos) != len(todos):
        save_local_todos(active_todos)
        save_history_todos(history)
        save_streak_data(streak_data)
        if wiped_count > 0:
            try:
                runtime.window.PyTodoBridge.playSound("wipe")
            except Exception:
                pass
    else:
        save_history_todos(history)
        save_streak_data(streak_data)

    if results or wiped_count:
        add_notice(_new_day_notice(results, streak_data, wiped_count, earned))

    for hook in list(_ROLLOVER_HOOKS):
        try:
            hook(today)
        except Exception as err:
            _report_storage_error("today's routines", err)

    return wiped_count


def purge_expired_tasks():
    return enforce_day_rollover()
