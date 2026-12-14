"""The command table (COMMANDS) and handle_command(), which runs one command line."""

import shlex
import inspect

from .ansi import C_B_RED, C_GRAY, C_RED, C_RESET
from .storage import _STORAGE_ERRORS, enforce_day_rollover, pop_notices
from .commands.tasks import (
    cli_add,
    cli_done,
    cli_edit,
    cli_ls,
    cli_subtask,
    cli_undo,
    cli_undone,
)
from .commands.sync import cli_code, cli_link, cli_pair, cli_sync, cli_unlink
from .commands.focus import cli_focus
from .commands.dashboard import cli_top
from .commands.settings import cli_config, cli_sound, cli_theme
from .commands.history import cli_history, cli_revive, cli_streak
from .commands.backup import cli_export, cli_import
from .commands.accountability import cli_freeze, cli_giveup, cli_mercy, cli_rm_command
from .commands.routines import cli_routine
from .commands.planning import cli_plan, cli_standup
from .commands.notes import cli_note, cli_show
from .commands.stats import cli_retro, cli_stats
from .commands.reminders import cli_calendar
from .commands.guide import cli_guide
from .help import cli_help, suggest_command


COMMANDS = {
    # Core CLI Commands
    "add": cli_add,
    "ls": cli_ls,
    "done": cli_done,
    "undone": cli_undone,
    "focus": cli_focus,
    "edit": cli_edit,
    "subtask": cli_subtask,
    "add-sub": cli_subtask,
    "rm": cli_rm_command,
    "del": cli_rm_command,
    "delete": cli_rm_command,
    "giveup": cli_giveup,
    "give-up": cli_giveup,
    "abandon": cli_giveup,
    "history": cli_history,
    "overdue": cli_history,
    "graveyard": cli_history,
    "h-list": cli_history,
    "revive": cli_revive,
    "rv": cli_revive,
    "streak": cli_streak,
    "freeze": cli_freeze,
    "mercy": cli_mercy,
    "plan": cli_plan,
    "standup": cli_standup,
    "routine": cli_routine,
    "routines": cli_routine,
    "note": cli_note,
    "notes": cli_note,
    "show": cli_show,
    "info": cli_show,
    "stats": cli_stats,
    "retro": cli_retro,
    "calendar": cli_calendar,
    "cal": cli_calendar,
    "ics": cli_calendar,
    "theme": cli_theme,
    "themes": cli_theme,
    "colors": cli_theme,
    "pair": cli_pair,
    "pairing": cli_pair,
    "link": cli_link,
    "unlink": cli_unlink,
    "code": cli_code,
    "sync": cli_sync,
    "sound": cli_sound,
    "config": cli_config,
    "export": cli_export,
    "import": cli_import,
    "top": cli_top,
    "watch": cli_top,
    "heatmap": cli_ls,
    "today": cli_ls,

    # Micro-Command Shortcuts (Single-Letter Mobile Aliases)
    "a": cli_add,
    "d": cli_done,
    "l": cli_ls,
    "u": cli_undone,
    "s": cli_subtask,
    "f": cli_focus,
    "e": cli_edit,
    "t": cli_top,
    "p": cli_pair,
    "c": lambda _: "__CLEAR_SCREEN__",
    "cls": lambda _: "__CLEAR_SCREEN__",
    "h": lambda args: cli_help(args),
    "help": lambda args: cli_help(args),
    "guide": cli_guide,
    "undo": cli_undo,
    "z": cli_undo,
}


async def handle_command(raw_line):
    _STORAGE_ERRORS.clear()
    result = await _handle_command_inner(raw_line)
    if result and result != "__CLEAR_SCREEN__":
        # What happened at the start of a new day (streak, routines added), shown once
        notices = pop_notices()
        if notices:
            result = "\n".join(notices) + "\n" + result
    if _STORAGE_ERRORS and result != "__CLEAR_SCREEN__":
        warning = "\n".join(f"{C_B_RED}[!] Warning: {m}. Your last change may not be kept.{C_RESET}" for m in _STORAGE_ERRORS)
        result = f"{result}\n{warning}" if result else warning
    return result


def _raw_tail_tokens(trimmed: str, verb: str):
    """Tokens for commands whose free text is kept exactly as typed (quotes, apostrophes):
    'note 3 run "npm test"' -> ['note', '3', 'run "npm test"']."""
    parts = trimmed.split(None, 2)
    tokens = [verb] + parts[1:2]
    if len(parts) > 2:
        rest = parts[2].strip()
        if rest.startswith("-"):
            tokens += rest.split()
        else:
            tokens.append(rest)
    return tokens


async def _handle_command_inner(raw_line):
    # Synchronous pre-command rollover gatekeeper:
    # Guarantees that any past day tasks are archived and streak updated BEFORE any command executes
    enforce_day_rollover()

    trimmed = (raw_line or "").strip()
    if not trimmed:
        return ""

    first_word = trimmed.split(None, 1)[0].lower()

    # Special handling for 'import' to preserve raw JSON quotes from shlex stripping
    if trimmed.startswith("import"):
        parts = trimmed.split(None, 1)
        verb = "import"
        args = []
        if len(parts) > 1:
            rest = parts[1].strip()
            if rest.startswith("merge "):
                args = ["merge", rest[6:].strip()]
            elif rest.startswith("replace "):
                args = ["replace", rest[8:].strip()]
            else:
                args = [rest]
        tokens = [verb] + args
    elif first_word in ("note", "notes"):
        tokens = _raw_tail_tokens(trimmed, first_word)
    else:
        try:
            tokens = shlex.split(trimmed)
        except ValueError as err:
            return f"{C_RED}Syntax Error: {str(err)}{C_RESET}"

    if not tokens:
        return ""

    verb = tokens[0].lower()
    args = tokens[1:]

    if verb in ("clear", "cls", "c"):
        return "__CLEAR_SCREEN__"

    if verb not in COMMANDS:
        guess = suggest_command(verb)
        if guess:
            return f"{C_RED}Unknown command: '{verb}'. Did you mean '{guess}'?{C_RESET} {C_GRAY}Type 'help' for options.{C_RESET}"
        return f"{C_RED}Unknown command: '{verb}'. Type 'help' for options.{C_RESET}"

    handler = COMMANDS[verb]
    try:
        result = handler(args)
        if inspect.isawaitable(result):
            result = await result
        return result
    except Exception as e:
        return f"{C_RED}Execution error in '{verb}': {str(e)}{C_RESET}"
