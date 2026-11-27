"""Past days: overdue history, reviving tasks, and the discipline streak."""

import uuid
from datetime import datetime, timezone, timedelta

from .. import runtime
from ..ansi import (
    C_BOLD,
    C_B_GREEN,
    C_B_RED,
    C_B_YELLOW,
    C_CYAN,
    C_DIM,
    C_GRAY,
    C_GREEN,
    C_INV_RED,
    C_ORANGE,
    C_RED,
    C_RESET,
    C_WHITE,
    C_YELLOW,
)
from ..clock import get_local_date_str, get_local_now
from ..storage import (
    MAX_TOKENS,
    MERCY_DEADLINE_HOUR,
    TOKEN_EVERY_DAYS,
    enforce_day_rollover,
    get_history_todos,
    get_local_todos,
    get_retention_days,
    get_streak_data,
    save_history_todos,
    save_local_todos,
)
from ..rules import cap_error

# Task fields that belong to the day a task was planned, not to the day it's revived on.
_DAY_ONLY_FIELDS = ("gave_up", "gave_up_at", "gave_up_reason", "parent_title", "mit")


def get_indexed_history():
    """
    Returns list of tuples: (h_tag, date_str, task_dict)
    Sorted by date descending, then by task id.
    """
    history = get_history_todos()
    items = []
    counter = 1
    for d in sorted(history.keys(), reverse=True):
        tasks = history[d]
        for t in tasks:
            items.append((f"H{counter}", d, t))
            counter += 1
    return items


def history_tag_for(task_uuid: str):
    """The H-tag ('H3') of a history entry, found by its uuid, or None."""
    for h_tag, _, t in get_indexed_history():
        if isinstance(t, dict) and task_uuid and t.get("uuid") == task_uuid:
            return h_tag
    return None


def cli_history(args):
    """
    Syntax: history (or overdue / graveyard)
    Displays uncompleted tasks grouped under date headers, including tasks you gave up on.
    Retention window: 1-7 days (configurable via 'config retention <1-7>').
    """
    enforce_day_rollover()
    history = get_history_todos()
    retention_days = get_retention_days()
    today = get_local_date_str()
    try:
        today_dt = datetime.strptime(today, "%Y-%m-%d").date()
    except Exception:
        today_dt = get_local_now().date()

    if not history or not any(history.values()):
        return (
            f"{C_BOLD}=== OVERDUE & HISTORY GRAVEYARD (Retention: {retention_days} days) ==={C_RESET}\n"
            f"{C_GRAY}No overdue tasks in history. All past tasks were completed or retention window expired.{C_RESET}\n"
            f"{C_DIM}Incomplete tasks from previous days are preserved here for {retention_days} days.{C_RESET}"
        )

    indexed = get_indexed_history()
    lines = [
        f"{C_BOLD}=== OVERDUE & HISTORY GRAVEYARD (Retention: {retention_days} days) ==={C_RESET}"
    ]

    current_date = None
    for h_tag, d_str, t in indexed:
        if d_str != current_date:
            current_date = d_str
            try:
                d_dt = datetime.strptime(d_str, "%Y-%m-%d").date()
                days_ago = (today_dt - d_dt).days
                day_num = d_dt.day
            except Exception:
                days_ago = 1
                day_num = d_str.split("-")[-1]

            if days_ago <= 0:
                header_label = f"Today ({d_str}) — Day {day_num}"
            elif days_ago == 1:
                header_label = f"Yesterday ({d_str}) — Day {day_num}"
            else:
                header_label = f"{days_ago} days ago ({d_str}) — Day {day_num}"

            lines.append("")
            lines.append(f"{C_B_YELLOW}📅 {header_label}:{C_RESET}")

        due_info = f" {C_DIM}(due {t['due_time']}){C_RESET}" if t.get("due_time") else ""
        dur_info = f" {C_DIM}[{t['duration_minutes']}m]{C_RESET}" if t.get("duration_minutes") else ""
        if t.get("gave_up"):
            badge = f"{C_INV_RED} GAVE UP {C_RESET}"
            parent = f" {C_DIM}(part of: {t['parent_title']}){C_RESET}" if t.get("parent_title") else ""
            reason = f"\n      {C_DIM}why: {t['gave_up_reason']}{C_RESET}" if t.get("gave_up_reason") else ""
        else:
            badge = f"{C_INV_RED} OVERDUE {C_RESET}"
            parent = reason = ""
        lines.append(f"  {C_CYAN}[{h_tag}]{C_RESET} {C_B_RED}#{t['id']}{C_RESET} {t['title']}{parent}{due_info}{dur_info} {badge}{reason}")

        subtasks = t.get("subtasks", [])
        if subtasks:
            for idx, s in enumerate(subtasks):
                is_last = (idx == len(subtasks) - 1)
                branch = "└── " if is_last else "├── "
                glyph = f"{C_GREEN}[✓]{C_RESET}" if s.get("done") else f"{C_RED}[○]{C_RESET}"
                lines.append(f"      {C_GRAY}{branch}{C_RESET}{glyph} {s['id']} {s['title']}")

    yesterday_day = (today_dt - timedelta(days=1)).day
    lines.append("")
    lines.append(f"{C_DIM}How to resurrect tasks into today's active list:{C_RESET}")
    lines.append(f"  {C_CYAN}revive <day> <id>{C_RESET}  e.g. {C_WHITE}revive {yesterday_day} 1{C_RESET} (revives #1 from Day {yesterday_day})")
    lines.append(f"  {C_CYAN}revive H<num>{C_RESET}     e.g. {C_WHITE}revive H1{C_RESET} (revives using unique history tag)")
    lines.append(f"  {C_CYAN}revive <id>{C_RESET}        e.g. {C_WHITE}revive 1{C_RESET} (resolves if ID is unique across dates)")

    return "\n".join(lines)


