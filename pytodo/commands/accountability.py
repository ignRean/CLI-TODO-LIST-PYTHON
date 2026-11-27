"""Accountability: giving up on a task out loud (giveup, and rm's "I quit" check),
and spending mercy tokens on the streak (freeze, mercy)."""

from datetime import datetime, timezone, timedelta

from .. import runtime
from ..ansi import C_B_GREEN, C_B_RED, C_CYAN, C_DIM, C_GRAY, C_GREEN, C_RED, C_RESET, C_YELLOW
from ..text import sanitize_text
from ..clock import get_local_date_str, get_local_now
from ..storage import (
    MAX_TOKENS,
    MERCY_DEADLINE_HOUR,
    TOKEN_EVERY_DAYS,
    add_tombstone,
    get_daily_log,
    get_history_todos,
    get_local_todos,
    get_streak_data,
    open_ids_hint,
    save_daily_log,
    save_history_todos,
    save_local_todos,
    save_streak_data,
)
from ..interactive import ask_line, can_ask, confirm
from .tasks import cli_rm, rm_protected
from .history import history_tag_for, rescue_available, resolve_history_target, revive_match

QUIT_PHRASE = "i quit"


def _sound(name: str):
    try:
        runtime.window.PyTodoBridge.playSound(name)
    except Exception:
        pass


def _sync():
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass


def _streak_warning() -> str:
    data = get_streak_data()
    cur = int(data.get("current_streak") or 0)
    today = get_local_date_str()
    if today in (data.get("frozen_dates") or []):
        return f"{C_CYAN}Today is frozen, so your streak is safe.{C_RESET}"
    tokens = int(data.get("tokens") or 0)
    if cur > 0:
        protect = f" unless you 'freeze' today ({tokens} token{'s' if tokens != 1 else ''})" if tokens else ""
        return f"{C_YELLOW}It counts as unfinished: your {cur}-day streak resets at midnight{protect}.{C_RESET}"
    return f"{C_GRAY}It counts as unfinished for today's streak.{C_RESET}"


def give_up(target_id: str, reason: str = "") -> str:
    """Removes an open task or subtask from today and logs it in history as given up."""
    target_id = str(target_id).strip()
    todos = get_local_todos()
    today = get_local_date_str()
    now_iso = datetime.now(timezone.utc).isoformat()
    reason = sanitize_text(reason)[:200]

    parent_id = target_id.split(".", 1)[0]
    parent = next((t for t in todos if t["id"] == parent_id or t.get("uuid") == parent_id), None)
    if parent is None:
        kind = "Subtask" if "." in target_id else "Task ID"
        return f"{C_RED}Error: {kind} '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks='.' in target_id)}"
    planned_for = parent.get("task_date") or today
    if planned_for > today:
        return (f"{C_GRAY}[{target_id}] is planned for {planned_for}, so there's nothing to give up yet. "
                f"'rm {target_id}' deletes it.{C_RESET}")

    if "." in target_id:
        subs = parent.get("subtasks", [])
        idx = next((i for i, s in enumerate(subs) if s.get("id") == target_id), None)
        if idx is None:
            return f"{C_RED}Error: Subtask '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"
        sub = subs[idx]
        if sub.get("done"):
            return f"{C_GRAY}Subtask [{target_id}] is already done, so there's nothing to give up. 'rm {target_id}' deletes it.{C_RESET}"
        subs.pop(idx)
        if subs and all(s.get("done") for s in subs if isinstance(s, dict)):
            parent["done"] = True
        parent["updated_at"] = now_iso
        parent["synced"] = False
        entry = {
            "id": target_id,
            "uuid": sub.get("uuid") or f"{parent.get('uuid')}:{target_id}",
            "title": sub.get("title", ""),
            "parent_title": parent.get("title", ""),
            "task_date": parent.get("task_date") or today,
            "due_time": sub.get("due_time"),
            "duration_minutes": sub.get("duration_minutes"),
            "done": False,
            "subtasks": [],
            "created_at": sub.get("created_at") or now_iso,
            "updated_at": now_iso,
        }
        title = sub.get("title", "")
    else:
        if parent.get("done"):
            return f"{C_GRAY}Task [{target_id}] is already done, so there's nothing to give up. 'rm {target_id}' deletes it.{C_RESET}"
        todos.remove(parent)
        add_tombstone(parent.get("uuid") or str(parent.get("id")))
        entry = dict(parent)
        entry.pop("synced", None)
        entry["updated_at"] = now_iso
        title = parent.get("title", "")

    entry["gave_up"] = True
    entry["gave_up_at"] = now_iso
    if reason:
        entry["gave_up_reason"] = reason
    history = get_history_todos()
    history.setdefault(today, []).append(entry)
    save_history_todos(history)
    save_local_todos(todos)
    _sound("fail")
    _sync()

    tag = history_tag_for(entry["uuid"])
    back = f" Changed your mind? 'revive {tag}' brings it back." if tag else ""
    return (
        f"{C_B_RED}[✘] Gave up:{C_RESET} [{target_id}] {title}\n"
        f"{_streak_warning()}\n"
        f"{C_GRAY}Logged in 'history' as given up.{back}{C_RESET}"
    )


