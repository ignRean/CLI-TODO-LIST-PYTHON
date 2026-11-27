"""
Tests for the v2.5.0 usability changes:
help pages, "did you mean" suggestions, open-ID hints, undo, font size config,
the welcome message and the mobile bar's open-ID helper.
"""
import asyncio
import json
import os
import sys
from unittest.mock import MagicMock

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

mock_window = MagicMock()
mock_storage = {}
mock_window.localStorage.getItem = lambda key: mock_storage.get(key)
mock_window.localStorage.setItem = lambda key, val: mock_storage.__setitem__(key, str(val))
mock_window.localStorage.removeItem = lambda key: mock_storage.pop(key, None)
mock_window.PyTodoBridge.getLocalISODate.return_value = "2026-11-11"
mock_window.PyTodoBridge.getTerminalCols.return_value = 100
mock_window.PyTodoBridge.triggerBackgroundSync.return_value = None
mock_window.PyTodoBridge.playSound.return_value = None

sys.modules["js"] = MagicMock()
sys.modules["js"].window = mock_window
sys.modules["js"].supabaseClient = MagicMock()

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
import main  # noqa: E402

import pytest  # noqa: E402


def run(cmd):
    return main.sanitize_text(asyncio.run(main.handle_command(cmd)))


@pytest.fixture(autouse=True)
def fresh_state():
    mock_storage.clear()
    mock_window.PyTodoBridge.getTerminalCols.return_value = 100
    mock_window.PyTodoBridge.getLocalISODate.return_value = "2026-11-11"
    yield


# --- help ---

def test_help_overview_is_aligned_and_mentions_command_help():
    out = run("help")
    assert "PyTodo Commands:" in out
    assert "help <command>" in out
    # Every description starts in the same column on a wide terminal
    rows = {cmd: desc for cmd, desc in main.HELP_ROWS}
    lines = out.splitlines()
    starts = set()
    for desc in rows.values():
        line = next(l for l in lines if l.endswith(desc))
        starts.add(len(line) - len(desc))
    assert len(starts) == 1


def test_help_overview_stacks_on_narrow_screen():
    mock_window.PyTodoBridge.getTerminalCols.return_value = 40
    out = run("help")
    assert "    Add a task" in out


def test_help_for_one_command_shows_syntax_aliases_and_examples():
    out = run("help add")
    assert out.startswith("add")
    assert "also: a" in out
    assert "Examples:" in out
    assert "add Finish report by 5pm for 45m" in out


def test_help_alias_maps_to_main_command():
    assert run("help d").startswith("done")
    assert run("help del").startswith("rm")


def test_help_unknown_command_suggests():
    out = run("help ad")
    assert "not a command" in out
    assert "Did you mean 'add'?" in out


def test_help_alias_h_matches_help():
    assert run("h edit") == run("help edit")


# --- did you mean ---

def test_typo_suggests_closest_command():
    out = run("dne 1")
    assert "Unknown command: 'dne'" in out
    assert "Did you mean 'done'?" in out


def test_gibberish_has_no_suggestion():
    out = run("qqqqzzzz")
    assert "Unknown command: 'qqqqzzzz'. Type 'help' for options." in out
    assert "Did you mean" not in out


# --- open-ID hints ---

def test_missing_task_lists_open_ids():
    run("add First")
    run("add Second")
    run("done 1")
    out = run("done 7")
    assert "Task ID '7' not found." in out
    assert "Open tasks: 2" in out


def test_missing_task_with_empty_list_suggests_add():
    out = run("rm 3")
    assert "You have no tasks today" in out


def test_missing_subtask_lists_open_subtasks():
    run("add Parent -s One -s Two")
    out = run("edit 1.9 x")
    assert "Open subtasks: 1.1, 1.2" in out


# --- undo ---

def test_undo_restores_deleted_task_in_place():
    run("add A")
    run("add B")
    run("add C")
    out = run("rm 2")
    assert "Type 'undo' to restore it." in out
    assert "'2'" not in str(main.get_local_todos())
    out = run("undo")
    assert "Task restored: [2] B" in out
    assert [t["id"] for t in main.get_local_todos()] == ["1", "2", "3"]
    restored = main.get_local_todos()[1]
    assert restored["synced"] is False
    uuid_ = str(restored.get("uuid") or restored["id"])
    assert uuid_ not in main.get_tombstones()