def resolve_history_target(args):
    """Finds the history entry named by revive-style arguments (H1, '<day> <id>',
    'yesterday <id>', '<date> <id>' or a unique '<id>').
    Returns (match, error): match is (h_tag, date_str, task_dict), error is a message."""
    indexed = get_indexed_history()
    if not indexed:
        return None, f"{C_GRAY}History is currently empty. No overdue tasks to revive.{C_RESET}"

    # Case 1: H-Tag (e.g. 'H1', 'h2')
    if len(args) == 1 and args[0].upper().startswith("H") and args[0][1:].isdigit():
        req_h = args[0].upper()
        for h_tag, d_str, t in indexed:
            if h_tag == req_h:
                return (h_tag, d_str, t), None
        return None, f"{C_RED}Error: History tag '{req_h}' not found. Type 'history' to view tags.{C_RESET}"

    # Case 2: Date + ID (e.g. 'revive 18 1' or 'revive yesterday 1')
    if len(args) >= 2:
        day_tok = args[0].lower().strip()
        id_tok = args[1].strip()

        if day_tok.isdigit():
            req_day = int(day_tok)
            for h_tag, d_str, t in indexed:
                try:
                    d_day = int(d_str.split("-")[2])
                except Exception:
                    continue
                if d_day == req_day and str(t.get("id")) == id_tok:
                    return (h_tag, d_str, t), None
            return None, f"{C_RED}Error: No task with ID #{id_tok} found for Day {req_day}. Type 'history' to inspect.{C_RESET}"

        if day_tok in ("yesterday", "y"):
            today = get_local_date_str()
            try:
                today_dt = datetime.strptime(today, "%Y-%m-%d").date()
                yesterday_str = (today_dt - timedelta(days=1)).strftime("%Y-%m-%d")
            except Exception:
                yesterday_str = ""
            for h_tag, d_str, t in indexed:
                if d_str == yesterday_str and str(t.get("id")) == id_tok:
                    return (h_tag, d_str, t), None
            return None, f"{C_RED}Error: No task with ID #{id_tok} found for Yesterday. Type 'history' to inspect.{C_RESET}"

        for h_tag, d_str, t in indexed:
            if d_str == day_tok and str(t.get("id")) == id_tok:
                return (h_tag, d_str, t), None
        return None, f"{C_RED}Error: No task with ID #{id_tok} found for date '{day_tok}'. Type 'history' to inspect.{C_RESET}"

    # Case 3: Plain ID (e.g. 'revive 1')
    req_id = args[0].strip()
    matches = [(h_tag, d_str, t) for h_tag, d_str, t in indexed if str(t.get("id")) == req_id]
    if len(matches) == 1:
        return matches[0], None
    if len(matches) > 1:
        lines = [
            f"{C_YELLOW}[!] Ambiguous Task ID #{req_id} found on multiple dates:{C_RESET}"
        ]
        for h_tag, d_str, t in matches:
            try:
                day_num = int(d_str.split("-")[2])
            except Exception:
                day_num = d_str
            lines.append(f"  {C_CYAN}[{h_tag}]{C_RESET} Day {day_num} ({d_str}): {t.get('title')}")
        lines.append("")
        lines.append(f"Please specify the day number: {C_WHITE}revive <day> {req_id}{C_RESET} (e.g. {C_WHITE}revive {matches[0][1].split('-')[2]} {req_id}{C_RESET}) or {C_WHITE}revive {matches[0][0]}{C_RESET}")
        return None, "\n".join(lines)
    return None, f"{C_RED}Error: Task ID #{req_id} not found in history. Type 'history' to view overdue tasks.{C_RESET}"


