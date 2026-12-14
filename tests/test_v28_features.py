"""
Tests for the v2.8.0 features: giveup and the rm guard, the open-task cap, mercy tokens
(freeze / mercy), routines, the plan wizard, notes and show, stats / retro, focus-time
tracking, reminders (notification schedule, calendar file, email commands), the new-day
notices, sync of the new task fields, and backups.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class Storage:
    def __init__(self):
        self.store = {}

    def getItem(self, key):
        return self.store.get(str(key))

    def setItem(self, key, value):
        self.store[str(key)] = str(value)

    def removeItem(self, key):
        self.store.pop(str(key), None)

    def clear(self):
        self.store.clear()


class Clock:
    """Local wall-clock time for the app (UTC offset 0, so local == UTC here)."""

    def __init__(self):
        self.local = datetime(2026, 11, 27, 9, 0, 0)

    def now(self):
        return int(self.local.replace(tzinfo=timezone.utc).timestamp() * 1000)

    def new(self):
        return types.SimpleNamespace(getTimezoneOffset=lambda: 0)


class Bridge:
    def __init__(self, clock):
        self.clock = clock
        self.sounds = []
        self.synced = 0
        self.answers = None      # list of scripted answers -> canAsk() is True
        self.prompts = []
        self.files = []
        self.focus_payload = None
        self.rpc_calls = []
        self.rpc_handler = None
        self.notify_state = "off"
        self.push_state = "no-key"      # js/push.js pushState()
        self.push_after_on = "no-key"   # what pushState() says after 'config notifications on'
        self.test_result = None         # testNotification() override ("queued", "limit")

    def getLocalISODate(self):
        return self.clock.local.strftime("%Y-%m-%d")

    def getTerminalCols(self):
        return 100

    def playSound(self, name):
        self.sounds.append(name)

    def triggerBackgroundSync(self):
        self.synced += 1

    def canAsk(self):
        return self.answers is not None

    async def askLine(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else None

    def downloadFile(self, name, content, mime):
        self.files.append((name, content, mime))

    def enterFocusMode(self, payload):
        self.focus_payload = json.loads(payload)

    async def supabaseRpc(self, fn, params_json):
        params = json.loads(params_json)
        self.rpc_calls.append((fn, params))
        data, err = self.rpc_handler(fn, params) if self.rpc_handler else (None, None)
        return json.dumps({"data": data, "error": err})

    def getNotifications(self):
        return self.notify_state

    async def setNotifications(self, value):
        self.notify_state = "on" if value == "on" else "off"
        self.push_state = self.push_after_on if self.notify_state == "on" else "off"
        return self.notify_state

    async def testNotification(self):
        if self.test_result:
            return self.test_result
        return "sent" if self.notify_state == "on" else "blocked"

    def getPushState(self):
        return self.push_state


clock = Clock()
window = types.SimpleNamespace(localStorage=Storage(), Date=clock, PyTodoBridge=Bridge(clock))
js_mock = types.ModuleType("js")
js_mock.window = window
js_mock.supabaseClient = None
sys.modules["js"] = js_mock

import main  # noqa: E402


def run(cmd):
    return main.sanitize_text(asyncio.run(main.handle_command(cmd)))


def todos():
    return main.get_local_todos()


def set_day(y, m, d, hour=9, minute=0):
    clock.local = datetime(y, m, d, hour, minute)


def age_task(task_id, hours=2):
    """Makes a task look like it was added a while ago (past rm's 5-minute grace period)."""
    items = todos()
    old = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    for t in items:
        if t["id"] == task_id.split(".")[0]:
            if "." in task_id:
                next(s for s in t["subtasks"] if s["id"] == task_id)["created_at"] = old
            else:
                t["created_at"] = old
    main.save_local_todos(items)


@pytest.fixture(autouse=True)
def fresh():
    main.window = window
    window.localStorage.clear()
    window.PyTodoBridge = Bridge(clock)
    set_day(2026, 11, 27, 9, 0)
    main.pop_notices()
    yield


def bridge():
    return window.PyTodoBridge


# --- rm guard & giveup ---

def test_rm_new_task_still_works_with_undo():
    run("add Typo task")
    assert "Task deleted" in run("rm 1")
    assert "Task restored" in run("undo")


def test_rm_old_open_task_is_blocked_and_points_to_giveup():
    run("add Hard thing")
    age_task("1")
    out = run("rm 1")
    assert "giving up" in out and "giveup 1" in out
    assert [t["title"] for t in todos()] == ["Hard thing"]


def test_rm_old_done_task_and_future_task_are_allowed():
    run("add Finished thing")
    run("add Later thing --due tomorrow")
    age_task("1")
    age_task("2")
    run("done 1")
    assert "Task deleted" in run("rm 1")
    assert "Task deleted" in run("rm 2")


def test_rm_old_open_subtask_is_blocked():
    run("add Parent -s One -s Two")
    age_task("1.2")
    assert "giveup 1.2" in run("rm 1.2")


def test_rm_asks_for_i_quit_when_someone_can_answer():
    run("add Hard thing")
    age_task("1")
    bridge().answers = ["no thanks"]
    assert "Kept [1]" in run("rm 1")
    assert len(todos()) == 1
    bridge().answers = ["I quit"]
    out = run("rm 1")
    assert "Gave up" in out
    assert todos() == []
    entry = main.get_history_todos()["2026-11-27"][0]
    assert entry["gave_up"] is True


def test_giveup_logs_task_with_reason_and_tombstone():
    run("add Write novel")
    t_uuid = todos()[0]["uuid"]
    out = run("giveup 1 not today")
    assert "Gave up: [1] Write novel" in out
    assert "revive H1" in out
    assert todos() == []
    assert t_uuid in main.get_tombstones()
    entry = main.get_history_todos()["2026-11-27"][0]
    assert entry["gave_up_reason"] == "not today"
    hist = run("history")
    assert "Today (2026-11-27)" in hist and "GAVE UP" in hist and "why: not today" in hist
    assert "fail" in bridge().sounds


def test_giveup_subtask_keeps_parent_and_logs_parent_title():
    run("add Launch -s Code -s Docs")
    out = run("giveup 1.2")
    assert "Gave up: [1.2] Docs" in out
    assert [s["id"] for s in todos()[0]["subtasks"]] == ["1.1"]
    entry = main.get_history_todos()["2026-11-27"][0]
    assert entry["parent_title"] == "Launch"


def test_giveup_refuses_done_and_future_tasks():
    run("add Done thing")
    run("done 1")
    assert "already done" in run("giveup 1")
    run("add Tomorrow thing --due tomorrow")
    assert "planned for 2026-11-28" in run("giveup 2")


def test_given_up_task_counts_as_unfinished_for_the_streak():
    data = main.get_streak_data()
    data.update(current_streak=4, highest_streak=4, last_evaluated_date="2026-11-26")
    main.save_streak_data(data)
    run("add A")
    run("add B")
    run("done 1")
    run("giveup 2")
    set_day(2026, 11, 28)
    out = run("ls")
    assert "streak reset (was 4)" in out
    data = main.get_streak_data()
    assert data["current_streak"] == 0
    assert data["last_reset"] == {"date": "2026-11-27", "streak_before": 4, "rescued": False}
    assert data["history_log"]["2026-11-27"]["gave_up"] == 1


def test_reviving_a_given_up_task_the_same_day_undoes_the_penalty():
    run("add A")
    run("giveup 1")
    assert "Resurrected" in run("revive H1")
    assert main.get_history_todos() == {}
    run(f"done {todos()[0]['id']}")
    set_day(2026, 11, 28)
    run("ls")
    assert main.get_streak_data()["current_streak"] == 1


# --- open-task cap ---

def test_cap_blocks_seventh_open_task_and_force_overrides():
    for i in range(6):
        assert "Task added" in run(f"add Task {i}")
    out = run("add One too many")
    assert "OVERCOMMITMENT BLOCKED" in out and "limit 6" in out
    assert len(todos()) == 6
    assert "Task added" in run("add One too many --force")
    assert todos()[-1]["title"] == "One too many"


def test_cap_counts_open_tasks_for_that_day_only():
    for i in range(6):
        run(f"add Task {i}")
    run("done 1")
    assert "Task added" in run("add Room again")
    assert "Task added" in run("add Tomorrow thing --due tomorrow")


def test_cap_config():
    assert "limit set to 2" in run("config max.tasks 2")
    run("add A")
    run("add B")
    assert "BLOCKED" in run("add C")
    assert "limit off" in run("config max.tasks off")
    assert "Task added" in run("add C")
    assert "= off" in run("config")
    assert "between 1 and 50" in run("config max.tasks 99")


def test_revive_respects_cap():
    run("add Old")
    run("giveup 1")
    run("config max.tasks 1")
    run("add Fills the slot")
    assert "BLOCKED" in run("revive H1")
    assert "Resurrected" in run("revive H1 --force")


# --- mercy tokens: earning, freeze, mercy ---

def _finish_day(day, done=True):
    set_day(2026, 11, day)
    run(f"add Day {day} task")
    if done:
        run(f"done {todos()[-1]['id']}")


def test_seven_perfect_days_earn_a_token_and_two_is_the_max():
    data = main.get_streak_data()
    data.update(current_streak=0, last_evaluated_date="2026-10-31", tokens=1)
    main.save_streak_data(data)
    for day in range(1, 8):
        _finish_day(day)
    set_day(2026, 11, 8)
    out = run("streak")
    assert "you earned a mercy token" in out
    data = main.get_streak_data()
    assert data["current_streak"] == 7 and data["tokens"] == 2
    for day in range(8, 15):
        _finish_day(day)
    set_day(2026, 11, 15)
    run("ls")
    assert main.get_streak_data()["tokens"] == 2


def test_freeze_needs_a_token_and_confirmation():
    assert "No mercy tokens" in run("freeze --yes")
    data = main.get_streak_data()
    data.update(tokens=1, current_streak=3)
    main.save_streak_data(data)
    assert "freeze --yes" in run("freeze")  # nobody can answer here
    bridge().answers = ["n"]
    assert "Cancelled" in run("freeze")
    bridge().answers = ["y"]
    out = run("freeze")
    assert "Today is frozen" in out
    data = main.get_streak_data()
    assert data["tokens"] == 0 and "2026-11-27" in data["frozen_dates"]
    assert "already frozen" in run("freeze")


def test_frozen_day_keeps_the_streak_when_unfinished():
    data = main.get_streak_data()
    data.update(tokens=1, current_streak=5, highest_streak=5, last_evaluated_date="2026-11-26")
    main.save_streak_data(data)
    run("add Unfinished")
    run("freeze --yes")
    set_day(2026, 11, 28)
    out = run("streak")
    assert "frozen ❄" in out
    data = main.get_streak_data()
    assert data["current_streak"] == 5
    assert data["history_log"]["2026-11-27"]["frozen"] is True
    assert "FROZEN" in out


def _break_streak(before=5, tokens=1):
    data = main.get_streak_data()
    data.update(tokens=tokens, current_streak=before, highest_streak=before, last_evaluated_date="2026-11-26")
    main.save_streak_data(data)
    run("add Missed it")
    set_day(2026, 11, 28, 8, 0)
    return run("ls")


def test_mercy_rescues_last_nights_reset_before_noon():
    out = _break_streak()
    assert "Rescue it with 'mercy' before 12:00" in out
    assert "Your 5-day streak broke last night" in run("streak")
    out = run("mercy --yes")
    assert "Streak rescued: back to 5" in out
    data = main.get_streak_data()
    assert data["current_streak"] == 5 and data["tokens"] == 0
    assert data["history_log"]["2026-11-27"]["rescued"] is True
    assert "already rescued" in run("mercy --yes")
    assert "RESCUED" in run("streak")


def test_mercy_can_carry_a_task_over():
    _break_streak()
    out = run("mercy H1 --yes")
    assert "Streak rescued" in out and "Resurrected" in out
    assert [t["title"] for t in todos()] == ["Missed it"]


def test_mercy_after_noon_is_too_late():
    _break_streak()
    set_day(2026, 11, 28, 12, 30)
    assert "Too late" in run("mercy --yes")


def test_mercy_without_a_reset_or_tokens():
    assert "Nothing to rescue" in run("mercy --yes")
    _break_streak(tokens=0)
    assert "No mercy tokens" in run("mercy --yes")


def test_mercy_asks_before_spending():
    _break_streak()
    assert "mercy --yes" in run("mercy")
    bridge().answers = ["yes"]
    assert "Streak rescued" in run("mercy")


# --- new-day notices ---

def test_new_day_notice_shows_once():
    run("add A")
    run("done 1")
    set_day(2026, 11, 28)
    first = run("help")
    assert first.startswith("New day. Yesterday: 1/1 done → streak 1")
    assert "plan" in first
    assert "New day" not in run("help")


def test_no_notice_for_brand_new_user():
    assert run("help d").startswith("done")


def test_pop_notices_text_for_the_web_client():
    run("add A")
    set_day(2026, 11, 28)
    main.check_midnight_wipe()
    text = main.sanitize_text(main.pop_notices_text())
    assert "MIDNIGHT WIPED: 1 unfinished task moved to history" in text
    assert main.pop_notices_text() == ""


# --- routines ---

def test_routine_add_creates_today_and_comes_back_tomorrow():
    out = run("routine add Gym at 6pm for 45m")
    assert "Routine R1 added: Gym (at 18:00, 45m, every day)" in out
    assert "Also added to today's list as [1]" in out
    first = todos()[0]
    assert first["routine_id"] == "R1" and first["due_time"] == "18:00"
    run("done 1")
    set_day(2026, 11, 28)
    out = run("ls")
    assert "Today's routines are on your list: [1] Gym" in out
    again = todos()
    assert len(again) == 1 and again[0]["uuid"] != first["uuid"]
    run("ls")
    assert len(todos()) == 1  # not added twice


def test_routine_instance_uuid_is_the_same_on_every_device():
    r = {"title": "Gym", "due_time": "18:00"}
    assert main.instance_uuid(r, "2026-11-28") == main.instance_uuid(dict(r), "2026-11-28")
    assert main.instance_uuid(r, "2026-11-28") != main.instance_uuid(r, "2026-11-29")


def test_routine_time_already_passed_starts_next_day():
    set_day(2026, 11, 27, 20, 0)
    out = run("routine add Morning run at 7am")
    assert "already passed" in out
    assert todos() == []
    set_day(2026, 11, 28)
    run("ls")
    assert [t["title"] for t in todos()] == ["Morning run"]


def test_weekday_routine_skips_weekends_and_rm_stops_it():
    run("routine add Standup at 9:30am --days weekdays")  # Friday 09:00: added today
    assert len(todos()) == 1
    set_day(2026, 11, 28)  # Saturday
    run("ls")
    assert todos() == [] or all(t.get("routine_id") is None for t in todos())
    assert "weekdays" in run("routine ls")
    assert "Routine R1 removed" in run("routine rm R1")
    set_day(2026, 11, 30)  # Monday
    run("ls")
    assert todos() == []
    assert "not found" in run("routine rm R9")


def test_routine_bad_days_and_duplicates():
    assert "Unknown days" in run("routine add Read --days funday")
    run("routine add Read at 9pm")
    assert "already have this routine" in run("routine add Read at 9pm")


# --- plan / standup ---

def test_plan_with_ids_marks_top_three_in_ls():
    run("add Report by 5pm")
    run("add Gym")
    run("add Email")
    out = run("plan 3 1")
    assert "►1 [○] [3] Email" in out and "►2 [○] [1] Report" in out
    assert [t.get("mit") for t in todos()] == [2, None, 1]
    ls = run("ls")
    assert "►1 Email" in ls and "►2 Report" in ls
    assert "►1" in run("plan show")
    assert "cleared" in run("plan clear")
    assert all(not t.get("mit") for t in todos())


def test_plan_rejects_bad_picks():
    run("add A")
    run("done 1")
    run("add B")
    assert "already done" in run("plan 1")
    assert "No task [9]" in run("plan 9")
    assert "up to 3" in run("plan 2 2 2 2")
    assert "only be picked once" in run("plan 2 2")


def test_plan_without_answers_explains_the_direct_form():
    run("add A")
    run("add B")
    out = run("plan")
    assert "plan 1 2" in out


def test_plan_wizard_picks_existing_and_new_tasks_with_deadlines():
    run("add Report")
    run("add Gym")
    bridge().answers = ["1", "4pm", "Draft slides by 3pm", ""]
    out = run("plan")
    assert "Locked in" in out
    items = {t["title"]: t for t in todos()}
    assert items["Report"]["mit"] == 1 and items["Report"]["due_time"] == "16:00"
    assert items["Draft slides"]["mit"] == 2 and items["Draft slides"]["due_time"] == "15:00"
    assert "MORNING SPRINT" in bridge().prompts[0]


def test_plan_wizard_cancel_changes_nothing():
    run("add Report")
    bridge().answers = []  # Ctrl+C on the first question
    assert "Plan cancelled" in run("plan")
    assert not todos()[0].get("mit")


def test_standup_recaps_yesterday():
    run("add A")
    run("add B")
    run("done 1")
    set_day(2026, 11, 28)
    run("ls")
    out = run("standup")
    assert "Yesterday: 1/2 done" in out


# --- notes & show ---

def test_notes_keep_raw_text_and_show_everything():
    run("add Ship release for 30m -s Tag build")
    assert "Note 1 added" in run("note 1 don't forget the changelog")
    assert "Note 2 added" in run('note 1 run "npm test"')
    t = todos()[0]
    assert t["notes"] == ["don't forget the changelog", 'run "npm test"']
    assert "≡" in run("ls")
    main.record_focus_time("1", 20 * 60)
    out = run("show 1")
    assert "1. don't forget the changelog" in out
    assert "estimate 30m" in out and "focused 20m" in out
    assert "Subtasks:  0/1 done" in out
    assert "Part of [1] Ship release" in run("show 1.1")
    assert "Note removed" in run("note 1 --rm 1")
    assert "Removed 1 note" in run("note 1 --clear")
    assert "No notes yet" in run("note 1")


def test_note_errors():
    run("add A -s Sub")
    assert "Notes go on tasks" in run("note 1.1 hi")
    assert "not found" in run("note 7 hi")
    assert "has no notes" in run("note 1 --rm 1")
    run("note 1 first")
    assert "note number to delete (1-1)" in run("note 1 --rm 3")


# --- focus: noise option and recorded time ---

def test_focus_noise_option_and_default():
    run("add Deep work")
    run("focus 1 --noise brown")
    assert bridge().focus_payload["noise"] == "brown"
    assert "Unknown focus sound" in run("focus 1 --noise jazz")
    run("config focus.noise tick")
    run("focus 1")
    assert bridge().focus_payload["noise"] == "tick"
    assert "focus.noise = tick" in run("config")
    run("config focus.noise off")
    run("focus 1")
    assert bridge().focus_payload["noise"] == "off"


def test_record_focus_time_adds_to_task_and_subtask():
    run("add Parent -s Child")
    assert main.record_focus_time("1.1", 600) == "10m"
    assert main.record_focus_time("1", 300) == "5m"
    assert main.record_focus_time("1", 5) == ""  # too short to count
    t = todos()[0]
    assert t["focus_sec"] == 900 and t["subtasks"][0]["focus_sec"] == 600
    assert t["synced"] is False


# --- stats & retro ---

def test_daily_log_and_stats_numbers():
    run("add Timed for 30m")
    run("add Other")
    main.record_focus_time("1", 45 * 60)
    run("done 1")
    run("done 2")
    set_day(2026, 11, 28)
    run("ls")
    rec = main.get_daily_log()["2026-11-27"]
    assert rec["total"] == 2 and rec["done"] == 2
    assert rec["planned_min"] == 30 and rec["actual_min"] == 45 and rec["est_tasks"] == 1
    out = run("stats")
    assert "last 30 days" in out
    assert "Completion:    100% · 2 of 2 tasks · 1 perfect day" in out
    assert "focused 45m (150% of plan): tasks take longer than you plan" in out
    rows = [line for line in out.splitlines() if line.strip()[:3] in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")]
    assert len(rows) == 7
    assert "█" in out


def test_stats_rejects_bad_ranges_and_handles_no_data():
    assert "No finished days logged yet" in run("stats 7")
    assert "from 7 to 120" in run("stats 3")
    assert "must be a number" in run("stats abc")


def test_retro_compares_weeks_and_suggests():
    for day in (20, 21, 22, 23, 24, 25, 26):
        set_day(2026, 11, day)
        run("add A")
        run("add B")
        run(f"done {todos()[-1]['id']}")
    set_day(2026, 11, 27)
    out = run("retro")
    assert "WEEKLY RETRO" in out
    assert "This week:" in out and "Next week:" in out


def test_stats_uses_old_history_log_days():
    data = main.get_streak_data()
    data["history_log"] = {"2026-11-20": {"total": 4, "done": 4, "success": True}}
    data["last_evaluated_date"] = "2026-11-26"
    main.save_streak_data(data)
    out = run("stats")
    assert "4 of 4 tasks" in out


# --- reminders ---

def test_reminder_schedule_has_deadlines_and_midnight_warnings():
    run("add Report by 5pm -s Draft")
    items = todos()
    items[0]["subtasks"][0]["due_time"] = "14:00"
    main.save_local_todos(items)
    run("add No deadline")
    events = json.loads(main.get_reminder_schedule())
    due = [e for e in events if e["kind"] == "due"]
    assert {e["due"] for e in due} == {"2026-11-27T17:00:00", "2026-11-27T14:00:00"}
    assert all(e["lead_min"] == 15 for e in due)
    midnight = [e for e in events if e["kind"] == "midnight"]
    assert [e["lead_min"] for e in midnight] == [60, 15]
    assert midnight[0]["due"] == "2026-11-28T00:00:00"
    run("done 1")
    run("done 2")
    assert json.loads(main.get_reminder_schedule()) == []


def test_notifications_config_goes_through_the_bridge():
    assert "off" in run("config notifications")
    assert "Notifications on" in run("config notifications on")
    assert bridge().notify_state == "on"
    assert "Test notification sent" in run("config notifications test")
    assert "Notifications off" in run("config notifications off")


def test_notifications_outside_the_web_app():
    del Bridge.getNotifications  # simulate a bridge without notifications
    try:
        assert "only work in the web app" in run("config notifications on")
    finally:
        Bridge.getNotifications = lambda self: self.notify_state


def test_notifications_status_with_push_active():
    b = bridge()
    b.notify_state, b.push_state = "on", "active"
    assert "arrive even with PyTodo closed" in run("config notifications")


def test_notifications_status_says_why_push_is_off():
    b = bridge()
    b.notify_state = "on"
    b.push_state = "no-key"
    out = run("config notifications")
    assert "only while PyTodo is open" in out and "link generate" in out
    b.push_state = "unsupported"
    assert "Home Screen" in run("config notifications")
    b.push_state = "server-missing"
    assert "set up on the server" in run("config notifications")


def test_notifications_on_reports_push_mode():
    b = bridge()
    b.push_after_on = "active"
    assert "arrive even with PyTodo closed" in run("config notifications on")
    b.push_after_on = "no-key"
    out = run("config notifications on")
    assert "need PyTodo open" in out and "link generate" in out


def test_notifications_test_through_the_server():
    b = bridge()
    b.notify_state, b.push_state = "on", "active"
    b.test_result = "queued"
    assert "arrives within a minute" in run("config notifications test")
    b.test_result = "limit"
    assert "enough test notifications" in run("config notifications test")


def test_bridge_without_push_keeps_old_messages():
    bridge().notify_state = "on"
    del Bridge.getPushState
    try:
        out = run("config notifications")
        assert "Notifications are on" in out and "only while" not in out
    finally:
        Bridge.getPushState = lambda self: self.push_state


def test_midnight_reminder_grammar():
    run("add Only task")
    body = [e for e in json.loads(main.get_reminder_schedule()) if e["kind"] == "midnight"][0]["body"]
    assert body.startswith("1 open task moves to history at midnight")


def test_calendar_file_is_valid_ics_with_alarms():
    run("add Write the quarterly report for the leadership team by 5pm for 45m")
    run("add Untimed thing")
    out = run("calendar")
    assert "Calendar file saved" in out
    name, content, mime = bridge().files[-1]
    assert name == "pytodo_2026-11-27.ics" and mime == "text/calendar"
    assert content.startswith("BEGIN:VCALENDAR\r\n") and content.endswith("END:VCALENDAR\r\n")
    assert "DTSTART:20261127T161500" in content and "DTEND:20261127T170000" in content
    assert "TRIGGER;RELATED=END:-PT15M" in content
    assert "UID:midnight-2026-11-27@pytodo" in content
    for line in content.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75
    assert content.count("BEGIN:VEVENT") == content.count("END:VEVENT") == 2
    assert "Calendar file saved" in run("export ics")


def test_calendar_with_nothing_timed():
    assert "No open tasks with deadlines" in run("calendar")


def test_email_needs_pairing_key_then_talks_to_the_server():
    assert "link generate" in run("config email me@example.com")
    main.set_pairing_code("ABCD2345")
    replies = {
        "pytodo_email_subscribe": (None, None),
        "pytodo_email_verify": (True, None),
        "pytodo_email_status": ({"email": "m***@example.com", "verified": True, "digest_time": "22:00"}, None),
        "pytodo_email_remove": (None, None),
        "pytodo_email_set_digest": (None, None),
    }
    bridge().rpc_handler = lambda fn, params: replies[fn]
    assert "doesn't look like an email" in run("config email not-an-email")
    assert "Check your inbox" in run("config email me@example.com")
    fn, params = bridge().rpc_calls[-1]
    assert fn == "pytodo_email_subscribe" and params["p_code"] == "ABCD2345" and params["p_email"] == "me@example.com"
    assert "6-digit code" in run("config email verify 12")
    assert "Email confirmed" in run("config email verify 123456")
    assert "m***@example.com" in run("config email")
    assert "summary: 21:30" in run("config email digest 21:30")
    assert "deleted from the server" in run("config email off")


def test_email_when_server_is_not_migrated():
    main.set_pairing_code("ABCD2345")
    bridge().rpc_handler = lambda fn, params: (None, "Could not find the function public.pytodo_email_status(p_code) in the schema cache")
    assert "aren't set up on the server yet" in run("config email")


# --- sync of the new fields ---

class FakeCloud:
    """The server: rows per pairing code, like the RPC functions."""

    def __init__(self):
        self.rows = {}

    async def supabaseDeleteTombstones(self, code, ids):
        for i in json.loads(ids):
            row = self.rows.get(i)
            if row is not None and row.get("pairing_code", code) == code:
                del self.rows[i]
        return json.dumps({"error": None})

    async def supabaseFetchTodos(self, code, since):
        rows = [r for r in self.rows.values() if r.get("pairing_code", code) == code and r.get("task_date", since) >= since]
        return json.dumps({"data": rows, "error": None})

    async def supabaseUpsertTodos(self, payload):
        for r in json.loads(payload):
            self.rows[r["id"]] = r
        return json.dumps({"error": None})


def _attach_cloud():
    cloud = FakeCloud()
    b = bridge()
    b.supabaseDeleteTombstones = cloud.supabaseDeleteTombstones
    b.supabaseFetchTodos = cloud.supabaseFetchTodos
    b.supabaseUpsertTodos = cloud.supabaseUpsertTodos
    b.setSyncStatus = lambda s: None
    main.set_pairing_code("ABCD2345")
    return cloud


def test_sync_sends_meta_and_keeps_subtask_deadlines():
    cloud = _attach_cloud()
    run("add Report -s Draft")
    items = todos()
    items[0]["subtasks"][0]["due_time"] = "14:00"
    items[0]["subtasks"][0]["duration_minutes"] = 20
    main.save_local_todos(items)
    run("note 1 https://example.com")
    run("plan 1")
    asyncio.run(main.cli_sync([]))
    row = next(iter(cloud.rows.values()))
    assert row["meta"] == {"notes": ["https://example.com"], "mit": 1}
    asyncio.run(main.cli_sync([]))  # second sync merges the remote copy back in
    sub = todos()[0]["subtasks"][0]
    assert sub["due_time"] == "14:00" and sub["duration_minutes"] == 20


def test_sync_pulls_meta_into_new_tasks():
    cloud = _attach_cloud()
    now = datetime.now(timezone.utc).isoformat()
    cloud.rows["remote-1"] = {
        "id": "remote-1", "task_date": "2026-11-27", "title": "From phone", "due_time": None,
        "duration_minutes": None, "done": False, "subtasks": [], "updated_at": now, "created_at": now,
        "meta": {"notes": ["\x1b[31mlink\x1b[0m"], "mit": 2, "focus_sec": 120, "evil": "x"},
    }
    asyncio.run(main.cli_sync([]))
    t = next(t for t in todos() if t["uuid"] == "remote-1")
    assert t["notes"] == ["link"] and t["mit"] == 2 and t["focus_sec"] == 120
    assert "evil" not in t


# --- deleting on one device removes the task on the others ---

def _two_devices():
    """(cloud, device A storage, device B storage, switch(to)) sharing one key."""
    cloud = _attach_cloud()
    a, b = window.localStorage, Storage()

    def use(store):
        window.localStorage = store

    use(b)
    main.set_pairing_code("ABCD2345")
    use(a)
    return cloud, a, b, use


def sync():
    return main.sanitize_text(asyncio.run(main.cli_sync([])))


def test_deleting_on_one_device_removes_it_on_the_other():
    cloud, a, b, use = _two_devices()
    run("add Shared task")
    run("add Keep me")
    sync()
    use(b)
    sync()
    assert sorted(t["title"] for t in todos()) == ["Keep me", "Shared task"]
    use(a)
    shared = next(t["id"] for t in todos() if t["title"] == "Shared task")
    assert "Task deleted" in run(f"rm {shared}")
    sync()
    assert all(r["title"] != "Shared task" for r in cloud.rows.values())
    use(b)
    out = sync()
    assert "1 deleted on another device" in out
    assert [t["title"] for t in todos()] == ["Keep me"]
    sync()
    assert [r["title"] for r in cloud.rows.values()] == ["Keep me"]  # not pushed back


def test_given_up_task_also_disappears_from_other_devices():
    cloud, a, b, use = _two_devices()
    run("add Hard thing")
    sync()
    use(b)
    sync()
    use(a)
    run("giveup 1")
    sync()
    use(b)
    sync()
    assert todos() == []


def test_unsynced_edit_on_the_other_device_wins_over_a_delete():
    cloud, a, b, use = _two_devices()
    run("add Shared task")
    sync()
    use(b)
    sync()
    run("note 1 edited while offline")  # B changes it without syncing
    use(a)
    run("rm 1")
    sync()
    use(b)
    sync()
    assert [t["title"] for t in todos()] == ["Shared task"]
    assert any(r["title"] == "Shared task" for r in cloud.rows.values())  # B uploaded it again


def test_nothing_is_removed_without_a_real_answer_from_the_server():
    cloud, a, b, use = _two_devices()
    run("add Task")
    sync()

    async def broken_fetch(code, since):
        return json.dumps({"data": None, "error": None})

    bridge().supabaseFetchTodos = broken_fetch
    sync()
    assert [t["title"] for t in todos()] == ["Task"]
    del bridge().supabaseFetchTodos
    sync()
    assert [t["title"] for t in todos()] == ["Task"]


def test_linking_to_another_key_keeps_and_uploads_local_tasks():
    cloud = _attach_cloud()
    run("add Mine")
    sync()
    bridge().supabaseCheckAccount = None
    del bridge().supabaseCheckAccount
    out = main.sanitize_text(asyncio.run(main.cli_link(["ZZZZ2345"])))
    assert "Successfully linked" in out and "deleted" not in out
    assert [t["title"] for t in todos()] == ["Mine"]
    assert any(r["pairing_code"] == "ZZZZ2345" and r["title"] == "Mine" for r in cloud.rows.values())


# --- backups ---

def test_export_and_import_keep_new_data():
    run("routine add Read at 9pm")
    run("note 1 chapter 3")
    dumped = main.cli_export(["json"])
    data = json.loads(dumped)
    assert data["version"] == "2.8.0"
    assert data["routines"][0]["title"] == "Read"
    window.localStorage.clear()
    assert "imported" in main.cli_import(["replace", dumped])
    assert todos()[0]["notes"] == ["chapter 3"]
    assert main.get_routines()[0]["title"] == "Read"


# --- help & completion ---

def test_help_pages_exist_for_new_commands():
    for cmd in ("giveup", "freeze", "mercy", "plan", "standup", "routine", "note", "show", "stats", "retro", "calendar"):
        out = run(f"help {cmd}")
        assert out.startswith(cmd), cmd
        assert "Examples:" in out, cmd
    assert run("help abandon").startswith("giveup")


def test_completion_for_new_commands():
    run("add A")
    run("routine add Gym at 11pm")
    assert "giveup" in json.loads(main.get_autocomplete_suggestions("gi"))
    assert json.loads(main.get_autocomplete_suggestions("routine rm ")) == ["R1"]
    assert "max.tasks" in json.loads(main.get_autocomplete_suggestions("config m"))
    assert json.loads(main.get_autocomplete_suggestions("config focus.noise b")) == ["brown"]
    assert "brown" in json.loads(main.get_autocomplete_suggestions("focus 1 --noise "))


# --- terminal runner ---

def _run_cli(home, *args):
    env = dict(os.environ, PYTODO_HOME=home, PYTODO_OFFLINE="1", NO_COLOR="1")
    # stdin=NUL: nobody at the keyboard (on Windows isatty() is True for NUL; canAsk() isn't)
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "main.py"), *args], stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
    return proc.stdout + proc.stderr