def test_undo_restores_subtask_and_reopens_parent():
    run("add Parent -s One -s Two")
    run("done 1.1")
    run("rm 1.2")  # remaining subtask is done -> parent auto-completes
    assert main.get_local_todos()[0]["done"] is True
    out = run("undo")
    assert "Subtask restored: [1.2] Two" in out
    parent = main.get_local_todos()[0]
    assert [s["id"] for s in parent["subtasks"]] == ["1.1", "1.2"]
    assert parent["done"] is False


def test_undo_only_once():
    run("add A")
    run("rm 1")
    run("undo")
    assert "Nothing to undo" in run("undo")


def test_undo_with_nothing_deleted():
    assert "Nothing to undo" in run("undo")


def test_undo_expires_next_day():
    run("add A")
    run("rm 1")
    # Pretend the deletion happened on an earlier day
    record = main.get_undo_record()
    record["date"] = "2026-11-10"
    main.save_undo_record(record)
    assert "previous day" in run("undo")


def test_z_alias_is_undo():
    run("add A")
    run("rm 1")
    assert "Task restored" in run("z")


# --- fontsize config ---

def test_fontsize_reads_and_sets_through_bridge():
    mock_window.PyTodoBridge.getFontSize.return_value = 13.5
    mock_window.PyTodoBridge.setFontSize.return_value = 16
    assert "13.5px" in run("config fontsize")
    out = run("config fontsize 16")
    assert "Text size set to 16px" in out
    mock_window.PyTodoBridge.setFontSize.assert_called_with(16.0)


def test_fontsize_rejects_out_of_range():
    mock_window.PyTodoBridge.getFontSize.return_value = 13.5
    assert "between 10 and 24" in run("config fontsize 40")
    assert "between 10 and 24" in run("config fontsize big")


def test_fontsize_reset():
    mock_window.PyTodoBridge.getFontSize.return_value = 18
    mock_window.PyTodoBridge.setFontSize.return_value = 13.5
    assert "13.5px" in run("config fontsize reset")
    mock_window.PyTodoBridge.setFontSize.assert_called_with(0.0)


# --- welcome & mobile helper & autocomplete ---

def test_welcome_message_has_core_commands():
    msg = main.sanitize_text(main.get_welcome_message())
    for cmd in ("add ", "ls", "done 1", "help"):
        assert cmd in msg


def test_open_ids_json_skips_done_items():
    run("add A -s x -s y")
    run("add B")
    run("done 1.1")
    run("done 2")
    assert json.loads(main.get_open_ids_json("done")) == ["1", "1.2"]


def test_autocomplete_knows_new_commands():
    verbs = json.loads(main.get_autocomplete_suggestions("un"))
    assert "undo" in verbs and "undone" in verbs
    assert "edit" in json.loads(main.get_autocomplete_suggestions("help e"))
    assert "fontsize" in json.loads(main.get_autocomplete_suggestions("config f"))


# --- animations & retro config (web-only toggles) ---

def test_animations_toggle_through_bridge():
    mock_window.PyTodoBridge.getAnimations.return_value = "on"
    assert "animations: on" in run("config animations")
    out = run("config animations off")
    assert "Animations off" in out
    mock_window.PyTodoBridge.setAnimations.assert_called_with("off")


def test_retro_toggle_accepts_synonyms_and_toggle():
    mock_window.PyTodoBridge.getRetro.return_value = "off"
    assert "Retro screen on" in run("config retro yes")
    mock_window.PyTodoBridge.setRetro.assert_called_with("on")
    run("config crt toggle")
    mock_window.PyTodoBridge.setRetro.assert_called_with("on")


def test_retro_rejects_bad_value():
    mock_window.PyTodoBridge.getRetro.return_value = "off"
    assert "Use 'config retro on'" in run("config retro maybe")


def test_config_listing_shows_visual_settings():
    mock_window.PyTodoBridge.getAnimations.return_value = "on"
    mock_window.PyTodoBridge.getRetro.return_value = "off"
    out = run("config")
    assert "animations  = on" in out
    assert "retro       = off" in out


def test_visual_toggles_outside_browser_explain_web_only():
    mock_window.PyTodoBridge.getRetro.return_value = None
    assert "only applies to the web app" in run("config retro on")
