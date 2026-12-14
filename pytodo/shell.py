"""Helpers the web client calls directly: Tab completion, mobile ID buttons, midnight check, welcome text."""

import json

from .ansi import C_B_CYAN, C_GRAY, C_GREEN, C_RESET
from .text import get_terminal_width, pad_string
from .storage import get_local_todos, get_routines, purge_expired_tasks
from .commands.history import get_indexed_history
from .help import HELP_EXAMPLES


def get_autocomplete_suggestions(current_line: str) -> str:
    """Returns JSON array of autocompletion suggestions matching the active command line."""
    has_trailing_space = current_line.endswith(" ")
    trimmed = current_line.strip()
    todos = get_local_todos()
    verbs = [
        "add", "ls", "done", "undone", "focus", "edit", "subtask", "add-sub",
        "rm", "delete", "giveup", "history", "overdue", "revive", "rv", "streak", "freeze", "mercy",
        "plan", "standup", "routine", "note", "show", "stats", "retro", "calendar",
        "theme", "top", "watch", "link", "unlink", "code", "sync", "sound", "config", "export", "import", "help", "clear", "undo", "pair"
    ]

    if not trimmed:
        return json.dumps(verbs)

    tokens = trimmed.split()
    if len(tokens) == 1 and not has_trailing_space:
        prefix = tokens[0].lower()
        matches = [v for v in verbs if v.startswith(prefix)]
        return json.dumps(matches)

    verb = tokens[0].lower()
    last_token = "" if has_trailing_space else tokens[-1]

    if verb in ("help", "h"):
        names = sorted(set(list(HELP_EXAMPLES) + ["clear", "undone", "subtask"]))
        return json.dumps([n for n in names if n.startswith(last_token.lower())])

    if verb == "config":
        if len(tokens) >= 2 and (len(tokens) > 2 or has_trailing_space):
            values = {
                "focus.noise": ["brown", "pink", "white", "tick", "off"],
                "notifications": ["on", "off", "test"],
                "max.tasks": ["off", "default", "3", "4", "5", "6"],
                "email": ["verify", "digest", "off"],
                "animations": ["on", "off"], "retro": ["on", "off"], "sound": ["on", "off", "test"],
            }.get(tokens[1].lower(), [])
            return json.dumps([v for v in values if v.startswith(last_token.lower())])
        keys = ["retention", "theme", "focus.step", "focus.noise", "max.tasks", "sound", "fontsize",
                "animations", "retro", "notifications", "email"]
        matches = [k for k in keys if k.startswith(last_token)]
        return json.dumps(matches)

    if verb in ("routine", "routines"):
        if len(tokens) == 1 or (len(tokens) == 2 and not has_trailing_space):
            return json.dumps([s for s in ("add", "ls", "rm") if s.startswith(last_token.lower())])
        if tokens[1].lower() in ("rm", "del", "delete", "remove"):
            ids = [str(r.get("id")) for r in get_routines()]
            return json.dumps([i for i in ids if i.lower().startswith(last_token.lower())])
        return json.dumps([])

    if verb == "plan":
        options = ["show", "clear"] if len(tokens) == 1 or (len(tokens) == 2 and not has_trailing_space) else []
        ids = [t["id"] for t in todos if not t.get("done")]
        return json.dumps([c for c in options + ids if c.startswith(last_token)])

    if verb == "focus" and len(tokens) >= 2 and tokens[-1 if has_trailing_space else -2].lower() in ("--noise", "-noise", "-n"):
        return json.dumps([n for n in ("brown", "pink", "white", "tick", "off") if n.startswith(last_token.lower())])

    if verb in ("theme", "colors", "themes"):
        theme_names = ["classic", "matrix", "cyberpunk", "dracula", "nord", "monokai", "solarized"]
        matches = [th for th in theme_names if th.startswith(last_token)]
        return json.dumps(matches)

    if verb in ("revive", "rv", "mercy"):
        indexed = get_indexed_history()
        candidates = []
        for h_tag, d_str, t in indexed:
            candidates.append(h_tag)
            try:
                candidates.append(str(int(d_str.split("-")[2])))
            except Exception:
                pass
            candidates.append(str(t.get("id")))
        # Deduplicate candidates preserving order
        unique_c = []
        for c in candidates:
            if c not in unique_c:
                unique_c.append(c)
        matches = [c for c in unique_c if c.lower().startswith(last_token.lower())]
        return json.dumps(matches)

    # Task notes and details: task IDs only for 'note', tasks and subtasks for 'show'
    if verb in ("note", "notes"):
        return json.dumps([t["id"] for t in todos if t["id"].startswith(last_token)])

    # Task ID & Subtask ID completion for 'done', 'undone', 'focus', 'edit', 'subtask', 'add-sub', 'rm', 'delete', and aliases
    if verb in ("done", "undone", "focus", "edit", "subtask", "add-sub", "rm", "delete", "giveup", "show",
                "d", "u", "f", "e", "s"):
        candidates = []
        if verb in ("focus", "f"):
            candidates.append("step")
        for t in todos:
            if verb == "giveup" and t.get("done"):
                continue
            candidates.append(t["id"])
            for s in t.get("subtasks", []):
                if verb == "giveup" and s.get("done"):
                    continue
                candidates.append(s["id"])
        matches = [c for c in candidates if c.startswith(last_token)]
        return json.dumps(matches)

    return json.dumps([])


def get_open_ids_json(verb: str = "done") -> str:
    """IDs the mobile bar offers as one-tap buttons after 'done' / 'focus' (open items only)."""
    ids = []
    for t in get_local_todos():
        if t.get("done"):
            continue
        ids.append(str(t["id"]))
        for s in t.get("subtasks", []):
            if not s.get("done"):
                ids.append(str(s["id"]))
    return json.dumps(ids[:12])


def check_midnight_wipe() -> int:
    """Invoked by JS clock monitor to check if a new day has arrived."""
    return purge_expired_tasks()


def get_welcome_message() -> str:
    """Shown once, on the first visit in the browser. Stacks on narrow (phone) screens."""
    rows = [
        ("add Finish report by 5pm for 45m", "add a task"),
        ("ls", "see your list"),
        ("done 1", "tick off task 1"),
        ("help", "all commands ('help add' for examples)"),
        ("guide", "how PyTodo works and how to use it well (PDF)"),
    ]
    width = get_terminal_width()
    cmd_w = max(len(c) for c, _ in rows)
    wide = width > 2 + cmd_w + 2 + max(len(d) for _, d in rows)
    out = [f"{C_B_CYAN}Welcome to PyTodo.{C_RESET}"
           + (" " if width >= 82 else "\n")
           + "Tasks last until midnight, so pick what matters today."]
    for cmd, desc in rows:
        if wide:
            out.append(f"  {C_GREEN}{pad_string(cmd, cmd_w)}{C_RESET}  {C_GRAY}{desc}{C_RESET}")
        else:
            out.append(f"  {C_GREEN}{cmd}{C_RESET}")
            out.append(f"    {C_GRAY}{desc}{C_RESET}")
    if width >= 72:
        out.append(f"{C_GRAY}Tab completes commands and task IDs. Up/Down recalls earlier commands.{C_RESET}")
    else:
        out.append(f"{C_GRAY}Tap 'done' or 'focus' below to pick a task.{C_RESET}")
    return "\n".join(out)