def cli_giveup(args):
    """
    Syntax: giveup <id> [reason]  (e.g. giveup 3, giveup 2.1 blocked by the API)
    Admit defeat on a task or subtask you won't finish today. It leaves today's list and
    is logged in 'history' as given up (revive it if you change your mind). It counts as
    unfinished, so today won't count toward your streak unless you 'freeze' it.
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Usage: giveup <id> [reason]{C_RESET}"
    return give_up(args[0], " ".join(args[1:]))


async def cli_rm_command(args):
    """
    Syntax: rm <id> (or del / delete)
    Deletes a task or subtask by ID ('undo' brings it back).
    Open tasks for today can only be deleted in their first 5 minutes (to fix a typo).
    After that, deleting one means giving up: rm asks you to type "I quit" (or use 'giveup <id>').
    """
    if args:
        todos = get_local_todos()
        target = args[0].strip()
        item = rm_protected(todos, target)
        if item is not None and can_ask():
            answer = await ask_line(
                f"{C_YELLOW}[{target}] {item.get('title', '')} is still open. Deleting it means giving up on it.{C_RESET}\n"
                f"Type \"I quit\" to give up, or press Enter to keep it: "
            )
            if answer is None or answer.strip().lower().rstrip(".!") != QUIT_PHRASE:
                return (f"{C_GREEN}Kept [{target}]. Nothing was deleted.{C_RESET} "
                        f"{C_GRAY}(To give up on it later: giveup {target}){C_RESET}")
            return give_up(target, " ".join(args[1:]))
    return cli_rm(args)


def _spend_token(data: dict):
    data["tokens"] = max(0, int(data.get("tokens") or 0) - 1)


def _no_tokens_message(data: dict) -> str:
    cur = int(data.get("current_streak") or 0)
    nxt = (cur // TOKEN_EVERY_DAYS + 1) * TOKEN_EVERY_DAYS
    return (
        f"{C_RED}No mercy tokens left.{C_RESET} {C_GRAY}You earn one for every {TOKEN_EVERY_DAYS} days in a row "
        f"at 100% (you can hold {MAX_TOKENS}). Next one at a {nxt}-day streak; you're at {cur}.{C_RESET}"
    )


async def cli_freeze(args):
    """
    Syntax: freeze [--yes]
    Spend a mercy token to protect today: if the day ends unfinished, your streak is
    kept instead of reset (it doesn't grow either). You earn a token for every 7 days
    in a row at 100% and can hold 2. Can't be undone.
    """
    data = get_streak_data()
    today = get_local_date_str()
    frozen = list(data.get("frozen_dates") or [])
    tokens = int(data.get("tokens") or 0)
    cur = int(data.get("current_streak") or 0)
    if args and args[0].lower() in ("status", "info"):
        state = "frozen" if today in frozen else "not frozen"
        return f"{C_CYAN}[i] Today is {state}. Mercy tokens: {tokens}/{MAX_TOKENS}.{C_RESET}"
    if today in frozen:
        return f"{C_CYAN}❄ Today is already frozen. Your {cur}-day streak is safe until midnight.{C_RESET}"
    if tokens <= 0:
        return _no_tokens_message(data)

    if not any(a.lower() in ("--yes", "-y", "yes") for a in args):
        if not can_ask():
            return f"{C_YELLOW}This spends a mercy token. To confirm, run: freeze --yes{C_RESET}"
        ok = await confirm(f"Spend 1 of your {tokens} mercy token{'s' if tokens != 1 else ''} to freeze today? [y/N] ")
        if not ok:
            return f"{C_GRAY}Cancelled. No token spent.{C_RESET}"

    data = get_streak_data()
    _spend_token(data)
    data["frozen_dates"] = sorted(set(frozen + [today]))
    save_streak_data(data)
    _sound("freeze")
    return (
        f"{C_CYAN}❄ Today is frozen.{C_RESET} If it ends unfinished, your {cur}-day streak is kept (it won't grow).\n"
        f"{C_GRAY}Finishing everything still counts as a full day. Tokens left: {data['tokens']}/{MAX_TOKENS}.{C_RESET}"
    )


async def cli_mercy(args):
    """
    Syntax: mercy [<history id>] [--yes]  (e.g. mercy, mercy H1)
    Rescue last night's broken streak with a mercy token, until 12:00 the next day.
    Name one of yesterday's unfinished tasks (as in 'revive') to also carry it into today.
    """
    yes = any(a.lower() in ("--yes", "-y") for a in args)
    target_args = [a for a in args if a.lower() not in ("--yes", "-y")]
    data = get_streak_data()
    tokens = int(data.get("tokens") or 0)
    reset = data.get("last_reset") if isinstance(data.get("last_reset"), dict) else None
    try:
        yesterday = (datetime.strptime(get_local_date_str(), "%Y-%m-%d").date() - timedelta(days=1)).strftime("%Y-%m-%d")
    except Exception:
        yesterday = ""

    before = rescue_available(data)
    if before is None:
        if reset and reset.get("date") == yesterday and reset.get("rescued"):
            return f"{C_GRAY}Last night's streak was already rescued.{C_RESET}"
        if reset and reset.get("date") == yesterday and get_local_now().hour >= MERCY_DEADLINE_HOUR:
            return (f"{C_RED}Too late: a broken streak can be rescued until {MERCY_DEADLINE_HOUR}:00 the next day.{C_RESET}\n"
                    f"{C_GRAY}Unfinished tasks can still come back with 'revive'.{C_RESET}")
        return (f"{C_GRAY}Nothing to rescue: your streak didn't break last night.{C_RESET}\n"
                f"{C_GRAY}To protect today instead, use 'freeze'. To bring back a task, use 'revive'.{C_RESET}")
    if tokens <= 0:
        return _no_tokens_message(data)

    match = None
    if target_args:
        match, error = resolve_history_target(target_args)
        if error:
            return error

    if not yes:
        if not can_ask():
            again = " ".join(target_args + ["--yes"])
            return f"{C_YELLOW}This spends a mercy token. To confirm, run: mercy {again}{C_RESET}"
        carry = f" and bring back '{match[2].get('title', '')}'" if match else ""
        ok = await confirm(f"Spend 1 of your {tokens} mercy token{'s' if tokens != 1 else ''} to restore your {before}-day streak{carry}? [y/N] ")
        if not ok:
            return f"{C_GRAY}Cancelled. No token spent.{C_RESET}"

    data = get_streak_data()
    _spend_token(data)
    data["current_streak"] = before
    data["highest_streak"] = max(int(data.get("highest_streak") or 0), before)
    data["last_reset"] = dict(reset, rescued=True)
    log = data.get("history_log") if isinstance(data.get("history_log"), dict) else {}
    if yesterday in log:
        log[yesterday] = dict(log[yesterday], rescued=True)
    data["history_log"] = log
    save_streak_data(data)
    daily = get_daily_log()
    if yesterday in daily:
        daily[yesterday] = dict(daily[yesterday], rescued=True)
        save_daily_log(daily)
    _sound("revive")

    out = [f"{C_B_GREEN}↺ Streak rescued: back to {before} 🔥{C_RESET} {C_GRAY}Tokens left: {data['tokens']}/{MAX_TOKENS}.{C_RESET}"]
    if match:
        out.append(revive_match(match, bypass_cap=True))
    else:
        out.append(f"{C_DIM}Yesterday's unfinished tasks are still in 'history' if you want any back ('revive').{C_RESET}")
    return "\n".join(out)