def revive_match(match, bypass_cap: bool = False):
    """Moves one history entry into today's list. Returns the message to show."""
    h_tag, date_str, task_data = match
    todos = get_local_todos()
    today = get_local_date_str()

    if not bypass_cap:
        blocked = cap_error(todos, today)
        if blocked:
            return f"{blocked}\n{C_GRAY}(revive {h_tag} --force brings it back anyway.){C_RESET}"

    # 1. Remove from history
    history = get_history_todos()
    if date_str in history:
        history[date_str] = [t for t in history[date_str] if t.get("uuid") != task_data.get("uuid") and str(t.get("id")) != str(task_data.get("id"))]
        if not history[date_str]:
            del history[date_str]
        save_history_todos(history)

    # 2. Append to active todos with next sequential integer ID
    num_ids = [int(t["id"]) for t in todos if str(t.get("id", "")).isdigit()]
    next_id = str(max(num_ids) + 1) if num_ids else "1"

    orig_id = task_data.get("id")
    orig_title = task_data.get("title", "")

    revived_task = dict(task_data)
    for key in _DAY_ONLY_FIELDS:
        revived_task.pop(key, None)
    revived_task["id"] = next_id
    revived_task["uuid"] = str(uuid.uuid4())
    revived_task["task_date"] = today
    revived_task["done"] = False
    revived_task["updated_at"] = datetime.now(timezone.utc).isoformat()
    revived_task["synced"] = False
    if not isinstance(revived_task.get("subtasks"), list):
        revived_task["subtasks"] = []

    # Remap subtask IDs to new parent ID and reset completion
    subtasks = revived_task.get("subtasks", [])
    if isinstance(subtasks, list):
        for idx, s in enumerate(subtasks):
            if isinstance(s, dict):
                s["id"] = f"{next_id}.{idx + 1}"
                s["done"] = False

    todos.append(revived_task)
    save_local_todos(todos)

    try:
        runtime.window.PyTodoBridge.playSound("revive")
    except Exception:
        pass
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass

    return (
        f"{C_B_GREEN}✨ Resurrected task to today's active list:{C_RESET}\n"
        f"  {C_BOLD}#{next_id}{C_RESET} {orig_title} {C_DIM}(formerly [{h_tag}] #{orig_id} from {date_str}){C_RESET}\n"
        f"{C_DIM}Task is now active for today. Type 'ls' to view.{C_RESET}"
    )


