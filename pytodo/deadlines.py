"""Deadline badges and urgency colours shown next to tasks (the 'heatmap')."""

from datetime import datetime

from .ansi import C_B_BLINK_RED, C_B_YELLOW, C_GRAY, C_GREEN, C_INV_RED, C_ORANGE
from .clock import get_local_date_str, get_local_now


def get_deadline_info(task: dict):
    """
    Computes time remaining until deadline, human-readable tag, and ANSI color code.
    Visual Task Ageing Rules:
    - Untimed tasks inherit Midnight (23:59:59) and follow pure absolute countdown:
      * >3h to midnight: Clean calm dash '-' in C_GRAY
      * <=3h to midnight (10800s): [SOON: Xh Ym] in C_B_YELLOW
      * <=90m to midnight (5400s): [URGENT: Xh Ym] in C_ORANGE
      * <=45m to midnight (2700s): [CRITICAL: Xm LEFT] in C_B_BLINK_RED
      * <0s: [OVERDUE: Xm AGO] in C_INV_RED
    - Timed tasks (--due) follow dynamic progression with hard absolute ceilings:
      * CRITICAL is strictly capped at <= 45m remaining (never triggers with >45m left).
      * URGENT is strictly capped at <= 90m remaining.
      * For micro-tasks (total window <= 45m), percentage gates prevent instant critical alerts at creation.
      * Calm Green when plenty of time remains (>3h and <70%).
    """
    now = get_local_now()
    due_time_str = task.get("due_time")
    task_date_str = task.get("task_date") or get_local_date_str()

    if task.get("done"):
        return (999999, "DONE", C_GRAY)

    has_due = bool(due_time_str)

    try:
        ty, tm, td = map(int, task_date_str.split("-"))
        if has_due:
            dh, dm = map(int, due_time_str.split(":"))
            due_dt = datetime(ty, tm, td, dh, dm, 0)

            # Estimate total window for percentage calculation
            created_at_raw = task.get("created_at")
            if created_at_raw:
                try:
                    c_clean = str(created_at_raw).replace("Z", "+00:00")
                    c_dt = datetime.fromisoformat(c_clean.split("+")[0])
                    total_window_sec = max(60.0, (due_dt - c_dt).total_seconds())
                except Exception:
                    total_window_sec = max(60.0, (due_dt - datetime(ty, tm, td, 0, 0, 0)).total_seconds())
            else:
                total_window_sec = max(60.0, (due_dt - datetime(ty, tm, td, 0, 0, 0)).total_seconds())

            diff_sec = int((due_dt - now).total_seconds())
            elapsed_sec = max(0.0, total_window_sec - diff_sec)
            pct_to_due = min(1.0, max(0.0, elapsed_sec / total_window_sec))
        else:
            due_dt = datetime(ty, tm, td, 23, 59, 59)
            diff_sec = int((due_dt - now).total_seconds())
            total_window_sec = 86400.0
            pct_to_due = 0.0

    except Exception:
        diff_sec = 86400
        has_due = False
        pct_to_due = 0.0
        total_window_sec = 86400.0

    # 1. Overdue: < 0s
    if diff_sec < 0:
        overdue_min = max(1, abs(diff_sec) // 60)
        return (diff_sec, f"[OVERDUE: {overdue_min}m AGO]", C_INV_RED)

    # -------------------------------------------------------------
    # Case A: Untimed Tasks (Inherit Midnight Wipe)
    # Pure absolute countdown to midnight — no artificial percentage penalty!
    # -------------------------------------------------------------
    if not has_due:
        if diff_sec <= 2700:  # <= 45m
            rem_m = max(0, diff_sec // 60)
            return (diff_sec, f"[CRITICAL: {rem_m}m LEFT]", C_B_BLINK_RED)

        if diff_sec <= 5400:  # <= 90m (1h 30m)
            rem_h = diff_sec // 3600
            rem_m = (diff_sec % 3600) // 60
            tag = f"[URGENT: {rem_h}h {rem_m}m]" if rem_h > 0 else f"[URGENT: {rem_m}m]"
            return (diff_sec, tag, C_ORANGE)

        if diff_sec <= 10800:  # <= 3h
            rem_h = diff_sec // 3600
            rem_m = (diff_sec % 3600) // 60
            tag = f"[SOON: {rem_h}h {rem_m}m]" if rem_h > 0 else f"[SOON: {rem_m}m]"
            return (diff_sec, tag, C_B_YELLOW)

        # Untimed task during calm daytime hours (>3h to midnight)
        return (diff_sec, "-", C_GRAY)

    # -------------------------------------------------------------
    # Case B: Timed Tasks (--due specified)
    # Dynamic percentage progression with HARD absolute ceilings
    # -------------------------------------------------------------
    # Hard Ceiling: CRITICAL is strictly restricted to <= 45m remaining.
    # For micro-tasks (total window <= 45m), requires >= 90% elapsed or <= 10m remaining.
    # For macro-tasks (total window > 45m), triggers if <= 30m OR (diff_sec <= 45m and pct >= 0.90).
    is_critical = False
    if diff_sec <= 2700:  # Must be within 45 minutes
        if total_window_sec <= 2700:
            is_critical = (pct_to_due >= 0.90 or diff_sec <= 300)
        else:
            is_critical = (diff_sec <= 1800 or pct_to_due >= 0.90)

    if is_critical:
        rem_m = max(0, diff_sec // 60)
        return (diff_sec, f"[CRITICAL: {rem_m}m LEFT]", C_B_BLINK_RED)

    # Hard Ceiling: URGENT is strictly restricted to <= 90m remaining.
    is_urgent = False
    if diff_sec <= 5400:  # Must be within 90 minutes
        if total_window_sec <= 5400:
            is_urgent = (pct_to_due >= 0.75 or diff_sec <= 900)
        else:
            is_urgent = (diff_sec <= 3600 or pct_to_due >= 0.85)

    if is_urgent:
        rem_h = diff_sec // 3600
        rem_m = (diff_sec % 3600) // 60
        tag = f"[URGENT: {rem_h}h {rem_m}m]" if rem_h > 0 else f"[URGENT: {rem_m}m]"
        return (diff_sec, tag, C_ORANGE)

    # Warning Bright Yellow: <= 3h remaining OR >= 70% to due time
    if diff_sec <= 10800 or pct_to_due >= 0.70:
        rem_h = diff_sec // 3600
        rem_m = (diff_sec % 3600) // 60
        tag = f"[SOON: {rem_h}h {rem_m}m]" if rem_h > 0 else f"[SOON: {rem_m}m]"
        return (diff_sec, tag, C_B_YELLOW)

    # Calm Green: > 3h and < 70%
    rem_h = diff_sec // 3600
    tag = f"({task['due_time']} | {rem_h}h left)" if rem_h <= 5 else f"({task['due_time']})"
    return (diff_sec, tag, C_GREEN)
