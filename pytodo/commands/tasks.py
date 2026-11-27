"""Task commands: add, ls, done, undone, edit, subtask, rm, undo."""

import uuid
from datetime import datetime, timezone

from .. import runtime
from ..ansi import (
    C_AMBER,
    C_BOLD,
    C_B_YELLOW,
    C_CYAN,
    C_DIM,
    C_GRAY,
    C_GREEN,
    C_RED,
    C_RESET,
    C_WHITE,
    C_YELLOW,
)
from ..text import get_terminal_width, get_visual_width, pad_string, sanitize_text, truncate_visual
from ..clock import get_local_date_str, get_local_now
from ..storage import (
    UNDO_HINT,
    add_tombstone,
    clear_undo_record,
    get_local_todos,
    get_pairing_code,
    get_tombstones,
    get_undo_record,
    open_ids_hint,
    purge_expired_tasks,
    save_local_todos,
    save_tombstones,
    save_undo_record,
)
from ..timeparse import parse_due_input, parse_duration, parse_natural_task
from ..deadlines import get_deadline_info
from ..rules import cap_error, needs_giveup


def title_markers(t: dict):
    """(prefix, suffix) shown around a task title in lists: ►1-►3 for today's top 3
    ('plan') and ≡ when the task has notes ('note')."""
    prefix = f"{C_B_YELLOW}►{t['mit']}{C_RESET} " if t.get("mit") in (1, 2, 3) else ""
    suffix = f" {C_DIM}≡{C_RESET}" if t.get("notes") else ""
    return prefix, suffix


# 5. CLI Command Implementations
def cli_add(args):
    """
    Syntax: add <title> [--due HH:MM] [--duration Xm] [-s | --sub <subtask_title> ...] [--force]
    Adds a new task with optional deadline, target duration, and one-shot subtasks.
    You can have up to 6 open tasks a day ('config max.tasks'); --force adds one more anyway.
    """
    return add_task(args)[1]


def add_task(args, bypass_cap: bool = False):
    """cli_add's work: returns (new task dict or None, message to show)."""
    if not args:
        return None, f"{C_RED}Error: Task title required. Usage: add <title> [--due HH:MM] [--duration Xm] [-s <subtask>]{C_RESET}"

    due_time = None
    due_date_override = None
    duration_min = None
    subtask_titles = []
    title_words = []
    force = bypass_cap

    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--due" and i + 1 < len(args):
            raw_due = args[i + 1]
            p_date, p_time = parse_due_input(raw_due)
            if not p_date and not p_time:
                return None, f"{C_RED}Error: Invalid due time format '{raw_due}'. Use HH:MM, 6pm, tomorrow, or 'tomorrow 6pm'.{C_RESET}"
            if p_date:
                due_date_override = p_date
            due_time = p_time
            i += 2
        elif arg == "--duration" and i + 1 < len(args):
            duration_min = parse_duration(args[i + 1])
            if not duration_min:
                return None, f"{C_RED}Error: Invalid duration format '{args[i + 1]}'. Use 45m, 1h, or 1h30m.{C_RESET}"
            i += 2
        elif (arg in ("--sub", "-s", "--subtask")) and i + 1 < len(args):
            sub_title = sanitize_text(args[i + 1])
            if sub_title:
                subtask_titles.append(sub_title)
            i += 2
        elif arg.lower() == "--force":
            force = True
            i += 1
        else:
            title_words.append(arg)
            i += 1

    raw_title_candidate = sanitize_text(" ".join(title_words))
    if not raw_title_candidate:
        return None, f"{C_RED}Error: Task title required.{C_RESET}"

    # Natural Language Parsing on Primary Task Title with Flag Precedence
    has_explicit_due = (due_date_override is not None) or (due_time is not None)
    nlp_task = parse_natural_task(
        raw_title_candidate,
        explicit_due="explicit" if has_explicit_due else None,
        explicit_duration=duration_min,
        now=get_local_now()
    )
    title = nlp_task["title"]
    if not due_date_override and nlp_task["due_date"]:
        due_date_override = nlp_task["due_date"]
    if not due_time and nlp_task["due_time"]:
        due_time = nlp_task["due_time"]
    if duration_min is None and nlp_task["duration_minutes"]:
        duration_min = nlp_task["duration_minutes"]

    purge_expired_tasks()
    todos = get_local_todos()
    now_iso = datetime.now(timezone.utc).isoformat()
    today_date = get_local_date_str()
    task_date = due_date_override or today_date

    if not force:
        blocked = cap_error(todos, task_date)
        if blocked:
            return None, blocked

    # Sequential monotonic integer ID: 1, 2, 3...
    existing_nums = [int(t["id"]) for t in todos if str(t.get("id", "")).isdigit()]
    task_id = str(max(existing_nums, default=0) + 1)
    backend_uuid = str(uuid.uuid4())

    subtasks = []
    for idx, stitle in enumerate(subtask_titles):
        nlp_sub = parse_natural_task(stitle, now=get_local_now())
        subtasks.append({
            "id": f"{task_id}.{idx + 1}",
            "uuid": str(uuid.uuid4()),
            "title": nlp_sub["title"],
            "due_time": nlp_sub["due_time"],
            "duration_minutes": nlp_sub["duration_minutes"],
            "done": False,
            "created_at": now_iso,
            "updated_at": now_iso
        })

    new_task = {
        "id": task_id,
        "uuid": backend_uuid,
        "pairing_code": get_pairing_code() or "",
        "task_date": task_date,
        "title": title,
        "due_time": due_time,
        "duration_minutes": duration_min,
        "done": False,
        "subtasks": subtasks,
        "created_at": now_iso,
        "updated_at": now_iso,
        "synced": False
    }

    todos.append(new_task)
    save_local_todos(todos)

    try:
        runtime.window.PyTodoBridge.playSound("add")
    except Exception:
        pass
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass

    meta = []
    if due_date_override and due_date_override != today_date:
        meta.append(f"Date: {C_CYAN}{due_date_override}{C_RESET}")
    if due_time:
        meta.append(f"Due: {C_YELLOW}{due_time}{C_RESET}")
    if duration_min:
        meta.append(f"Est: {C_CYAN}{duration_min}m{C_RESET}")
    meta_str = f" ({', '.join(meta)})" if meta else ""

    lines = [f"{C_GREEN}[+] Task added:{C_RESET} [{C_CYAN}{task_id}{C_RESET}] {title}{meta_str}"]
    for idx, s in enumerate(subtasks):
        branch = "└─" if idx == len(subtasks) - 1 else "├─"
        s_meta = []
        if s.get("due_time"):
            s_meta.append(f"Due: {C_YELLOW}{s['due_time']}{C_RESET}")
        if s.get("duration_minutes"):
            s_meta.append(f"Est: {C_CYAN}{s['duration_minutes']}m{C_RESET}")
        s_meta_str = f" ({', '.join(s_meta)})" if s_meta else ""
        lines.append(f"  {C_GRAY}{branch}{C_RESET} [{C_CYAN}{s['id']}{C_RESET}] {s['title']}{s_meta_str}")

    return new_task, "\n".join(lines)