def cli_revive(args):
    """
    Syntax:
      revive <day> <id>       e.g. revive 18 1 (revives task #1 from Day 18)
      revive H<num>           e.g. revive H1 (revives using unique history tag)
      revive yesterday <id>   e.g. revive yesterday 1
      revive <id>             e.g. revive 1 (resolves if unique across dates)
    Appends revived task to today's active list with next sequential integer ID.
    Counts toward today's open-task limit ('config max.tasks'); add --force to go over it.
    """
    force = any(a.lower() == "--force" for a in args)
    args = [a for a in args if a.lower() != "--force"]
    if not args:
        return (
            f"{C_RED}Error: Revive target required.{C_RESET}\n"
            f"Usage:\n"
            f"  {C_CYAN}revive <day> <id>{C_RESET}       (e.g. revive 18 1)\n"
            f"  {C_CYAN}revive H<index>{C_RESET}        (e.g. revive H1)\n"
            f"  {C_CYAN}revive yesterday <id>{C_RESET}  (e.g. revive yesterday 1)\n"
            f"  {C_CYAN}revive <id>{C_RESET}            (e.g. revive 1)"
        )

    enforce_day_rollover()
    match, error = resolve_history_target(args)
    if error:
        return error
    return revive_match(match, bypass_cap=force)


def _token_line(streak_data: dict) -> str:
    tokens = max(0, min(MAX_TOKENS, int(streak_data.get("tokens") or 0)))
    cur = int(streak_data.get("current_streak") or 0)
    icons = ("❄" * tokens) + ("·" * (MAX_TOKENS - tokens))
    if tokens >= MAX_TOKENS:
        nxt = "full"
    else:
        nxt = f"next one at a {(cur // TOKEN_EVERY_DAYS + 1) * TOKEN_EVERY_DAYS}-day streak"
    return f"  {C_BOLD}Mercy Tokens:{C_RESET}        {C_CYAN}{icons} {tokens}/{MAX_TOKENS}{C_RESET} {C_DIM}({nxt}){C_RESET}"


def rescue_available(streak_data: dict):
    """The streak 'mercy' could restore right now (int), or None."""
    reset = streak_data.get("last_reset")
    if not isinstance(reset, dict) or reset.get("rescued"):
        return None
    try:
        today_dt = datetime.strptime(get_local_date_str(), "%Y-%m-%d").date()
    except Exception:
        return None
    if reset.get("date") != (today_dt - timedelta(days=1)).strftime("%Y-%m-%d"):
        return None
    if get_local_now().hour >= MERCY_DEADLINE_HOUR:
        return None
    before = int(reset.get("streak_before") or 0)
    return before if before > 0 else None


