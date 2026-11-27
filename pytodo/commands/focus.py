"""The focus timer command, its +/- step and background-sound settings, and focus-time tracking."""

import json
from datetime import datetime, timezone

from .. import runtime
from ..ansi import C_CYAN, C_GRAY, C_GREEN, C_RED, C_RESET
from ..storage import FOCUS_NOISE_STORAGE_KEY, get_local_todos, open_ids_hint, save_local_todos
from ..timeparse import parse_duration_seconds

# Background sounds the web app can play during a focus session (synthesised, no files).
NOISE_TYPES = ("brown", "pink", "white", "tick")


def get_focus_noise() -> str:
    """The default focus sound ('config focus.noise'), or 'off'."""
    try:
        val = runtime.window.localStorage.getItem(FOCUS_NOISE_STORAGE_KEY)
    except Exception:
        val = None
    return val if isinstance(val, str) and val in NOISE_TYPES else "off"


def handle_focus_noise_command(subargs):
    """config focus.noise [brown|pink|white|tick|off]"""
    if not subargs:
        return (f"{C_CYAN}[i] Focus sound:{C_RESET} {get_focus_noise()} "
                f"{C_GRAY}(config focus.noise {'|'.join(NOISE_TYPES)}|off; web app only){C_RESET}")
    choice = subargs[0].lower().strip()
    if choice in ("none", "no", "0", "false"):
        choice = "off"
    if choice != "off" and choice not in NOISE_TYPES:
        return f"{C_RED}Error: Focus sound must be one of: {', '.join(NOISE_TYPES)}, off.{C_RESET}"
    try:
        if choice == "off":
            runtime.window.localStorage.removeItem(FOCUS_NOISE_STORAGE_KEY)
        else:
            runtime.window.localStorage.setItem(FOCUS_NOISE_STORAGE_KEY, choice)
    except Exception as e:
        return f"{C_RED}Error saving focus sound: {e}{C_RESET}"
    if choice == "off":
        return f"{C_GREEN}[✓] Focus sessions are silent by default.{C_RESET}"
    return f"{C_GREEN}[✓] Focus sessions play {choice} {'noise' if choice != 'tick' else 'clock ticks'} by default.{C_RESET} {C_GRAY}(press n during focus to toggle){C_RESET}"


def record_focus_time(task_id, seconds) -> str:
    """Adds focused seconds to a task (and to the subtask, if a subtask was focused).
    Called by the web client and the terminal runner when a focus session ends; 'stats'
    compares it with the task's estimate."""
    try:
        seconds = int(float(seconds))
    except (TypeError, ValueError):
        return ""
    if seconds < 15:
        return ""
    seconds = min(seconds, 86400)
    task_id = str(task_id).strip()
    todos = get_local_todos()
    parent_id = task_id.split(".", 1)[0]
    t = next((x for x in todos if x["id"] == parent_id or x.get("uuid") == parent_id), None)
    if t is None:
        return ""
    t["focus_sec"] = int(t.get("focus_sec") or 0) + seconds
    if "." in task_id:
        s = next((x for x in t.get("subtasks", []) if x.get("id") == task_id), None)
        if s is not None:
            s["focus_sec"] = int(s.get("focus_sec") or 0) + seconds
    t["updated_at"] = datetime.now(timezone.utc).isoformat()
    t["synced"] = False
    save_local_todos(todos)
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass
    return f"{max(1, round(seconds / 60))}m"


def handle_focus_step_command(subargs):
    """Handles configuring or viewing focus mode timer adjustment step."""
    if not subargs:
        try:
            curr_sec = int(runtime.window.PyTodoBridge.getFocusStep())
        except Exception:
            curr_sec = 300
        mins = curr_sec // 60
        secs = curr_sec % 60
        if secs:
            formatted = f"{mins}m {secs}s" if mins else f"{secs}s"
        else:
            formatted = f"{mins}m"
        return f"{C_CYAN}[i] Current focus timer step:{C_RESET} {formatted} ({curr_sec}s)"

    dur_str = subargs[0].strip()
    sec = parse_duration_seconds(dur_str)
    if not sec or sec <= 0:
        return f"{C_RED}Error: Invalid duration '{dur_str}'. Use format like 5m, 10m, 30s, 1m30s.{C_RESET}"
    if sec < 10:
        return f"{C_RED}Error: Minimum focus step is 10s.{C_RESET}"
    if sec > 7200:
        return f"{C_RED}Error: Maximum focus step is 120m (2h).{C_RESET}"

    try:
        runtime.window.PyTodoBridge.setFocusStep(sec)
        mins = sec // 60
        secs = sec % 60
        if secs:
            formatted = f"{mins}m {secs}s" if mins else f"{secs}s"
        else:
            formatted = f"{mins}m"
        return f"{C_GREEN}[✓] Focus timer adjustment step set to:{C_RESET} {formatted} ({sec}s)"
    except Exception as e:
        return f"{C_RED}Error saving focus step: {e}{C_RESET}"


