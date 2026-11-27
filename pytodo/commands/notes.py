"""Task notes (links, commands, extra context) and the 'show' detail view."""

from datetime import datetime, timezone

from .. import runtime
from ..ansi import C_AMBER, C_BOLD, C_B_YELLOW, C_CYAN, C_DIM, C_GRAY, C_GREEN, C_RED, C_RESET, C_YELLOW
from ..text import sanitize_text
from ..clock import get_local_date_str, utc_to_local
from ..storage import get_local_todos, get_routines, open_ids_hint, save_local_todos
from ..deadlines import get_deadline_info

MAX_NOTES = 20
MAX_NOTE_LEN = 500


def _find_task(todos, ref: str):
    ref = str(ref).strip()
    return next((t for t in todos if t["id"] == ref or t.get("uuid") == ref), None)


def _fmt_minutes(minutes: int) -> str:
    minutes = int(round(minutes))
    h, m = divmod(minutes, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def _notes_block(t) -> list:
    notes = t.get("notes") or []
    if not notes:
        return [f"{C_GRAY}No notes yet. Add one with: note {t['id']} <text>{C_RESET}"]
    out = [f"{C_BOLD}Notes:{C_RESET}"]
    out.extend(f"  {C_CYAN}{i}.{C_RESET} {n}" for i, n in enumerate(notes, 1))
    return out


def cli_note(args):
    """
    Syntax: note <id> <text>      (attach a link, command or detail to a task)
            note <id>             (list its notes)
            note <id> --rm <n>    (delete note n)
            note <id> --clear     (delete all notes)
    Keeps extra context out of the task title. Tasks with notes show ≡ in 'ls'.
    """
    if not args:
        return f"{C_RED}Error: Task ID required. Usage: note <id> <text>{C_RESET}"
    ref = args[0].strip()
    if "." in ref:
        parent = ref.split(".", 1)[0]
        return f"{C_YELLOW}Notes go on tasks, not subtasks. Try: note {parent} <text>{C_RESET}"
    todos = get_local_todos()
    t = _find_task(todos, ref)
    if t is None:
        return f"{C_RED}Error: Task ID '{ref}' not found.{C_RESET}{open_ids_hint(todos)}"
    rest = args[1:]
    if not rest:
        return "\n".join([f"[{C_CYAN}{t['id']}{C_RESET}] {t.get('title', '')}"] + _notes_block(t))

    notes = [n for n in (t.get("notes") or []) if isinstance(n, str)]
    flag = rest[0].lower()
    if flag in ("--clear", "-clear"):
        if not notes:
            return f"{C_GRAY}[{t['id']}] has no notes.{C_RESET}"
        t["notes"] = []
        msg = f"{C_YELLOW}[-] Removed {len(notes)} note{'s' if len(notes) != 1 else ''} from [{t['id']}].{C_RESET}"
    elif flag in ("--rm", "-rm", "--del", "--delete"):
        if len(rest) < 2 or not rest[1].isdigit() or not (1 <= int(rest[1]) <= len(notes)):
            count = len(notes)
            return f"{C_RED}Error: Give the note number to delete (1-{count}), e.g. note {t['id']} --rm 1.{C_RESET}" if count else f"{C_GRAY}[{t['id']}] has no notes.{C_RESET}"
        removed = notes.pop(int(rest[1]) - 1)
        t["notes"] = notes
        msg = f"{C_YELLOW}[-] Note removed from [{t['id']}]:{C_RESET} {removed}"
    else:
        text = sanitize_text(" ".join(rest))[:MAX_NOTE_LEN]
        if not text:
            return f"{C_RED}Error: Note text required. Usage: note {t['id']} <text>{C_RESET}"
        if len(notes) >= MAX_NOTES:
            return f"{C_RED}Error: [{t['id']}] already has {MAX_NOTES} notes. Remove one with 'note {t['id']} --rm <n>'.{C_RESET}"
        notes.append(text)
        t["notes"] = notes
        msg = f"{C_GREEN}[+] Note {len(notes)} added to [{t['id']}] {t.get('title', '')}{C_RESET} {C_GRAY}('show {t['id']}' to see everything){C_RESET}"

    t["updated_at"] = datetime.now(timezone.utc).isoformat()
    t["synced"] = False
    save_local_todos(todos)
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass
    return msg


def cli_show(args):
    """
    Syntax: show <id>  (e.g. show 3, show 3.1)
    Everything about one task: status, deadline, estimate, focus time, subtasks and notes.
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Usage: show <id>{C_RESET}"
    ref = args[0].strip()
    todos = get_local_todos()
    parent_ref = ref.split(".", 1)[0]
    t = _find_task(todos, parent_ref)
    if t is None:
        return f"{C_RED}Error: Task ID '{parent_ref}' not found.{C_RESET}{open_ids_hint(todos)}"
    sub = None
    if "." in ref:
        sub = next((s for s in t.get("subtasks", []) if s.get("id") == ref), None)
        if sub is None:
            return f"{C_RED}Error: Subtask '{ref}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"

    item = sub or t
    today = get_local_date_str()
    date = t.get("task_date") or today
    status = f"{C_GREEN}done{C_RESET}" if item.get("done") else f"{C_AMBER}open{C_RESET}"
    when = "today" if date == today else date
    lines = []
    mit = f"  {C_B_YELLOW}►{t['mit']} top 3{C_RESET}" if (t.get("mit") and sub is None) else ""
    lines.append(f"{C_BOLD}[{item.get('id')}] {item.get('title', '')}{C_RESET}{mit}")
    if sub is not None:
        lines.append(f"{C_DIM}Part of [{t['id']}] {t.get('title', '')}{C_RESET}")

    due = ""
    if item.get("due_time"):
        badge = ""
        if not item.get("done"):
            _, tag, color = get_deadline_info(dict(item, task_date=date))
            badge = f" {color}{tag.strip()}{C_RESET}"
        due = f" · due {item['due_time']}{badge}"
    lines.append(f"Status:    {status} · {when}{due}")

    est = item.get("duration_minutes")
    spent = int(item.get("focus_sec") or 0) / 60
    parts = []
    if est:
        parts.append(f"estimate {_fmt_minutes(est)}")
    if spent > 0:
        parts.append(f"focused {_fmt_minutes(spent)}" if spent >= 1 else "focused under 1m")
    if parts:
        lines.append(f"Time:      {' · '.join(parts)}")

    if sub is None:
        subs = t.get("subtasks", [])
        if subs:
            done = sum(1 for s in subs if s.get("done"))
            lines.append(f"Subtasks:  {done}/{len(subs)} done")
            for i, s in enumerate(subs):
                branch = "└──" if i == len(subs) - 1 else "├──"
                glyph = f"{C_GREEN}[✓]{C_RESET}" if s.get("done") else f"{C_AMBER}[○]{C_RESET}"
                meta = []
                if s.get("due_time"):
                    meta.append(f"due {s['due_time']}")
                if s.get("duration_minutes"):
                    meta.append(f"{s['duration_minutes']}m")
                meta_str = f" {C_DIM}({', '.join(meta)}){C_RESET}" if meta else ""
                lines.append(f"  {C_GRAY}{branch}{C_RESET} {glyph} {s.get('id')} {s.get('title', '')}{meta_str}")
        lines.extend(_notes_block(t))

    extra = []
    created = str(item.get("created_at") or "")
    if len(created) >= 16:
        try:
            local = utc_to_local(datetime.fromisoformat(created.replace("Z", "+00:00")))
            extra.append(f"added {local.strftime('%Y-%m-%d %H:%M')}")
        except ValueError:
            pass
    if t.get("routine_id") and sub is None:
        r = next((r for r in get_routines() if r.get("id") == t["routine_id"]), None)
        extra.append(f"from routine {t['routine_id']}" + ("" if r else " (since removed)"))
    if not t.get("synced"):
        extra.append("not synced yet")
    if extra:
        lines.append(f"{C_DIM}{' · '.join(extra)}{C_RESET}")
    return "\n".join(lines)
