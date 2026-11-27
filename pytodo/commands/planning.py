"""Morning sprint kickoff: pick today's top 3 Most Important Tasks ('plan' / 'standup')."""

from datetime import datetime, timezone, timedelta

from .. import runtime
from ..ansi import C_AMBER, C_BOLD, C_B_YELLOW, C_CYAN, C_DIM, C_GRAY, C_GREEN, C_RED, C_RESET, C_YELLOW
from ..text import truncate_visual, get_terminal_width
from ..clock import get_local_date_str, get_local_now
from ..storage import get_daily_log, get_local_todos, get_streak_data, save_local_todos
from ..timeparse import parse_due_input
from ..interactive import ask_line, can_ask
from .tasks import add_task

MAX_MITS = 3


def _today(todos, today):
    return [t for t in todos if (t.get("task_date") or today) == today]


def _mits(todos, today):
    return sorted((t for t in _today(todos, today) if t.get("mit") in (1, 2, 3)), key=lambda t: t["mit"])


def _touch(t):
    t["updated_at"] = datetime.now(timezone.utc).isoformat()
    t["synced"] = False


def _sync():
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass


def _set_mits(uuids_in_order) -> list:
    """Makes these tasks today's ►1..►3 (and clears the mark from the others)."""
    todos = get_local_todos()
    today = get_local_date_str()
    rank_of = {u: i + 1 for i, u in enumerate(uuids_in_order[:MAX_MITS])}
    for t in _today(todos, today):
        new = rank_of.get(t.get("uuid"))
        if t.get("mit") != new:
            if new:
                t["mit"] = new
            else:
                t.pop("mit", None)
            _touch(t)
    save_local_todos(todos)
    _sync()
    return _mits(todos, today)


def _plan_lines(mits) -> list:
    width = get_terminal_width()
    lines = [f"{C_BOLD}Today's top {len(mits)}:{C_RESET}"]
    for t in mits:
        glyph = f"{C_GREEN}[✓]{C_RESET}" if t.get("done") else f"{C_AMBER}[○]{C_RESET}"
        due = f" {C_DIM}(due {t['due_time']}){C_RESET}" if t.get("due_time") else ""
        title = truncate_visual(t.get("title", ""), max(8, width - 24))
        lines.append(f"  {C_B_YELLOW}►{t['mit']}{C_RESET} {glyph} [{C_CYAN}{t['id']}{C_RESET}] {title}{due}")
    done = sum(1 for t in mits if t.get("done"))
    nxt = next((t for t in mits if not t.get("done")), None)
    tail = f" Start with 'focus {nxt['id']}'." if nxt else " All done. Nice."
    lines.append(f"{C_DIM}{done}/{len(mits)} done.{tail}{C_RESET}")
    return lines


def _yesterday_recap() -> str:
    try:
        y = (datetime.strptime(get_local_date_str(), "%Y-%m-%d").date() - timedelta(days=1)).strftime("%Y-%m-%d")
    except ValueError:
        return ""
    data = get_streak_data()
    rec = get_daily_log().get(y) or (data.get("history_log") or {}).get(y)
    streak = int(data.get("current_streak") or 0)
    flame = f" Streak: {streak} 🔥" if streak else ""
    if not isinstance(rec, dict) or not rec.get("total"):
        return f"{C_GRAY}Yesterday: nothing planned.{flame}{C_RESET}"
    given = f", {rec['gave_up']} given up" if rec.get("gave_up") else ""
    mit = f", top 3: {rec['mit_done']}/{rec['mit_total']}" if rec.get("mit_total") else ""
    return f"{C_GRAY}Yesterday: {rec.get('done', 0)}/{rec['total']} done{given}{mit}.{flame}{C_RESET}"


def _find_open(todos, today, ref: str):
    """(task, error) for a typed task ID."""
    t = next((x for x in _today(todos, today) if x["id"] == ref), None)
    if t is None:
        return None, f"{C_RED}No task [{ref}] today.{C_RESET}"
    if t.get("done"):
        return None, f"{C_YELLOW}[{ref}] is already done. Pick an open task.{C_RESET}"
    return t, None


