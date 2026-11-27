"""
PyTodo engine: the Python side of PyTodo CLI.

The same code runs in the browser (inside Pyodide) and in a normal terminal
(`python main.py`). Modules, from the bottom up (each only imports from the ones above it):

    runtime        browser bridge (`window`) or the terminal stand-in (local_runtime)
    ansi           colour codes
    text           cleaning text, on-screen width, truncating, padding
    clock          local date and time
    storage        tasks, history, streak (mercy tokens), daily log, routines, undo,
                   deletion log, midnight rollover and its "new day" notices
    timeparse      "45m", "5pm", "tomorrow 18:00", natural-language task text
    deadlines      deadline badges and urgency colours
    rules          accountability rules: rm grace period, open-task cap (max.tasks)
    interactive    asking the user mid-command (confirmations, the plan wizard)
    commands/      one module per group of commands (tasks, sync, focus, dashboard,
                   settings, history, backup, accountability, routines, planning,
                   notes, stats, reminders)
    help           help pages and "did you mean" suggestions
    shell          helpers the web client calls (Tab completion, welcome text, ...)
    dispatch       COMMANDS table and handle_command()

local_runtime is only used outside the browser (file storage, terminal output, sync over HTTP).
"""
