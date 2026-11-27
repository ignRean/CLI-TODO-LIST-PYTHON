"""The live dashboard (top / watch): its frames and the prompt statistics."""

import json

from .. import runtime
from ..ansi import (
    C_AMBER,
    C_BOLD,
    C_B_WHITE,
    C_CYAN,
    C_DIM,
    C_GRAY,
    C_GREEN,
    C_RED,
    C_RESET,
    C_WHITE,
    C_YELLOW,
)
from ..text import get_terminal_width, get_visual_width, pad_string, truncate_visual
from ..clock import get_local_date_str, get_local_now
from ..storage import get_local_todos, get_pairing_code, purge_expired_tasks
from ..deadlines import get_deadline_info


def cli_top(args):
    """
    Syntax: top [-full] (or watch [-full])
    Enters live HTOP dashboard monitor. Optional -full enables HTML5 browser fullscreen.
    """
    is_full = any(a.lower() in ("-full", "--full", "-f") for a in args)
    try:
        runtime.window.PyTodoBridge.enterDashboardMode(is_full)
        return ""
    except Exception:
        return "Live dashboard is launching..."


# 6. Bridge APIs for JavaScript (HTOP Frame, Prompt Stats, Autocomplete)
def get_dashboard_frame() -> str:
    """Renders a single frame of the live HTOP dashboard monitor."""
    purge_expired_tasks()
    todos = get_local_todos()
    now = get_local_now()

    # 1. Day Elapsed Progress Bar
    sec_today = now.hour * 3600 + now.minute * 60 + now.second
    day_pct = min(100.0, (sec_today / 86400.0) * 100.0)
    sec_left = 86400 - sec_today
    h_left = sec_left // 3600
    m_left = (sec_left % 3600) // 60
    s_left = sec_left % 60

    term_width = get_terminal_width()
    separator_len = max(20, min(term_width, 160))

    total_cnt = len(todos)
    done_cnt = sum(1 for t in todos if t.get("done"))
    task_pct = (done_cnt / total_cnt * 100.0) if total_cnt > 0 else 0.0

    if term_width >= 80:
        bar_width = min(30, max(10, term_width - 52))
        filled_day = int((day_pct / 100.0) * bar_width)
        day_bar = f"{C_YELLOW}" + ("=" * filled_day) + ">" + ("." * max(0, bar_width - filled_day - 1)) + f"{C_RESET}"
        filled_task = int((task_pct / 100.0) * bar_width)
        task_bar = f"{C_GREEN}" + ("=" * filled_task) + ">" + ("." * max(0, bar_width - filled_task - 1)) + f"{C_RESET}"
        day_line = f"Day Progress:  [{day_bar}] {day_pct:5.1f}% ({h_left:02d}h {m_left:02d}m {s_left:02d}s to Midnight)"
        task_line = f"Task Progress: [{task_bar}] {task_pct:5.1f}% ({done_cnt}/{total_cnt} tasks completed)"
    elif term_width >= 55:
        bar_width = max(8, min(20, term_width - 38))
        filled_day = int((day_pct / 100.0) * bar_width)
        day_bar = f"{C_YELLOW}" + ("=" * filled_day) + ">" + ("." * max(0, bar_width - filled_day - 1)) + f"{C_RESET}"
        filled_task = int((task_pct / 100.0) * bar_width)
        task_bar = f"{C_GREEN}" + ("=" * filled_task) + ">" + ("." * max(0, bar_width - filled_task - 1)) + f"{C_RESET}"
        day_line = f"Day:  [{day_bar}] {day_pct:4.0f}% ({h_left:02d}h{m_left:02d}m left)"
        task_line = f"Task: [{task_bar}] {task_pct:4.0f}% ({done_cnt}/{total_cnt} done)"
    else:
        bar_width = max(4, min(10, term_width - 24))
        filled_day = int((day_pct / 100.0) * bar_width)
        day_bar = f"{C_YELLOW}" + ("=" * filled_day) + ">" + ("." * max(0, bar_width - filled_day - 1)) + f"{C_RESET}"
        filled_task = int((task_pct / 100.0) * bar_width)
        task_bar = f"{C_GREEN}" + ("=" * filled_task) + ">" + ("." * max(0, bar_width - filled_task - 1)) + f"{C_RESET}"
        if term_width < 34:
            day_line = f"Day:  [{day_bar}] {day_pct:3.0f}%"
            task_line = f"Task: [{task_bar}] {task_pct:3.0f}%"
        else:
            day_line = f"Day:  [{day_bar}] {day_pct:3.0f}% ({h_left}h left)"
            task_line = f"Task: [{task_bar}] {task_pct:3.0f}% ({done_cnt}/{total_cnt})"

    title_hdr = f"{C_B_WHITE}=== PYTODO LIVE HTOP MONITOR ==={C_RESET}" if term_width >= 40 else f"{C_B_WHITE}=== PYTODO HTOP ==={C_RESET}"
    time_hdr = f"Local Time:    {now.strftime('%Y-%m-%d %H:%M:%S')}" if term_width >= 40 else f"Time: {now.strftime('%H:%M:%S')}"

    if term_width >= 80:
        table_hdr = f"{C_BOLD}ID    DUE IN / HEATMAP        STATUS    TASK{C_RESET}"
    elif term_width >= 60:
        table_hdr = f"{C_BOLD}ID    DUE / HEATMAP  STATUS  TASK{C_RESET}"
    else:
        table_hdr = f"{C_BOLD}ID   STATUS  TASK{C_RESET}"

    lines = [
        title_hdr,
        time_hdr,
        day_line,
        task_line,
        "",
        table_hdr,
        f"{C_GRAY}" + ("-" * separator_len) + f"{C_RESET}"
    ]

    if not todos:
        lines.append(f"{C_GRAY}(No tasks scheduled for today){C_RESET}")
    else:
        for t in todos:
            _, tag, color = get_deadline_info(t)
            st = f"{C_GREEN}[DONE]{C_RESET}" if t["done"] else f"{C_RED}[TODO]{C_RESET}"

            subtasks = t.get("subtasks", [])
            sub_progress = ""
            if subtasks:
                sub_done_cnt = sum(1 for s in subtasks if s.get("done"))
                if term_width < 85:
                    sub_progress = f" {C_DIM}[{sub_done_cnt}/{len(subtasks)}]{C_RESET}"
                else:
                    sub_progress = f" {C_DIM}[{sub_done_cnt}/{len(subtasks)} done]{C_RESET}"

            dur_tag = f" {C_DIM}({t['duration_minutes']}m){C_RESET}" if t.get("duration_minutes") else ""

            if term_width >= 80:
                badge = f"{color}{pad_string(tag, 22)}{C_RESET}"
                prefix_fmt = f"{C_CYAN}{t['id']:<4}{C_RESET}  {badge}  {st}   "
                prefix_w = 4 + 2 + 22 + 2 + 6 + 3
            elif term_width >= 60:
                badge = f"{color}{pad_string(tag, 12)}{C_RESET}"
                prefix_fmt = f"{C_CYAN}{t['id']:<4}{C_RESET}  {badge}  {st}  "
                prefix_w = 4 + 2 + 12 + 2 + 6 + 2
            else:
                prefix_fmt = f"{C_CYAN}{t['id']:<4}{C_RESET} {st}  "
                prefix_w = 4 + 1 + 6 + 2

            suffix_w = get_visual_width(dur_tag) + get_visual_width(sub_progress)
            if term_width - prefix_w - suffix_w < 4:
                dur_tag = ""
                suffix_w = get_visual_width(sub_progress)
                if term_width - prefix_w - suffix_w < 4:
                    sub_progress = ""
                    suffix_w = 0

            avail_title = max(2, term_width - prefix_w - suffix_w)
            safe_title = truncate_visual(t['title'], avail_title)
            if t["done"]:
                title = f"{C_GRAY}\x1b[9m{safe_title}\x1b[29m\x1b[0m"
            else:
                title = safe_title
            lines.append(f"{prefix_fmt}{title}{dur_tag}{sub_progress}")

            # Option C: Nested Subtask Hierarchy aligned inside TASK column for HTOP
            if subtasks:
                if term_width >= 95:
                    indent = " " * 44
                elif term_width >= 80:
                    indent = " " * 40
                elif term_width >= 60:
                    indent = " " * 30
                else:
                    indent = "    "

                for idx, sub in enumerate(subtasks):
                    is_last = (idx == len(subtasks) - 1)
                    branch = "└── " if is_last else "├── "
                    sub_done = bool(sub.get("done"))

                    glyph = f"{C_GREEN}[✓]{C_RESET}" if sub_done else f"{C_AMBER}[○]{C_RESET}"
                    sub_id = f"{C_CYAN}{sub['id']:<4}{C_RESET}"

                    prefix_w = get_visual_width(f"{indent}{branch}[✓] {sub['id']:<4} ")
                    avail_title = max(2, term_width - prefix_w)

                    raw_title = sub.get("title", "")
                    safe_title = truncate_visual(raw_title, avail_title)
                    if sub_done:
                        styled_title = f"{C_GRAY}\x1b[9m{safe_title}\x1b[29m\x1b[0m"
                    else:
                        styled_title = f"{C_WHITE}{safe_title}{C_RESET}"

                    lines.append(f"{indent}{C_GRAY}{branch}{C_RESET}{glyph} {sub_id} {styled_title}")

    lines.append("")
    if term_width >= 55:
        lines.append(f"{C_DIM}Press 'q' or 'Esc' to exit dashboard | Refreshing every 1s{C_RESET}")
    else:
        lines.append(f"{C_DIM}'q'/Esc: exit | 1s refresh{C_RESET}")
    return "\r\n".join(lines)


def get_prompt_stats() -> str:
    """Returns JSON payload with telemetry data for the live terminal prompt."""
    todos = get_local_todos()
    now = get_local_now()
    sec_left = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
    h = max(0, sec_left // 3600)
    m = max(0, (sec_left % 3600) // 60)
    s = max(0, sec_left % 60)

    done_cnt = sum(1 for t in todos if t.get("done"))
    total_cnt = len(todos)

    return json.dumps({
        "today_date": get_local_date_str(),
        "countdown_str": f"{h:02d}h {m:02d}m {s:02d}s",
        "done_count": done_cnt,
        "total_count": total_cnt,
        "pairing_code": get_pairing_code() or ""
    })
