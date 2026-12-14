"""Help pages, the command overview and 'did you mean' suggestions."""

import inspect

from .ansi import C_BOLD, C_CYAN, C_GRAY, C_GREEN, C_RED, C_RESET
from .text import get_terminal_width, get_visual_width, pad_string


def _commands():
    """The COMMANDS table. Imported on use: dispatch.py imports this module, so a
    top-level import here would be circular."""
    from .dispatch import COMMANDS
    return COMMANDS

# --- Help system: overview, per-command pages and typo suggestions ---
HELP_ROWS = [
    ("add (or a) <title> [by/for ...]", "Add a task (understands by 5pm, for 45m)"),
    ("ls (or l / today)", "List today's tasks"),
    ("done (or d) <id>  e.g. 1, 1.1", "Mark a task or subtask complete"),
    ("undone (or u) <id>", "Mark it incomplete again"),
    ("subtask (or s) <id> <title>", "Add a subtask"),
    ("edit (or e) <id> [options]", "Rename, reschedule, manage subtasks"),
    ("note <id> <text> / show <id>", "Attach links or details; see everything"),
    ("plan (or standup)", "Pick today's top 3 (►1-►3)"),
    ("rm <id>", "Delete a new or finished task"),
    ("giveup <id> [reason]", "Admit defeat on an open task"),
    ("undo (or z)", "Bring back the last deleted item"),
    ("focus (or f) <id> [-time <dur>]", "Focus timer (keys: + - Space n d q)"),
    ("top (or t) / watch [-full]", "Live dashboard"),
    ("routine add|ls|rm", "Habits that come back every day"),
    ("history (or overdue)", "Unfinished tasks from past days"),
    ("revive H1 (or revive <day> <id>)", "Bring an overdue task into today"),
    ("streak", "Your streak, tokens and 7-day record"),
    ("freeze / mercy", "Spend a token to protect your streak"),
    ("stats [days] / retro", "Heatmap, velocity, weekly review"),
    ("calendar", "Calendar file with deadline alarms"),
    ("theme [name]", "Change colours (7 themes)"),
    ("config [key] [value]", "Settings: max.tasks, notifications, ..."),
    ("pair [status|new|link|sync]", "Sync devices with a pairing key"),
    ("code", "Show your pairing key"),
    ("sync", "Sync with the cloud now"),
    ("sound [on|off|test]", "Sound effects on or off"),
    ("export [pretty|ics]", "Download a backup file"),
    ("import [merge|replace] <json>", "Restore from a backup"),
    ("clear (or c)", "Clear the screen (Ctrl+L)"),
    ("help (or h) [command]", "This list, or details for one command"),
    ("guide (or help pdf)", "Open the user guide (PDF)"),
]


# Worked examples shown on 'help <command>' pages.
HELP_EXAMPLES = {
    "add": ["add Finish report by 5pm for 45m", "add Gym at 18:30", 'add "Launch v2" -s "Deploy backend" -s "Write notes"', "add Pay rent --due tomorrow"],
    "ls": ["ls"],
    "done": ["done 1", "done 1.2", "done 1 2 3"],
    "undone": ["undone 1", "undone 1.2"],
    "subtask": ["subtask 1 Review PR at 4pm for 20m"],
    "edit": ["edit 1 New title", "edit 1 --due 18:00", 'edit 1 --add-sub "Check spelling"', "edit 1 --rm-sub 2", "edit 1.1 Better subtask name"],
    "rm": ["rm 2", "rm 1.3", "undo"],
    "giveup": ["giveup 3", "giveup 2.1 waiting on the API", "revive H1"],
    "undo": ["rm 2", "undo"],
    "focus": ["focus 1", "focus 1 -time 25m", "focus 1 -full", "focus 1 --noise brown", "focus step 2m"],
    "top": ["top", "top -full"],
    "plan": ["plan", "plan 3 1 4", "plan show", "plan clear"],
    "standup": ["standup"],
    "note": ["note 3 https://example.com/spec", "note 3 run: npm test -- --watch", "note 3", "note 3 --rm 1"],
    "show": ["show 3", "show 3.1"],
    "routine": ["routine add Gym at 6pm for 45m", "routine add Standup at 9:30am --days weekdays", "routine ls", "routine rm R1"],
    "history": ["history"],
    "revive": ["revive H1", "revive 14 3", "revive H2 --force"],
    "streak": ["streak"],
    "freeze": ["freeze", "freeze --yes"],
    "mercy": ["mercy", "mercy H1"],
    "stats": ["stats", "stats 7", "stats 90"],
    "retro": ["retro"],
    "calendar": ["calendar", "export ics"],
    "theme": ["theme", "theme dracula"],
    "config": ["config", "config max.tasks 5", "config notifications on", "config focus.noise brown",
               "config email you@example.com", "config retention 5", "config fontsize 16", "config retro on"],
    "pair": ["pair new", "pair link 4F7K2Q9X", "pair status", "pair sync"],
    "link": ["link generate", "link 4F7K2Q9X", "link status"],
    "code": ["code"],
    "sync": ["sync"],
    "unlink": ["unlink"],
    "sound": ["sound off", "sound test"],
    "export": ["export", "export pretty", "export ics"],
    "import": ["import merge <json>", "import replace <json>"],
    "guide": ["guide", "help pdf"],
}