async def _wizard(intro: str) -> str:
    today = get_local_date_str()
    todos = get_local_todos()
    open_tasks = [t for t in _today(todos, today) if not t.get("done")]
    width = get_terminal_width()
    lines = [intro] if intro else []
    lines.append(f"{C_BOLD}=== MORNING SPRINT: pick your top {MAX_MITS} for today ==={C_RESET}")
    if open_tasks:
        for t in open_tasks[:12]:
            due = f" {C_DIM}(due {t['due_time']}){C_RESET}" if t.get("due_time") else ""
            lines.append(f"  [{C_CYAN}{t['id']}{C_RESET}] {truncate_visual(t.get('title', ''), max(8, width - 20))}{due}")
        if len(open_tasks) > 12:
            lines.append(f"  {C_DIM}… and {len(open_tasks) - 12} more ('ls'){C_RESET}")
    else:
        lines.append(f"  {C_GRAY}(no open tasks yet){C_RESET}")
    lines.append(f"{C_GRAY}Type a task ID, or a new task (e.g. Draft slides by 3pm). Empty line = finished, Ctrl+C = cancel.{C_RESET}")
    pending = "\n".join(lines) + "\n"

    picks = []
    for rank in range(1, MAX_MITS + 1):
        while True:
            answer = await ask_line(f"{pending}{C_B_YELLOW}►{rank}{C_RESET} > ")
            pending = ""
            if answer is None:
                return f"{C_GRAY}Plan cancelled. Your top 3 wasn't changed.{C_RESET}"
            answer = answer.strip()
            if not answer:
                break
            todos = get_local_todos()
            if answer.isdigit():
                task, err = _find_open(todos, today, answer)
            else:
                task, msg = add_task(answer.split())
                err = msg if task is None else None
                if task is not None:
                    pending = f"{msg}\n"
            if err:
                pending = f"{err}\n"
                continue
            if task.get("uuid") in picks:
                pending = f"{C_YELLOW}[{task['id']}] is already in your top 3.{C_RESET}\n"
                continue
            picks.append(task.get("uuid"))
            if not task.get("due_time"):
                when = await ask_line(f"{pending}   Deadline for [{task['id']}] {task.get('title', '')}? (e.g. 3pm, Enter = none) ")
                pending = ""
                if when is None:
                    return f"{C_GRAY}Plan cancelled. Your top 3 wasn't changed.{C_RESET}"
                if when.strip():
                    _, hm = parse_due_input(when.strip())
                    if hm:
                        todos = get_local_todos()
                        t = next((x for x in todos if x.get("uuid") == task.get("uuid")), None)
                        if t is not None:
                            t["due_time"] = hm
                            _touch(t)
                            save_local_todos(todos)
                        pending = f"   {C_GREEN}Due {hm}.{C_RESET}\n"
                    else:
                        pending = f"   {C_YELLOW}Couldn't read '{when.strip()}' as a time, so no deadline was set.{C_RESET}\n"
            break
        if not answer:
            break

    if not picks:
        return f"{pending}{C_GRAY}No top 3 set. Run 'plan' again when you're ready.{C_RESET}"
    mits = _set_mits(picks)
    return f"{pending}" + "\n".join(_plan_lines(mits) + [f"{C_GREEN}Locked in. 'plan' shows it again.{C_RESET}"])


async def cli_plan(args, intro: str = ""):
    """
    Syntax: plan                   (pick today's top 3, one at a time)
            plan <id> [<id> <id>]  (set them directly, most important first)
            plan show | plan clear
    Morning sprint kickoff: lock in your 3 Most Important Tasks (MITs) and their deadlines.
    They're marked ►1-►3 in 'ls'. Also: 'standup' shows yesterday first.
    """
    today = get_local_date_str()
    todos = get_local_todos()
    sub = args[0].lower() if args else ""

    if sub in ("show", "ls", "status"):
        mits = _mits(todos, today)
        if not mits:
            return f"{C_GRAY}No top 3 set for today. Run 'plan' to pick them, or 'plan 2 5 1'.{C_RESET}"
        return "\n".join(_plan_lines(mits))

    if sub in ("clear", "reset", "none"):
        if not _mits(todos, today):
            return f"{C_GRAY}No top 3 set for today.{C_RESET}"
        _set_mits([])
        return f"{C_YELLOW}Top 3 cleared.{C_RESET}"

    if args:
        refs = [a.strip() for a in args if a.strip()]
        if len(refs) > MAX_MITS:
            return f"{C_RED}Error: Pick up to {MAX_MITS} tasks (most important first), e.g. plan 2 5 1.{C_RESET}"
        if len(set(refs)) != len(refs):
            return f"{C_RED}Error: Each task can only be picked once.{C_RESET}"
        chosen = []
        for ref in refs:
            task, err = _find_open(todos, today, ref)
            if err:
                return f"{err} {C_GRAY}Type 'ls' to see today's IDs.{C_RESET}"
            chosen.append(task.get("uuid"))
        return "\n".join(_plan_lines(_set_mits(chosen)))

    if not can_ask():
        return _non_interactive_help(todos, today, _mits(todos, today), intro)
    return await _wizard(intro)


def _non_interactive_help(todos, today, mits, intro) -> str:
    lines = [intro] if intro else []
    if mits:
        lines += _plan_lines(mits)
    else:
        open_ids = [t["id"] for t in _today(todos, today) if not t.get("done")]
        lines.append(f"{C_GRAY}No top 3 set for today.{C_RESET}")
        if open_ids:
            lines.append(f"Pick them with {C_CYAN}plan {' '.join(open_ids[:3])}{C_RESET} (most important first).")
        else:
            lines.append("Add tasks first ('add <title>'), then pick them with 'plan <id> <id> <id>'.")
    return "\n".join(lines)


async def cli_standup(args):
    """
    Syntax: standup
    Yesterday in one line, then the same top-3 kickoff as 'plan'.
    """
    return await cli_plan(args, intro=_yesterday_recap())