def cli_streak(args):
    """
    Syntax: streak
    Displays the Discipline Streak Engine telemetry:
    - Current consecutive days with 100% completion
    - All-time high record and mercy tokens (one per 7 days in a row, hold up to 2)
    - Today's intraday progress toward midnight
    - 7-day completion history ledger
    """
    enforce_day_rollover()
    streak_data = get_streak_data()
    cur = streak_data.get("current_streak", 0)
    ath = streak_data.get("highest_streak", 0)
    today = get_local_date_str()

    if cur > 0 and cur >= ath:
        try:
            runtime.window.PyTodoBridge.playSound("streak")
        except Exception:
            pass

    todos = get_local_todos()
    today_todos = [t for t in todos if (t.get("task_date") or t.get("date") or today) == today]
    gave_up_today = [h for h in get_history_todos().get(today, []) if isinstance(h, dict) and h.get("gave_up")]
    total_today = len(today_todos) + len(gave_up_today)
    done_today = sum(1 for t in today_todos if t.get("done"))
    frozen_today = today in (streak_data.get("frozen_dates") or [])

    lines = [
        f"{C_BOLD}{C_ORANGE}🔥 DISCIPLINE STREAK ENGINE 🔥{C_RESET}",
        f"{C_GRAY}===================================================={C_RESET}",
        f"  {C_BOLD}Current Streak:{C_RESET}      {C_B_YELLOW}🔥 {cur} Day{'s' if cur != 1 else ''}{C_RESET}",
        f"  {C_BOLD}All-Time High (ATH):{C_RESET} {C_B_GREEN}🏆 {ath} Day{'s' if ath != 1 else ''}{C_RESET}",
        _token_line(streak_data),
        ""
    ]

    if total_today == 0:
        lines.append(f"  {C_BOLD}Today's Status:{C_RESET}      {C_GRAY}[○ 0 tasks scheduled for today]{C_RESET}")
    elif done_today == total_today:
        lines.append(f"  {C_BOLD}Today's Status:{C_RESET}      {C_B_GREEN}[✔ 100% Complete ({done_today}/{total_today}) — Streak +1 Solidifies at Midnight!]{C_RESET}")
    else:
        rem = total_today - done_today
        given = f", {len(gave_up_today)} given up" if gave_up_today else ""
        lines.append(f"  {C_BOLD}Today's Status:{C_RESET}      {C_YELLOW}[◐ {done_today}/{total_today} Done{given} — {rem} task{'s' if rem != 1 else ''} not finished yet]{C_RESET}")
    if frozen_today:
        lines.append(f"  {C_CYAN}❄ Today is frozen: if it ends unfinished, your streak is kept (it won't grow).{C_RESET}")
    rescuable = rescue_available(streak_data)
    if rescuable:
        lines.append(f"  {C_YELLOW}Your {rescuable}-day streak broke last night. 'mercy' brings it back until {MERCY_DEADLINE_HOUR}:00 today.{C_RESET}")

    lines.append("")
    lines.append(f"{C_BOLD}Recent 7-Day Completion Ledger:{C_RESET}")
    history_log = streak_data.get("history_log", {})
    if not isinstance(history_log, dict):
        history_log = {}
    try:
        today_dt = datetime.strptime(today, "%Y-%m-%d").date()
    except Exception:
        today_dt = get_local_now().date()

    has_log_entries = False
    for i in range(1, 8):
        past_date = (today_dt - timedelta(days=i)).strftime("%Y-%m-%d")
        if past_date in history_log:
            has_log_entries = True
            rec = history_log[past_date]
            tot = rec.get("total", 0)
            dn = rec.get("done", 0)
            pct = int(round((dn / tot * 100))) if tot > 0 else 0
            given = f", {rec['gave_up']} given up" if rec.get("gave_up") else ""
            if rec.get("success"):
                badge = f"{C_B_GREEN}[✔ PASS]{C_RESET} {pct}% ({dn}/{tot}) {C_B_GREEN}Streak Extended{C_RESET}"
            elif rec.get("rescued"):
                badge = f"{C_CYAN}[↺ RESCUED]{C_RESET} {pct}% ({dn}/{tot}{given}) {C_CYAN}Streak kept with mercy{C_RESET}"
            elif rec.get("frozen"):
                badge = f"{C_CYAN}[❄ FROZEN]{C_RESET} {pct}% ({dn}/{tot}{given}) {C_CYAN}Streak kept{C_RESET}"
            else:
                badge = f"{C_B_RED}[✘ FAIL]{C_RESET} {pct}% ({dn}/{tot}{given}) {C_RED}Streak Reset{C_RESET}"
            lines.append(f"  {past_date}: {badge}")

    if not has_log_entries:
        lines.append(f"  {C_GRAY}(No historical days logged yet. Complete today's tasks to begin!){C_RESET}")

    lines.append("")
    lines.append(f"{C_DIM}Rule: Complete 100% of your tasks before 23:59:59 each day to keep your streak alive.{C_RESET}")
    lines.append(f"{C_DIM}Any uncompleted tasks at midnight reset the streak to 0, and a task you give up counts as unfinished.{C_RESET}")
    lines.append(f"{C_DIM}Every {TOKEN_EVERY_DAYS} days in a row earns a mercy token: 'freeze' protects today, 'mercy' undoes last night's reset.{C_RESET}")
    return "\n".join(lines)