def cli_ls(args):
    """
    Syntax: ls (or heatmap / today)
    Displays active tasks with subtask hierarchy, visual heatmaps, and progress badges.
    """
    purge_expired_tasks()
    todos = get_local_todos()
    if not todos:
        return f"{C_GRAY}(No tasks for today. Type 'add <title>' to create one){C_RESET}"

    term_width = get_terminal_width()
    total_cnt = len(todos)
    done_cnt = sum(1 for t in todos if t.get("done"))
    pct = (done_cnt / total_cnt * 100.0) if total_cnt > 0 else 0.0

    now = get_local_now()
    sec_left = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
    h_left = max(0, sec_left // 3600)
    m_left = max(0, (sec_left % 3600) // 60)

    # 1-Line ASCII Progress Summary (responsively fitted to terminal width)
    if term_width < 45:
        bar_w = max(4, min(10, term_width - 18))
        filled = int((pct / 100.0) * bar_w)
        prog_bar = f"{C_GREEN}" + ("=" * filled) + ">" + ("." * max(0, bar_w - filled - 1)) + f"{C_RESET}"
        progress_summary = f"{C_DIM}[{prog_bar}] {pct:3.0f}% ({done_cnt}/{total_cnt}){C_RESET}"
    elif term_width < 68:
        bar_w = max(5, min(10, term_width - 26))
        filled = int((pct / 100.0) * bar_w)
        prog_bar = f"{C_GREEN}" + ("=" * filled) + ">" + ("." * max(0, bar_w - filled - 1)) + f"{C_RESET}"
        progress_summary = f"{C_DIM}[{prog_bar}] {pct:3.0f}% ({done_cnt}/{total_cnt}) | {h_left:02d}h{m_left:02d}m{C_RESET}"
    else:
        bar_w = max(8, min(22, term_width - 48))
        filled = int((pct / 100.0) * bar_w)
        prog_bar = f"{C_GREEN}" + ("=" * filled) + ">" + ("." * max(0, bar_w - filled - 1)) + f"{C_RESET}"
        progress_summary = f"{C_DIM}[{prog_bar}] {pct:3.0f}% ({done_cnt}/{total_cnt} Done) | {h_left:02d}h {m_left:02d}m to Midnight{C_RESET}"

    lines = [progress_summary]

    # Mode A: Compact Mobile Stream Mode (< 65 cols)
    if term_width < 65:
        separator_len = max(20, min(term_width, 60))
        lines.append(f"{C_GRAY}" + ("-" * separator_len) + f"{C_RESET}")

        for t in todos:
            status = f"{C_GREEN}[DONE]{C_RESET}" if t["done"] else f"{C_RED}[TODO]{C_RESET}"
            sync_st = f"{C_GREEN}✔{C_RESET}" if t.get("synced") else f"{C_YELLOW}*{C_RESET}"
            _, tag, color = get_deadline_info(t)
            badge_text = tag.strip()
            if term_width < 38 and len(badge_text) > 13:
                badge_text = badge_text[:12] + "…"
            badge = f"{color}{badge_text}{C_RESET}"

            subtasks = t.get("subtasks", [])
            sub_progress = ""
            if subtasks:
                sub_done_cnt = sum(1 for s in subtasks if s.get("done"))
                sub_progress = f" {C_DIM}[{sub_done_cnt}/{len(subtasks)}]{C_RESET}"

            dur_tag_raw = f" ({t['duration_minutes']}m)" if t.get("duration_minutes") else ""
            dur_tag = f" {C_DIM}({t['duration_minutes']}m){C_RESET}" if t.get("duration_minutes") else ""
            mark_pre, mark_suf = title_markers(t)

            prefix_w = get_visual_width(f"[{t['id']}] [TODO] ") + get_visual_width(mark_pre)
            suffix_w = get_visual_width(dur_tag_raw) + (get_visual_width(sub_progress) if sub_progress else 0) + get_visual_width(mark_suf)

            if term_width - prefix_w - suffix_w < 4 and dur_tag_raw:
                dur_tag = ""
                dur_tag_raw = ""
                suffix_w = (get_visual_width(sub_progress) if sub_progress else 0) + get_visual_width(mark_suf)

            avail_title = max(4, term_width - prefix_w - suffix_w)
            safe_title = truncate_visual(t['title'], avail_title)

            if t["done"]:
                title_display = f"{C_GRAY}\x1b[9m{safe_title}\x1b[29m\x1b[0m"
            else:
                title_display = f"{C_WHITE}{safe_title}{C_RESET}"

            # Stacked 2-line clean mobile item
            lines.append(f"{C_CYAN}[{t['id']}]{C_RESET} {status} {mark_pre}{title_display}{mark_suf}{dur_tag}{sub_progress}")

            due_sync_line = f"    {C_DIM}Due:{C_RESET} {badge}  {C_DIM}Sync:{C_RESET} {sync_st}"
            if get_visual_width(due_sync_line) > term_width:
                due_sync_line = f"    {C_DIM}Due:{C_RESET} {badge} {sync_st}"
                if get_visual_width(due_sync_line) > term_width:
                    avail_badge = max(4, term_width - 14)
                    badge_compact = f"{color}{truncate_visual(tag.strip(), avail_badge)}{C_RESET}"
                    due_sync_line = f"    {C_DIM}Due:{C_RESET} {badge_compact} {sync_st}"
            lines.append(due_sync_line)

            if subtasks:
                for idx, sub in enumerate(subtasks):
                    is_last = (idx == len(subtasks) - 1)
                    branch = "└── " if is_last else "├── "
                    sub_done = bool(sub.get("done"))
                    glyph = f"{C_GREEN}[✓]{C_RESET}" if sub_done else f"{C_AMBER}[○]{C_RESET}"
                    sub_id = f"{C_CYAN}{sub['id']}{C_RESET}"

                    sub_meta = []
                    if sub.get("due_time") and not sub_done:
                        _, s_tag, s_color = get_deadline_info(sub)
                        sub_meta.append(f"{s_color}{s_tag.strip()}{C_RESET}")
                    elif sub.get("due_time"):
                        sub_meta.append(f"{C_GRAY}({sub['due_time']}){C_RESET}")
                    if sub.get("duration_minutes"):
                        sub_meta.append(f"{C_DIM}{sub['duration_minutes']}m{C_RESET}")
                    sub_meta_str = f" ({', '.join(sub_meta)})" if sub_meta else ""

                    prefix_w = get_visual_width(f"    {branch}[✓] {sub['id']} ")
                    suffix_w = get_visual_width(sub_meta_str)
                    avail_title = max(4, term_width - prefix_w - suffix_w)

                    safe_title = truncate_visual(sub.get("title", ""), avail_title)
                    if sub_done:
                        styled_title = f"{C_GRAY}\x1b[9m{safe_title}\x1b[29m\x1b[0m"
                    else:
                        styled_title = f"{C_WHITE}{safe_title}{C_RESET}"
                    lines.append(f"    {C_GRAY}{branch}{C_RESET}{glyph} {sub_id} {styled_title}{sub_meta_str}")

        return "\n".join(lines)

    # Mode B: Standard Table Mode (>= 65 cols)
    separator_len = max(50, min(term_width, 160))
    lines.append(f"{C_BOLD}ID    STATUS   SYNC  DEADLINE / HEATMAP    TASK{C_RESET}")
    lines.append(f"{C_GRAY}" + ("-" * separator_len) + f"{C_RESET}")

    for t in todos:
        status = f"{C_GREEN}[DONE]{C_RESET}" if t["done"] else f"{C_RED}[TODO]{C_RESET}"
        sync_st = f"{C_GREEN}✔{C_RESET}" if t.get("synced") else f"{C_YELLOW}*{C_RESET}"

        _, tag, color = get_deadline_info(t)
        badge = f"{color}{pad_string(tag, 21)}{C_RESET}"

        subtasks = t.get("subtasks", [])
        sub_progress = ""
        if subtasks:
            done_cnt = sum(1 for s in subtasks if s.get("done"))
            if term_width < 80:
                sub_progress = f" {C_DIM}[{done_cnt}/{len(subtasks)}]{C_RESET}"
            else:
                sub_progress = f" {C_DIM}[{done_cnt}/{len(subtasks)} done]{C_RESET}"

        dur_tag = f" {C_DIM}({t['duration_minutes']}m){C_RESET}" if t.get("duration_minutes") else ""
        mark_pre, mark_suf = title_markers(t)

        # Truncate parent title in Mode B to prevent wrapping across rows
        prefix_len = 43 + get_visual_width(mark_pre)  # ID (6) + STATUS (6) + "   " (3) + SYNC (1) + "     " (5) + badge (21) + " " (1)
        suffix_w = get_visual_width(f"{mark_suf}{dur_tag}{sub_progress}")
        if term_width - prefix_len - suffix_w < 6 and dur_tag:
            dur_tag = ""
            suffix_w = get_visual_width(f"{mark_suf}{sub_progress}")

        avail_title = max(4, term_width - prefix_len - suffix_w)
        safe_title = truncate_visual(t['title'], avail_title)

        if t["done"]:
            title_display = f"{C_GRAY}\x1b[9m{safe_title}\x1b[29m\x1b[0m"
        else:
            title_display = f"{C_WHITE}{safe_title}{C_RESET}"

        lines.append(f"{C_CYAN}{t['id']:<6}{C_RESET}{status}   {sync_st}     {badge} {mark_pre}{title_display}{mark_suf}{dur_tag}{sub_progress}")

        # Option C: Nested Subtask Hierarchy aligned inside the TASK column
        if subtasks:
            if term_width >= 100:
                indent = " " * 49
            else:
                indent = " " * 43

            for idx, sub in enumerate(subtasks):
                is_last = (idx == len(subtasks) - 1)
                branch = "└── " if is_last else "├── "
                sub_done = bool(sub.get("done"))

                glyph = f"{C_GREEN}[✓]{C_RESET}" if sub_done else f"{C_AMBER}[○]{C_RESET}"
                sub_id = f"{C_CYAN}{sub['id']:<4}{C_RESET}"

                sub_meta = []
                if sub.get("due_time") and not sub_done:
                    _, s_tag, s_color = get_deadline_info(sub)
                    sub_meta.append(f"{s_color}{s_tag.strip()}{C_RESET}")
                elif sub.get("due_time"):
                    sub_meta.append(f"{C_GRAY}({sub['due_time']}){C_RESET}")
                if sub.get("duration_minutes"):
                    sub_meta.append(f"{C_DIM}{sub['duration_minutes']}m{C_RESET}")
                sub_meta_str = f" ({', '.join(sub_meta)})" if sub_meta else ""

                prefix_w = get_visual_width(f"{indent}{branch}[✓] {sub['id']:<4} ")
                suffix_w = get_visual_width(sub_meta_str)
                avail_title = max(4, term_width - prefix_w - suffix_w)

                raw_title = sub.get("title", "")
                safe_sub_title = truncate_visual(raw_title, avail_title)
                if sub_done:
                    styled_title = f"{C_GRAY}\x1b[9m{safe_sub_title}\x1b[29m\x1b[0m"
                else:
                    styled_title = f"{C_WHITE}{safe_sub_title}{C_RESET}"

                lines.append(f"{indent}{C_GRAY}{branch}{C_RESET}{glyph} {sub_id} {styled_title}{sub_meta_str}")

    return "\n".join(lines)


def cli_done(args):
    """
    Syntax: done <id> (e.g. done 1, done 1.1, done 1 1, or multi-target: done 1.1 1.2)
    Marks task(s) or subtask(s) completed. Cascades completion.
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Example: done 1 or done 1.1 or done 1 1{C_RESET}"

    todos = get_local_todos()
    now_iso = datetime.now(timezone.utc).isoformat()

    # Handle space notation: done 1 1 -> done 1.1
    targets = []
    i = 0
    while i < len(args):
        a = args[i].strip()
        if i + 1 < len(args) and a.isdigit() and args[i+1].strip().isdigit() and "." not in a:
            targets.append(f"{a}.{args[i+1].strip()}")
            i += 2
        else:
            targets.append(a)
            i += 1

    results = []
    sound_to_play = None

    for target_id in targets:
        # Case A: Subtask completion
        if "." in target_id:
            parent_id, sub_idx_str = target_id.split(".", 1)
            found = False
            for t in todos:
                if t["id"] == parent_id or t.get("uuid") == parent_id:
                    subtasks = t.get("subtasks", [])
                    for sub in subtasks:
                        if sub["id"] == target_id or sub["id"] == f"{parent_id}.{sub_idx_str}":
                            sub["done"] = True
                            sub["updated_at"] = now_iso
                            t["updated_at"] = now_iso
                            t["synced"] = False

                            # If all subtasks under parent are done, mark parent done as well
                            if all(s.get("done") for s in subtasks):
                                t["done"] = True
                                sound_to_play = "done"
                            elif not sound_to_play:
                                sound_to_play = "subtask"

                            results.append(f"{C_GREEN}[✔] Subtask completed:{C_RESET} [{C_CYAN}{target_id}{C_RESET}] {sub['title']}")
                            found = True
                            break
                if found:
                    break
            if not found:
                results.append(f"{C_RED}Error: Subtask '{target_id}' not found.{C_RESET}")
        else:
            # Case B: Parent task completion
            found = False
            for t in todos:
                if t["id"] == target_id or t.get("uuid") == target_id:
                    t["done"] = True
                    t["updated_at"] = now_iso
                    t["synced"] = False
                    # Cascade completion to all child subtasks
                    for sub in t.get("subtasks", []):
                        sub["done"] = True
                        sub["updated_at"] = now_iso
                    sound_to_play = "done"
                    results.append(f"{C_GREEN}[✔] Task completed:{C_RESET} [{C_CYAN}{target_id}{C_RESET}] {t['title']}")
                    found = True
                    break
            if not found:
                results.append(f"{C_RED}Error: Task ID '{target_id}' not found.{C_RESET}")

    missing = [r for r in results if "not found." in r]
    if missing:
        results.append(open_ids_hint(todos, subtasks=all("Subtask" in r for r in missing)).strip())

    save_local_todos(todos)
    try:
        total_cnt = len(todos)
        done_cnt = sum(1 for t in todos if t.get("done"))
        if sound_to_play and total_cnt > 0 and done_cnt == total_cnt:
            sound_to_play = "celebration"

        if sound_to_play:
            runtime.window.PyTodoBridge.playSound(sound_to_play)
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass

    return "\n".join(results)


def cli_undone(args):
    """
    Syntax: undone <id> (e.g. undone 1, undone 1.1, undone 1 1)
    Reverts a completed task or subtask to incomplete [TODO].
    If a subtask is marked incomplete, its parent is also reverted to incomplete.
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Example: undone 1 or undone 1.1{C_RESET}"

    todos = get_local_todos()
    now_iso = datetime.now(timezone.utc).isoformat()

    # Handle space notation: undone 1 1 -> undone 1.1
    if len(args) >= 2 and args[0].isdigit() and args[1].isdigit() and "." not in args[0]:
        target_id = f"{args[0]}.{args[1]}"
    else:
        target_id = args[0].strip()

    # Case A: Revert Subtask
    if "." in target_id:
        parent_id, sub_idx_str = target_id.split(".", 1)
        for t in todos:
            if t["id"] == parent_id or t.get("uuid") == parent_id:
                subtasks = t.get("subtasks", [])
                for sub in subtasks:
                    if sub["id"] == target_id or sub["id"] == f"{parent_id}.{sub_idx_str}":
                        sub["done"] = False
                        sub["updated_at"] = now_iso
                        # Parent must revert to incomplete if any subtask is incomplete
                        t["done"] = False
                        t["updated_at"] = now_iso
                        t["synced"] = False
                        save_local_todos(todos)
                        try:
                            runtime.window.PyTodoBridge.playSound("undone")
                        except Exception:
                            pass
                        try:
                            runtime.window.PyTodoBridge.triggerBackgroundSync()
                        except Exception:
                            pass
                        return f"{C_YELLOW}[○] Subtask reverted to incomplete:{C_RESET} [{C_CYAN}{target_id}{C_RESET}] {sub['title']}"
        return f"{C_RED}Error: Subtask '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"

    # Case B: Revert Parent Task
    for t in todos:
        if t["id"] == target_id or t.get("uuid") == target_id:
            t["done"] = False
            t["updated_at"] = now_iso
            t["synced"] = False
            for sub in t.get("subtasks", []):
                sub["done"] = False
                sub["updated_at"] = now_iso
            save_local_todos(todos)
            try:
                runtime.window.PyTodoBridge.playSound("undone")
            except Exception:
                pass
            try:
                runtime.window.PyTodoBridge.triggerBackgroundSync()
            except Exception:
                pass
            return f"{C_YELLOW}[○] Task reverted to incomplete:{C_RESET} [{C_CYAN}{target_id}{C_RESET}] {t['title']}"

    return f"{C_RED}Error: Task ID '{target_id}' not found.{C_RESET}{open_ids_hint(todos)}"


def cli_edit(args):
    """
    Syntax: edit <id> [options]
    Options:
      --title <new title> (or simply write the title without --title)
      --due <time or date> (e.g. 18:00, 6pm, 6:00 pm, tomorrow, 2026-09-19)
      --date <date> (e.g. 2026-09-19, tomorrow, today)
      --duration <minutes> (e.g. 45m, 1h, or plain number 45)
      --clear-due / --clear-date
      --clear-duration
      --add-sub <subtask_title>
      --rm-sub <subtask_id_or_number>
    Also supports editing subtasks directly: edit 1.1 <new title>
    """
    if not args:
        return f"{C_RED}Error: Task ID required. Usage: edit <id> [options]{C_RESET}"

    # Handle space notation for subtask IDs: edit 1 1 ... -> target '1.1'
    if len(args) >= 2 and args[0].isdigit() and args[1].isdigit() and "." not in args[0]:
        target_id = f"{args[0]}.{args[1]}"
        rem = args[2:]
    else:
        target_id = args[0].strip()
        rem = args[1:]

    todos = get_local_todos()
    is_subtask = "." in target_id
    parent_task = None
    target_sub = None
    target_task = None

    if is_subtask:
        parent_id, _ = target_id.split(".", 1)
        for t in todos:
            if t["id"] == parent_id or t.get("uuid") == parent_id:
                parent_task = t
                for s in t.get("subtasks", []):
                    if s["id"] == target_id:
                        target_sub = s
                        break
                break
        if not parent_task:
            return f"{C_RED}Error: Parent task '{parent_id}' not found.{C_RESET}{open_ids_hint(todos)}"
        if not target_sub:
            return f"{C_RED}Error: Subtask '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"
    else:
        for t in todos:
            if t["id"] == target_id or t.get("uuid") == target_id:
                target_task = t
                break
        if not target_task:
            return f"{C_RED}Error: Task ID '{target_id}' not found.{C_RESET}{open_ids_hint(todos)}"

    if not rem:
        return f"{C_YELLOW}No changes specified for '{target_id}'. Usage: edit {target_id} [new title] [--due HH:MM] [--duration Xm]{C_RESET}"

    # Helper to recognize flags strictly by dash prefix
    def is_flag_token(tok):
        return tok.startswith("-")

    parsed_actions = {}
    i = 0

    # If rem starts with non-flag words, capture them as the title!
    if not is_flag_token(rem[0]):
        title_tokens = []
        while i < len(rem) and not is_flag_token(rem[i]):
            title_tokens.append(rem[i])
            i += 1
        parsed_actions["title"] = " ".join(title_tokens)

    while i < len(rem):
        tok = rem[i].lower()
        if tok in ("--title", "-title", "-t"):
            vals = []
            i += 1
            while i < len(rem) and not is_flag_token(rem[i]):
                vals.append(rem[i])
                i += 1
            if vals:
                parsed_actions["title"] = " ".join(vals)
        elif tok in ("--due", "-due", "--time", "-time", "--date", "-date", "--due-date", "-due-date"):
            vals = []
            i += 1
            while i < len(rem) and not is_flag_token(rem[i]):
                vals.append(rem[i])
                i += 1
            if vals:
                parsed_actions["due_raw"] = " ".join(vals)
        elif tok in ("--duration", "-duration", "--dur", "-dur", "-d"):
            vals = []
            i += 1
            while i < len(rem) and not is_flag_token(rem[i]):
                vals.append(rem[i])
                i += 1
            if vals:
                parsed_actions["duration_raw"] = " ".join(vals)
        elif tok in ("--clear-due", "-clear-due", "--clear-date", "-clear-date"):
            parsed_actions["clear_due"] = True
            i += 1
        elif tok in ("--clear-duration", "-clear-duration", "--clear-dur", "-clear-dur"):
            parsed_actions["clear_duration"] = True
            i += 1
        elif tok in ("--add-sub", "-add-sub", "--sub", "-s", "--subtask", "-subtask"):
            vals = []
            i += 1
            while i < len(rem) and not is_flag_token(rem[i]):
                vals.append(rem[i])
                i += 1
            if vals:
                parsed_actions["add_sub"] = " ".join(vals)
        elif tok in ("--rm-sub", "-rm-sub", "--del-sub", "-del-sub"):
            if i + 1 < len(rem):
                parsed_actions["rm_sub"] = rem[i + 1].strip()
                i += 2
            else:
                i += 1
        else:
            i += 1

    if not parsed_actions:
        return f"{C_YELLOW}No changes specified. Use --title, --due, --duration, --add-sub, or --rm-sub.{C_RESET}"

    now_iso = datetime.now(timezone.utc).isoformat()
    changes = []

    # Case A: Editing a subtask
    if is_subtask:
        if "title" in parsed_actions:
            new_title = sanitize_text(parsed_actions["title"])
            if new_title:
                target_sub["title"] = new_title
                changes.append(f"title -> '{new_title}'")
        target_sub["updated_at"] = now_iso
        parent_task["updated_at"] = now_iso
        parent_task["synced"] = False
        save_local_todos(todos)
        try:
            runtime.window.PyTodoBridge.triggerBackgroundSync()
        except Exception:
            pass
        return f"{C_GREEN}[✔] Subtask '{target_id}' updated:{C_RESET} {', '.join(changes)}"

    # Case B: Editing a main task
    if "title" in parsed_actions:
        new_title = sanitize_text(parsed_actions["title"])
        if new_title:
            target_task["title"] = new_title
            changes.append(f"title -> '{new_title}'")

    if "due_raw" in parsed_actions:
        due_val = parsed_actions["due_raw"]
        new_date, new_time = parse_due_input(due_val)
        if not new_date and not new_time:
            return f"{C_RED}Error: Invalid due format '{due_val}'. Use 18:00, 6pm, tomorrow, or 2026-09-19.{C_RESET}"
        if new_date:
            target_task["task_date"] = new_date
            changes.append(f"date -> {new_date}")
        if new_time:
            target_task["due_time"] = new_time
            changes.append(f"due -> {new_time}")

    if parsed_actions.get("clear_due"):
        target_task["due_time"] = None
        changes.append("due cleared")

    if "duration_raw" in parsed_actions:
        dur_val = parsed_actions["duration_raw"]
        dur = parse_duration(dur_val)
        if not dur:
            return f"{C_RED}Error: Invalid duration '{dur_val}'. Use 30, 45m, 1h, or 1h30m.{C_RESET}"
        target_task["duration_minutes"] = dur
        changes.append(f"duration -> {dur}m")

    if parsed_actions.get("clear_duration"):
        target_task["duration_minutes"] = None
        changes.append("duration cleared")

    if "add_sub" in parsed_actions:
        sub_title = sanitize_text(parsed_actions["add_sub"])
        if sub_title:
            subtasks = target_task.setdefault("subtasks", [])
            existing_sub_indices = []
            for s in subtasks:
                if isinstance(s, dict) and "." in str(s.get("id", "")):
                    try:
                        existing_sub_indices.append(int(str(s["id"]).split(".", 1)[1]))
                    except ValueError:
                        pass
            next_sub_num = max(existing_sub_indices, default=0) + 1
            sub_id = f"{target_task['id']}.{next_sub_num}"
            nlp_sub = parse_natural_task(sub_title, now=get_local_now())
            subtasks.append({
                "id": sub_id,
                "uuid": str(uuid.uuid4()),
                "title": nlp_sub["title"],
                "due_time": nlp_sub["due_time"],
                "duration_minutes": nlp_sub["duration_minutes"],
                "done": False,
                "created_at": now_iso,
                "updated_at": now_iso
            })
            if target_task.get("done", False):
                target_task["done"] = False
                changes.append("reopened task (new incomplete subtask)")
            s_meta = []
            if nlp_sub.get("due_time"):
                s_meta.append(f"Due: {nlp_sub['due_time']}")
            if nlp_sub.get("duration_minutes"):
                s_meta.append(f"Est: {nlp_sub['duration_minutes']}m")
            s_meta_str = f" ({', '.join(s_meta)})" if s_meta else ""
            changes.append(f"added subtask [{sub_id}]{s_meta_str}")

    if "rm_sub" in parsed_actions:
        target_sub_id = parsed_actions["rm_sub"]
        subtasks = target_task.get("subtasks", [])
        idx_to_remove = None
        for idx, s in enumerate(subtasks):
            if s.get("id") == target_sub_id or str(idx + 1) == target_sub_id or f"{target_task['id']}.{idx + 1}" == target_sub_id:
                idx_to_remove = idx
                break
        if idx_to_remove is not None:
            removed = subtasks.pop(idx_to_remove)
            # Stable Monotonic IDs: do NOT renumber remaining subtasks
            if len(subtasks) > 0 and all(s.get("done") for s in subtasks if isinstance(s, dict)):
                target_task["done"] = True
                changes.append("marked task complete (all remaining subtasks done)")
            changes.append(f"removed subtask '{removed['title']}'")
        else:
            return f"{C_RED}Error: Subtask '{target_sub_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"

    if not changes:
        return f"{C_YELLOW}No changes applied.{C_RESET}"

    target_task["updated_at"] = now_iso
    target_task["synced"] = False
    save_local_todos(todos)

    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass

    return f"{C_GREEN}[✔] Task '{target_id}' updated:{C_RESET} {', '.join(changes)}"


def cli_subtask(args):
    """
    Syntax: subtask <id> <subtask_title> (or subtask add <id> <title> or add-sub)
    Convenience shortcut to append a subtask directly.
    """
    if len(args) >= 3 and args[0].lower() in ("add", "new"):
        task_id = args[1]
        sub_title = " ".join(args[2:])
    elif len(args) >= 2:
        task_id = args[0]
        sub_title = " ".join(args[1:])
    else:
        return f"{C_RED}Error: Usage: subtask <id> <subtask_title> (e.g. subtask 1 Review PR){C_RESET}"
    return cli_edit([task_id, "--add-sub", sub_title])


def rm_protected(todos, target_id):
    """The open task or subtask that 'rm <target_id>' would quietly give up on, or None."""
    target_id = str(target_id).strip()
    parent_id = target_id.split(".", 1)[0]
    for t in todos:
        if t["id"] == parent_id or t.get("uuid") == parent_id:
            if "." not in target_id:
                return t if needs_giveup(t, t.get("task_date")) else None
            for s in t.get("subtasks", []):
                if s.get("id") == target_id:
                    return s if needs_giveup(s, t.get("task_date")) else None
            return None
    return None


def giveup_hint(target_id: str, title: str) -> str:
    return (
        f"{C_YELLOW}[!] [{target_id}] {title} is still open, so deleting it would be giving up.{C_RESET}\n"
        f"{C_GRAY}Finish it with 'done {target_id}', or admit defeat with 'giveup {target_id}' "
        f"(logged in history; it counts as unfinished today).\n"
        f"Tasks you added in the last 5 minutes, finished tasks and tasks for later days can be deleted with rm.{C_RESET}"
    )


def cli_rm(args):
    """
    Syntax: rm <id> (or del / delete)
    Deletes a task or subtask by ID.
    Open tasks for today can only be deleted in the first 5 minutes (to fix a typo).
    After that, deleting one is giving up: rm asks you to type "I quit", or use 'giveup <id>'.
    """
    if not args:
        return f"{C_RED}Error: Task or subtask ID required. Usage: rm <id>{C_RESET}"
    target_id = args[0].strip()
    todos = get_local_todos()

    blocked = rm_protected(todos, target_id)
    if blocked is not None:
        return giveup_hint(target_id, blocked.get("title", ""))

    # Case A: Remove subtask
    if "." in target_id:
        parent_id, _ = target_id.split(".", 1)
        for t in todos:
            if t["id"] == parent_id or t.get("uuid") == parent_id:
                subtasks = t.get("subtasks", [])
                for idx, s in enumerate(subtasks):
                    if s["id"] == target_id:
                        removed = subtasks.pop(idx)
                        parent_was_done = bool(t.get("done"))
                        # Stable Monotonic IDs: do NOT renumber remaining subtasks
                        if len(subtasks) > 0 and all(item.get("done") for item in subtasks if isinstance(item, dict)):
                            t["done"] = True
                        t["updated_at"] = datetime.now(timezone.utc).isoformat()
                        t["synced"] = False
                        save_local_todos(todos)
                        save_undo_record({
                            "kind": "subtask",
                            "parent_id": t["id"],
                            "index": idx,
                            "item": removed,
                            "parent_was_done": parent_was_done,
                            "date": get_local_date_str(),
                        })
                        try:
                            runtime.window.PyTodoBridge.playSound("rm")
                        except Exception:
                            pass
                        try:
                            runtime.window.PyTodoBridge.triggerBackgroundSync()
                        except Exception:
                            pass
                        return f"{C_YELLOW}[-] Subtask removed:{C_RESET} [{target_id}] {removed['title']}{UNDO_HINT}"
        return f"{C_RED}Error: Subtask '{target_id}' not found.{C_RESET}{open_ids_hint(todos, subtasks=True)}"

    # Case B: Remove parent task
    for idx, t in enumerate(todos):
        if t["id"] == target_id or t.get("uuid") == target_id:
            removed = todos.pop(idx)
            t_uuid = removed.get("uuid") or str(removed.get("id"))
            add_tombstone(t_uuid)
            save_local_todos(todos)
            save_undo_record({
                "kind": "task",
                "index": idx,
                "item": removed,
                "date": get_local_date_str(),
            })
            try:
                runtime.window.PyTodoBridge.playSound("rm")
            except Exception:
                pass
            try:
                runtime.window.PyTodoBridge.triggerBackgroundSync()
            except Exception:
                pass
            return f"{C_YELLOW}[-] Task deleted:{C_RESET} [{target_id}] {removed['title']}{UNDO_HINT}"

    return f"{C_RED}Error: Task ID '{target_id}' not found.{C_RESET}{open_ids_hint(todos)}"


def cli_undo(args):
    """
    Syntax: undo
    Restores the task or subtask you deleted most recently with 'rm' (today only).
    """
    record = get_undo_record()
    if not record or not isinstance(record.get("item"), dict):
        return f"{C_GRAY}Nothing to undo. 'undo' restores the last task or subtask removed with 'rm'.{C_RESET}"
    if record.get("date") != get_local_date_str():
        clear_undo_record()
        return f"{C_GRAY}Nothing to undo: the last deletion was on a previous day.{C_RESET}"

    todos = get_local_todos()
    item = record["item"]
    now_iso = datetime.now(timezone.utc).isoformat()

    if record.get("kind") == "subtask":
        parent = next((t for t in todos if t["id"] == record.get("parent_id")), None)
        if parent is None:
            clear_undo_record()
            return f"{C_RED}Can't undo: the parent task [{record.get('parent_id')}] no longer exists.{C_RESET}"
        subtasks = parent.setdefault("subtasks", [])
        if any(s.get("id") == item.get("id") for s in subtasks):
            clear_undo_record()
            return f"{C_GRAY}Nothing to undo: subtask [{item.get('id')}] is already back.{C_RESET}"
        idx = max(0, min(int(record.get("index", len(subtasks))), len(subtasks)))
        subtasks.insert(idx, item)
        if not item.get("done"):
            parent["done"] = False
        elif record.get("parent_was_done") is not None:
            parent["done"] = bool(record["parent_was_done"])
        parent["updated_at"] = now_iso
        parent["synced"] = False
        label = f"Subtask restored:{C_RESET} [{item.get('id')}] {item.get('title', '')}"
    else:
        if any(t["id"] == item.get("id") for t in todos):
            clear_undo_record()
            return f"{C_GRAY}Nothing to undo: task [{item.get('id')}] is already back.{C_RESET}"
        t_uuid = str(item.get("uuid") or item.get("id"))
        save_tombstones([x for x in get_tombstones() if x != t_uuid])
        item["updated_at"] = now_iso
        item["synced"] = False
        idx = max(0, min(int(record.get("index", len(todos))), len(todos)))
        todos.insert(idx, item)
        label = f"Task restored:{C_RESET} [{item.get('id')}] {item.get('title', '')}"

    save_local_todos(todos)
    clear_undo_record()
    try:
        runtime.window.PyTodoBridge.triggerBackgroundSync()
    except Exception:
        pass
    return f"{C_GREEN}[↺] {label}"
