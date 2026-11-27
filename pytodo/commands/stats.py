"""'stats' and 'retro': a completion heatmap, tasks per day, estimate accuracy and a weekly review."""

from datetime import datetime, timedelta

from ..ansi import C_BOLD, C_B_GREEN, C_CYAN, C_DIM, C_GRAY, C_GREEN, C_RED, C_RESET, C_YELLOW
from ..text import get_terminal_width
from ..clock import get_local_date_str, get_local_now
from ..storage import (
    MAX_TOKENS,
    enforce_day_rollover,
    get_daily_log,
    get_history_todos,
    get_local_todos,
    get_streak_data,
    summarize_day,
)

DAY_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _fmt_minutes(minutes) -> str:
    minutes = int(round(minutes or 0))
    h, m = divmod(minutes, 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


def _today_dt():
    try:
        return datetime.strptime(get_local_date_str(), "%Y-%m-%d").date()
    except ValueError:
        return get_local_now().date()


def today_record() -> dict:
    """Today's numbers so far (the day isn't over, so they can still change)."""
    today = get_local_date_str()
    tasks = [t for t in get_local_todos() if (t.get("task_date") or today) == today]
    gave_up = [h for h in get_history_todos().get(today, []) if isinstance(h, dict) and h.get("gave_up")]
    rec = summarize_day(tasks, gave_up)
    rec["frozen"] = today in (get_streak_data().get("frozen_dates") or [])
    return rec


def day_records(days: int) -> list:
    """[(date, record or None)] for the last `days` days, oldest first, today last (live)."""
    enforce_day_rollover()
    today = _today_dt()
    daily = get_daily_log()
    legacy = get_streak_data().get("history_log") or {}
    out = []
    for i in range(days - 1, 0, -1):
        d = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        rec = daily.get(d)
        if not isinstance(rec, dict) and isinstance(legacy.get(d), dict):
            old = legacy[d]  # days logged before v2.8 only have done/total
            rec = {"total": old.get("total", 0), "done": old.get("done", 0), "gave_up": old.get("gave_up", 0),
                   "frozen": bool(old.get("frozen")), "rescued": bool(old.get("rescued"))}
        out.append((d, rec if isinstance(rec, dict) else None))
    out.append((today.strftime("%Y-%m-%d"), today_record()))
    return out


def _cell(rec, is_today: bool) -> str:
    total = (rec or {}).get("total") or 0
    if not total:
        glyph, color = "·", (C_CYAN if (rec or {}).get("frozen") else C_GRAY)
    else:
        pct = (rec.get("done") or 0) / total
        if pct >= 1:
            glyph, color = "█", C_B_GREEN
        elif pct >= 0.8:
            glyph, color = "▓", C_GREEN
        elif pct >= 0.5:
            glyph, color = "▒", C_YELLOW
        else:
            glyph, color = "░", C_RED
        if (rec.get("frozen") or rec.get("rescued")) and pct < 1:
            color = C_CYAN
    style = "\x1b[1;4m" if is_today else ""
    return f"{color}{style}{glyph}{C_RESET}"


def heatmap_lines(records) -> list:
    """Weekday rows (Mon-Sun) by week columns, like a contribution graph."""
    start = datetime.strptime(records[0][0], "%Y-%m-%d").date()
    end = datetime.strptime(records[-1][0], "%Y-%m-%d").date()
    first_monday = start - timedelta(days=start.weekday())
    weeks = (end - first_monday).days // 7 + 1
    by_date = dict(records)
    lines = []
    for wd in range(7):
        cells = []
        for w in range(weeks):
            d = first_monday + timedelta(days=w * 7 + wd)
            if d < start or d > end:
                cells.append(" ")
            else:
                cells.append(_cell(by_date.get(d.strftime("%Y-%m-%d")), d == end))
        lines.append(f"  {C_DIM}{DAY_LABELS[wd]}{C_RESET} " + " ".join(cells))
    scale = (f"  {C_GRAY}·{C_RESET} none  {C_RED}░{C_RESET} <50%  {C_YELLOW}▒{C_RESET} 50-79%  "
             f"{C_GREEN}▓{C_RESET} 80-99%  {C_B_GREEN}█{C_RESET} 100%")
    extra = f"{C_CYAN}cyan{C_RESET} = frozen/rescued, {C_DIM}underlined = today{C_RESET}"
    if get_terminal_width() >= 84:
        lines.append(f"{scale}  {extra}")
    else:
        lines += [scale, f"  {extra}"]
    return lines


def totals(records) -> dict:
    days = [(d, r) for d, r in records if r and r.get("total")]
    s = {
        "planned_days": len(days),
        "total": sum(r["total"] for _, r in days),
        "done": sum(r.get("done", 0) for _, r in days),
        "gave_up": sum(r.get("gave_up", 0) for _, r in days),
        "perfect": sum(1 for _, r in days if r.get("done", 0) >= r["total"]),
        "planned_min": sum(r.get("planned_min", 0) for _, r in days),
        "actual_min": sum(r.get("actual_min", 0) for _, r in days),
        "est_tasks": sum(r.get("est_tasks", 0) for _, r in days),
        "focus_min": sum(r.get("focus_min", 0) for _, r in days),
        "mit_total": sum(r.get("mit_total", 0) for _, r in days),
        "mit_done": sum(r.get("mit_done", 0) for _, r in days),
    }
    s["best"] = max(days, key=lambda x: (x[1].get("done", 0), x[0]), default=None)
    return s


def _estimate_line(s) -> str:
    if not s["est_tasks"] or not s["planned_min"]:
        return f"{C_GRAY}no data yet (finish a task that has an estimate after timing it with 'focus'){C_RESET}"
    ratio = s["actual_min"] / s["planned_min"]
    if ratio > 1.15:
        verdict = "tasks take longer than you plan"
    elif ratio < 0.85:
        verdict = "you finish faster than you plan"
    else:
        verdict = "your estimates are about right"
    return (f"planned {_fmt_minutes(s['planned_min'])} for {s['est_tasks']} timed task{'s' if s['est_tasks'] != 1 else ''}, "
            f"focused {_fmt_minutes(s['actual_min'])} ({round(ratio * 100)}% of plan): {verdict}")


def _streak_line() -> str:
    data = get_streak_data()
    cur = int(data.get("current_streak") or 0)
    best = int(data.get("highest_streak") or 0)
    tokens = int(data.get("tokens") or 0)
    return f"{cur} 🔥 (best {best}) · mercy tokens {tokens}/{MAX_TOKENS}"


def cli_stats(args):
    """
    Syntax: stats [days]   (default 30, e.g. stats 7, stats 90)
    A completion heatmap for the last 30 days, tasks done per day, how good your
    estimates are (compared with 'focus' time), give-ups and your streak.
    """
    days = 30
    if args:
        try:
            days = int(args[0])
        except ValueError:
            return f"{C_RED}Error: Number of days must be a number from 7 to 120, e.g. stats 30.{C_RESET}"
        if not 7 <= days <= 120:
            return f"{C_RED}Error: Number of days must be from 7 to 120.{C_RESET}"
    records = day_records(days)
    past = records[:-1]
    s = totals(past)
    today_rec = records[-1][1]
    lines = [f"{C_BOLD}=== PYTODO STATS: last {days} days ({records[0][0]} → {records[-1][0]}) ==={C_RESET}"]
    lines += heatmap_lines(records)
    lines.append("")
    if not s["planned_days"]:
        lines.append(f"{C_GRAY}No finished days logged yet. The heatmap fills in as each day ends at midnight.{C_RESET}")
    else:
        pct = round(100 * s["done"] / s["total"]) if s["total"] else 0
        best_d, best_r = s["best"]
        lines.append(f"{C_BOLD}Planned days:{C_RESET}  {s['planned_days']} of the last {len(past)} (today not counted yet)")
        lines.append(f"{C_BOLD}Completion:{C_RESET}    {pct}% · {s['done']} of {s['total']} tasks · {s['perfect']} perfect day{'s' if s['perfect'] != 1 else ''}")
        lines.append(f"{C_BOLD}Velocity:{C_RESET}      {s['done'] / s['planned_days']:.1f} tasks done per planned day "
                     f"(best: {best_r.get('done', 0)} on {best_d})")
        lines.append(f"{C_BOLD}Given up:{C_RESET}      {s['gave_up']}")
        lines.append(f"{C_BOLD}Estimates:{C_RESET}     {_estimate_line(s)}")
        if s["focus_min"]:
            lines.append(f"{C_BOLD}Focus time:{C_RESET}    {_fmt_minutes(s['focus_min'])} in focus sessions")
    lines.append(f"{C_BOLD}Streak:{C_RESET}        {_streak_line()}")
    if today_rec.get("total"):
        lines.append(f"{C_BOLD}Today so far:{C_RESET}  {today_rec['done']}/{today_rec['total']} done")
    return "\n".join(lines)


def _week(records):
    s = totals(records)
    s["pct"] = round(100 * s["done"] / s["total"]) if s["total"] else None
    return s


def _suggestion(this, recs) -> str:
    planned = [r for _, r in recs if r and r.get("total")]
    if not planned:
        return "Finish a few days and come back for your first retro."
    avg_total = sum(r["total"] for r in planned) / len(planned)
    avg_done = sum(r.get("done", 0) for r in planned) / len(planned)
    if this["pct"] is not None and this["pct"] < 60 and avg_total > 4:
        return (f"You planned {avg_total:.0f} tasks a day and finished {avg_done:.0f}. "
                f"Try a smaller list: config max.tasks {max(3, round(avg_done) + 1)}")
    if this["gave_up"] >= 3:
        return f"You gave up on {this['gave_up']} tasks. Split big ones into subtasks so they're easier to finish."
    if this["est_tasks"] and this["planned_min"]:
        ratio = this["actual_min"] / this["planned_min"]
        if ratio > 1.25:
            return f"Tasks took {round(ratio * 100)}% of your estimates. Pad your estimates by about {round(ratio * 100) - 100}%."
        if ratio < 0.75:
            return "You finish well under your estimates. You can plan a bit more into each day."
    if not this["mit_total"]:
        return "Try 'plan' each morning to pick your top 3."
    if this["pct"] is not None and this["pct"] >= 90:
        return "Strong week. Keep the streak going."
    return "Steady week. Pick your top 3 each morning with 'plan' and tackle ►1 first."


def cli_retro(args):
    """
    Syntax: retro
    Weekly review: the last 7 days (today so far included) against the week before:
    completion, perfect days, best and hardest day, top-3 results, estimates, give-ups.
    """
    records = day_records(14)
    this_recs, last_recs = records[7:], records[:7]
    this, last = _week(this_recs), _week(last_recs)
    lines = [f"{C_BOLD}=== WEEKLY RETRO: {this_recs[0][0]} → {this_recs[-1][0]} (today so far included) ==={C_RESET}"]
    if this["pct"] is None:
        lines.append(f"{C_GRAY}Nothing planned in the last 7 days yet.{C_RESET}")
    else:
        given = f" · {this['gave_up']} given up" if this["gave_up"] else ""
        lines.append(f"{C_BOLD}This week:{C_RESET}   {this['done']}/{this['total']} done ({this['pct']}%) · "
                     f"{this['perfect']} perfect day{'s' if this['perfect'] != 1 else ''}{given}")
        if last["pct"] is not None:
            diff = this["pct"] - last["pct"]
            trend = f"{C_GREEN}up {diff} points{C_RESET}" if diff > 0 else (f"{C_RED}down {-diff} points{C_RESET}" if diff < 0 else "no change")
            lines.append(f"{C_BOLD}Last week:{C_RESET}   {last['done']}/{last['total']} done ({last['pct']}%) → {trend}")
        planned = [(d, r) for d, r in this_recs if r and r.get("total")]
        if len(planned) >= 2:
            def score(x):
                return (x[1].get("done", 0) / x[1]["total"], x[1].get("done", 0))
            best, worst = max(planned, key=score), min(planned, key=score)
            name = lambda d: DAY_LABELS[datetime.strptime(d, "%Y-%m-%d").weekday()]
            lines.append(f"{C_BOLD}Best day:{C_RESET}    {name(best[0])} {best[0]} ({best[1].get('done', 0)}/{best[1]['total']})"
                         f" · hardest: {name(worst[0])} {worst[0]} ({worst[1].get('done', 0)}/{worst[1]['total']})")
        if this["mit_total"]:
            lines.append(f"{C_BOLD}Top 3:{C_RESET}       {this['mit_done']} of {this['mit_total']} MITs done "
                         f"({round(100 * this['mit_done'] / this['mit_total'])}%)")
        lines.append(f"{C_BOLD}Estimates:{C_RESET}   {_estimate_line(this)}")
    lines.append(f"{C_BOLD}Streak:{C_RESET}      {_streak_line()}")
    finished = this_recs[:-1]  # advice only from days that are over
    lines.append(f"{C_BOLD}Next week:{C_RESET}   {C_CYAN}{_suggestion(_week(finished), finished)}{C_RESET}")
    return "\n".join(lines)