def cli_focus(args):
    """
    Syntax: focus <id> [-time <dur>] [duration] [-full] [--noise brown|pink|white|tick|off]
            focus step [duration]
    Launches an interactive Pomodoro focus session with visual percentage bar.
    --noise plays background sound in the web app (n toggles it; default: config focus.noise).
    Time spent is saved on the task, and 'stats' compares it with your estimate.
    Examples:
      focus 1 -time 42m
      focus 1 25m
      focus 1.1 15m -full
      focus 1 --noise brown
      focus 1 1 -time 42m
      focus step 10m
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Usage: focus <id> [-time <dur>] [duration] [-full]{C_RESET}"

    # Check for subcommand: focus step [dur] or focus config [dur]
    if args[0].lower() in ("step", "config"):
        return handle_focus_step_command(args[1:])
    if args[0].lower() in ("noise", "sound"):
        return handle_focus_noise_command(args[1:])

    is_fullscreen = False
    dur_flag_val = None
    noise = get_focus_noise()
    positional = []

    idx = 0
    while idx < len(args):
        a = args[idx]
        a_lower = a.lower()
        if a_lower in ("-full", "--full", "-f"):
            is_fullscreen = True
            idx += 1
        elif a_lower in ("--noise", "-noise", "-n", "--sound"):
            if idx + 1 >= len(args):
                return f"{C_RED}Error: '{a}' needs a sound: {', '.join(NOISE_TYPES)} or off.{C_RESET}"
            noise = args[idx + 1].lower()
            if noise in ("none", "no"):
                noise = "off"
            if noise != "off" and noise not in NOISE_TYPES:
                return f"{C_RED}Error: Unknown focus sound '{args[idx + 1]}'. Use {', '.join(NOISE_TYPES)} or off.{C_RESET}"
            idx += 2
        elif a_lower in ("-time", "--time", "-t"):
            if idx + 1 < len(args):
                dur_flag_val = args[idx + 1]
                idx += 2
            else:
                return f"{C_RED}Error: Flag '{a}' requires a duration value (e.g. -time 42m).{C_RESET}"
        elif a_lower.startswith("-time=") or a_lower.startswith("--time="):
            dur_flag_val = a.split("=", 1)[1]
            idx += 1
        elif a_lower.startswith("-t=") or a_lower.startswith("-t:"):
            dur_flag_val = a[3:]
            idx += 1
        else:
            positional.append(a)
            idx += 1

    if not positional:
        return f"{C_RED}Error: Task ID required. Usage: focus <id> [-time <dur>] [duration] [-full]{C_RESET}"

    # Handle space notation:
    # If first two positional tokens are digits and first is not dotted:
    # e.g., positional = ['1', '1'] or ['1', '1', '25m']
    dur_pos_val = None
    if len(positional) >= 2 and positional[0].isdigit() and positional[1].isdigit() and "." not in positional[0]:
        target_id = f"{positional[0]}.{positional[1]}"
        if len(positional) > 2:
            dur_pos_val = positional[2]
    else:
        target_id = positional[0].strip()
        if len(positional) > 1:
            dur_pos_val = positional[1]

    chosen_dur_str = dur_flag_val if dur_flag_val is not None else dur_pos_val

    todos = get_local_todos()
    target_task = None
    parent_title = ""
    target_title = ""
    sub_dur_min = None

    if "." in target_id:
        parent_id, _ = target_id.split(".", 1)
        for t in todos:
            if t["id"] == parent_id or t.get("uuid") == parent_id:
                for s in t.get("subtasks", []):
                    if s["id"] == target_id:
                        target_task = t
                        parent_title = t["title"]
                        target_title = s["title"]
                        sub_dur_min = s.get("duration_minutes")
                        break
    else:
        for t in todos:
            if t["id"] == target_id or t.get("uuid") == target_id:
                target_task = t
                target_title = t["title"]
                break

    if not target_task:
        return f"{C_RED}Error: Task or subtask '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks='.' in target_id)}"

    if chosen_dur_str:
        sec = parse_duration_seconds(chosen_dur_str)
        if not sec or sec <= 0:
            return f"{C_RED}Error: Invalid duration format '{chosen_dur_str}'. Use 42m, 25m, 1h, 1h30m, 90s.{C_RESET}"
        if sec > 86400:
            return f"{C_RED}Error: Maximum focus session duration is 24h (1440m).{C_RESET}"
        duration_sec = sec
    elif sub_dur_min:
        duration_sec = sub_dur_min * 60
    elif target_task.get("duration_minutes"):
        duration_sec = target_task["duration_minutes"] * 60
    else:
        duration_sec = 25 * 60

    duration_min = max(1, round(duration_sec / 60))

    try:
        payload = json.dumps({
            "id": target_id,
            "title": target_title,
            "parent_title": parent_title,
            "duration_sec": duration_sec,
            "is_fullscreen": is_fullscreen,
            "noise": noise
        })
        runtime.window.PyTodoBridge.enterFocusMode(payload)
        return ""
    except Exception as e:
        return f"Focus session starting for [{target_id}] ({duration_min}m)..."