def _canonical_command(verb: str):
    """Maps an alias (e.g. 'd', 'del') to the main command name sharing its handler."""
    handler = _commands().get(verb)
    if handler is None:
        return None
    if verb in HELP_EXAMPLES or verb == "help":
        return verb
    for name in HELP_EXAMPLES:
        if _commands().get(name) is handler:
            return name
    return verb


def suggest_command(verb: str):
    """Closest real command for a mistyped verb, or None."""
    import difflib
    candidates = [k for k in list(_commands()) + ["clear"] if len(k) > 1]
    match = difflib.get_close_matches(verb.lower(), candidates, n=1, cutoff=0.6)
    return match[0] if match else None


def cli_help(args):
    """
    Syntax: help [command]
    Shows all commands, or details and examples for one command.
    """
    if args:
        verb = str(args[0]).lower()
        if verb == "pdf":
            return _commands()["guide"]([])
        if verb in ("clear", "cls", "c"):
            return f"{C_BOLD}clear{C_RESET} {C_GRAY}(also: c, cls){C_RESET}\n  Clears the screen. Ctrl+L does the same."
        name = _canonical_command(verb)
        if name is None:
            guess = suggest_command(verb)
            tip = f" Did you mean '{guess}'?" if guess else ""
            return f"{C_RED}No help for '{verb}': not a command.{tip}{C_RESET} Type 'help' for the list."
        if name in ("help", "h"):
            return cli_help([])
        handler = _commands()[name]
        doc = inspect.cleandoc(getattr(handler, "__doc__", "") or "")
        aliases = sorted(k for k, v in _commands().items() if v is handler and k != name)
        header = f"{C_BOLD}{name}{C_RESET}"
        if aliases:
            header += f" {C_GRAY}(also: {', '.join(aliases)}){C_RESET}"
        out = [header]
        for line in doc.splitlines():
            if line.startswith("Syntax:"):
                out.append(f"  {C_CYAN}{line[len('Syntax:'):].strip()}{C_RESET}")
            else:
                out.append(f"  {line}" if line else "")
        examples = HELP_EXAMPLES.get(name)
        if examples:
            out.append(f"{C_BOLD}Examples:{C_RESET}")
            out.extend(f"  {C_GREEN}{ex}{C_RESET}" for ex in examples)
        return "\n".join(out)

    width = get_terminal_width()
    left_w = max(get_visual_width(c) for c, _ in HELP_ROWS)
    out = [f"{C_BOLD}PyTodo Commands:{C_RESET}"]
    for cmd, desc in HELP_ROWS:
        if width > left_w + 4 + max(get_visual_width(d) for _, d in HELP_ROWS):
            out.append(f"  {C_CYAN}{pad_string(cmd, left_w)}{C_RESET}  {desc}")
        else:
            # Narrow screens: put the description on its own line
            out.append(f"  {C_CYAN}{cmd}{C_RESET}")
            out.append(f"    {C_GRAY}{desc}{C_RESET}")
    out.append(f"{C_GRAY}Type 'help <command>' for details and examples, e.g. 'help add'.{C_RESET}")
    return "\n".join(out)