def test_cli_note_keeps_apostrophes_and_rm_without_a_keyboard_explains_giveup():
    with tempfile.TemporaryDirectory() as home:
        _run_cli(home, "add", "Report")
        _run_cli(home, "note", "1", "don't", "forget")
        out = _run_cli(home, "show", "1")
        assert "1. don't forget" in out
        path = os.path.join(home, "data.json")
        with open(path, encoding="utf-8") as fh:
            store = json.load(fh)
        items = json.loads(store["py_pwa_todos"])
        items[0]["created_at"] = "2020-01-01T00:00:00+00:00"
        store["py_pwa_todos"] = json.dumps(items)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(store, fh)
        out = _run_cli(home, "rm", "1")
        assert "giveup 1" in out


def test_email_unsubscribe_from_link_needs_no_pairing_key():
    token = "ab" * 32
    bridge().rpc_handler = lambda fn, params: (True, None) if params.get("p_token") == token else (False, None)
    assert "link looks incomplete" in run("config email unsubscribe 123")
    assert "Unsubscribed" in run(f"config email unsubscribe {token}")
    assert bridge().rpc_calls[-1] == ("pytodo_email_unsubscribe", {"p_token": token})
    assert "Already unsubscribed" in run(f"config email unsubscribe {'cd' * 32}")


def test_show_time_line_only_when_there_is_something_to_say():
    run("add Untimed")
    assert "Time:" not in run("show 1")
    main.record_focus_time("1", 20)
    assert "Time:      focused under 1m" in run("show 1")


def test_cli_ctrl_c_handler_raises_keyboard_interrupt():
    # run() installs this instead of asyncio's task-cancelling Ctrl+C handler
    from pytodo import local_runtime
    with pytest.raises(KeyboardInterrupt):
        local_runtime._interrupt(2, None)
