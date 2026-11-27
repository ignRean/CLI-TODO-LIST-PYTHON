"""Accountability rules shared by several commands.

* Open tasks can't be deleted quietly: once a task is more than a few minutes old,
  'rm' asks you to give up on it instead ('giveup', logged in history).
* The Ivy Lee cap: at most N open tasks per day ('config max.tasks', default 6).
"""

from datetime import datetime, timezone

from .ansi import C_B_RED, C_GRAY, C_RESET
from .clock import get_local_date_str
from .storage import get_max_tasks

# A task added in the last 5 minutes can still be deleted with 'rm' (fixing a typo
# isn't giving up). After that, deleting an open task means 'giveup'.
GRACE_SECONDS = 5 * 60


def age_seconds(item: dict):
    """Seconds since the item was created (real clock, UTC), or None if unknown."""
    raw = item.get("created_at") if isinstance(item, dict) else None
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - dt).total_seconds()


def needs_giveup(item: dict, task_date=None) -> bool:
    """True if deleting this task or subtask would be quietly dropping a commitment:
    it's still open, it's for today (or an earlier day), and it isn't brand new."""
    if not isinstance(item, dict) or item.get("done"):
        return False
    if task_date and str(task_date) > get_local_date_str():
        return False  # planned for a later day: rearranging plans is fine
    age = age_seconds(item)
    if age is not None and age < GRACE_SECONDS:
        return False
    return True


def open_tasks_on(todos: list, date_str: str) -> int:
    today = get_local_date_str()
    return sum(
        1 for t in todos
        if isinstance(t, dict) and not t.get("done") and (t.get("task_date") or today) == date_str
    )


def cap_error(todos: list, task_date: str, adding: int = 1):
    """The 'overcommitment blocked' message if adding would go over the cap, else None."""
    cap = get_max_tasks()
    if cap is None:
        return None
    open_now = open_tasks_on(todos, task_date)
    if open_now + adding <= cap:
        return None
    when = "today" if task_date == get_local_date_str() else f"on {task_date}"
    return (
        f"{C_B_RED}[!] OVERCOMMITMENT BLOCKED: you already have {open_now} open "
        f"task{'' if open_now == 1 else 's'} {when} (limit {cap}).{C_RESET}\n"
        f"{C_GRAY}Finish one first ('done <id>'), give one up ('giveup <id>'), or add it anyway with --force.\n"
        f"Change the limit with 'config max.tasks <n>' or switch it off with 'config max.tasks off'.{C_RESET}"
    )
