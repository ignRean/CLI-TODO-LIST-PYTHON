"""Settings commands: sound, theme, config (including the web-only toggles)."""

from .. import runtime
from ..ansi import (
    C_BOLD,
    C_B_GREEN,
    C_CYAN,
    C_DIM,
    C_GRAY,
    C_GREEN,
    C_RED,
    C_RESET,
    C_WHITE,
    C_YELLOW,
)
from ..clock import get_local_date_str
from ..storage import (
    DEFAULT_MAX_TASKS,
    get_history_todos,
    get_max_tasks,
    get_retention_days,
    prune_history_retention,
    save_history_todos,
    set_max_tasks,
    set_retention_days,
)
from ..commands.focus import get_focus_noise, handle_focus_noise_command, handle_focus_step_command
from ..commands.reminders import email_command, notifications_command

CONFIG_KEYS = ("retention", "theme", "focus.step", "focus.noise", "max.tasks", "sound", "fontsize",
               "animations", "retro", "notifications", "email")


def handle_max_tasks_command(subargs):
    """config max.tasks [<1-50> | off | default]"""
    current = get_max_tasks()
    if not subargs:
        shown = "off" if current is None else str(current)
        return (f"{C_CYAN}[i] Open-task limit per day:{C_RESET} {shown} "
                f"{C_GRAY}(config max.tasks <1-50>, 'off', or 'default' for {DEFAULT_MAX_TASKS}){C_RESET}")
    raw = subargs[0].lower().strip()
    if raw in ("off", "none", "0", "unlimited", "no"):
        set_max_tasks(None)
        return f"{C_YELLOW}[✔] Open-task limit off: you can add as many tasks as you like.{C_RESET}"
    if raw in ("default", "reset", "on"):
        set_max_tasks(DEFAULT_MAX_TASKS)
        return f"{C_GREEN}[✔] Open-task limit set to {DEFAULT_MAX_TASKS} per day.{C_RESET}"
    try:
        val = int(raw)
    except ValueError:
        return f"{C_RED}Error: Use a number from 1 to 50, or 'off'.{C_RESET}"
    if not 1 <= val <= 50:
        return f"{C_RED}Error: The limit must be between 1 and 50 (or 'off').{C_RESET}"
    set_max_tasks(val)
    return (f"{C_GREEN}[✔] Open-task limit set to {val} per day.{C_RESET} "
            f"{C_GRAY}Adding more is blocked until you finish or give one up ('add ... --force' overrides).{C_RESET}")


def cli_sound(args):
    """
    Syntax: sound [on | off | test]
    Controls 8-bit retro audio synthesizer.
    """
    action = args[0].lower() if args else ""
    if action == "on":
        try:
            runtime.window.PyTodoBridge.setSoundEnabled(True)
            return f"{C_GREEN}[✔] 8-Bit Retro Audio FX enabled.{C_RESET}"
        except Exception:
            return f"{C_GREEN}[✔] Audio FX enabled.{C_RESET}"
    elif action == "off":
        try:
            runtime.window.PyTodoBridge.setSoundEnabled(False)
            return f"{C_GRAY}[○] Audio FX muted.{C_RESET}"
        except Exception:
            return f"{C_GRAY}[○] Audio muted.{C_RESET}"
    elif action == "test":
        try:
            runtime.window.PyTodoBridge.playSound("done")
            return f"{C_CYAN}♫ Playing test retro chime...{C_RESET}"
        except Exception as e:
            return f"{C_RED}Error: {e}{C_RESET}"
    else:
        try:
            state = "ON" if runtime.window.PyTodoBridge.isSoundEnabled() else "OFF"
            return f"{C_CYAN}Audio FX is currently {C_BOLD}{state}{C_RESET}. Type 'sound on', 'sound off', or 'sound test'."
        except Exception:
            return "Type 'sound on' or 'sound off'."


def cli_theme(args):
    """
    Syntax: theme [name]
    Select or switch terminal visual theme.
    Available: classic, matrix, cyberpunk, dracula, nord, monokai, solarized.
    """
    available = ["classic", "matrix", "cyberpunk", "dracula", "nord", "monokai", "solarized"]
    if not args:
        try:
            curr = str(runtime.window.PyTodoBridge.getTheme()).lower()
        except Exception:
            curr = "classic"

        lines = [
            f"{C_BOLD}PyTodo Terminal Color Themes:{C_RESET}"
        ]
        for th in available:
            if th == curr:
                indicator = f"{C_B_GREEN}● [ACTIVE]{C_RESET}"
            else:
                indicator = f"{C_GRAY}○{C_RESET}         "
            lines.append(f"  {indicator} {C_CYAN}{th:<12}{C_RESET}")

        lines.append("")
        lines.append(f"{C_DIM}Switch theme: theme <name> (e.g. theme matrix, theme dracula, theme cyberpunk){C_RESET}")
        return "\n".join(lines)

    target = args[0].lower().strip()
    if target not in available:
        return f"{C_RED}Error: Unknown theme '{target}'. Available themes: {', '.join(available)}{C_RESET}"

    try:
        applied = str(runtime.window.PyTodoBridge.setTheme(target))
        try:
            runtime.window.PyTodoBridge.playSound("theme")
        except Exception:
            pass
        return f"{C_B_GREEN}[✔] Theme switched to '{applied}'. Saved to preferences.{C_RESET}"
    except Exception as e:
        return f"{C_RED}Error applying theme: {str(e)}{C_RESET}"


def cli_config(args):
    """
    Syntax: config [key] [value]
    Manages user and terminal configuration.
    Keys:
      retention <1-7>        (Retention window in days for overdue tasks)
      max.tasks <n|off>      (Open tasks allowed per day, default 6; add --force goes over)
      focus.step [duration]  (Timer increment/decrement step for focus mode)
      focus.noise <type|off> (Focus background sound: brown, pink, white, tick; web app)
      theme <name>           (Select terminal theme)
      fontsize <10-24>       (Text size in the web app; 'config fontsize reset' for default)
      animations <on|off>    (Fades, glows and line-by-line output in the web app)
      retro <on|off>         (Optional CRT look: scanlines, glow, flicker; web app only)
      notifications <on|off|test>  (Alerts 15 min before deadlines and before midnight; with a pairing key also when PyTodo is closed)
      email <address|verify <code>|digest <HH:MM|off>|off>  (Email reminders; needs a pairing key)
    """
    if not args:
        try:
            step_sec = int(runtime.window.PyTodoBridge.getFocusStep())
        except Exception:
            step_sec = 300
        mins = step_sec // 60
        secs = step_sec % 60
        step_fmt = f"{mins}m" if not secs else (f"{mins}m {secs}s" if mins else f"{secs}s")
        ret_days = get_retention_days()
        try:
            curr_theme = str(runtime.window.PyTodoBridge.getTheme())
        except Exception:
            curr_theme = "classic"
        try:
            snd = "on" if runtime.window.PyTodoBridge.isSoundEnabled() else "off"
        except Exception:
            snd = "on"
        try:
            font_line = f"  {C_CYAN}fontsize{C_RESET}    = {C_WHITE}{float(runtime.window.PyTodoBridge.getFontSize()):g}px{C_RESET} (range: 10 - 24)"
        except Exception:
            font_line = None

        cap = get_max_tasks()
        lines = [
            f"{C_BOLD}PyTodo Configuration:{C_RESET}",
            f"  {C_CYAN}retention{C_RESET}   = {C_WHITE}{ret_days} days{C_RESET} (range: 1 - 7 days)",
            f"  {C_CYAN}max.tasks{C_RESET}   = {C_WHITE}{'off' if cap is None else cap}{C_RESET} (open tasks per day)",
            f"  {C_CYAN}theme{C_RESET}       = {C_WHITE}{curr_theme}{C_RESET}",
            f"  {C_CYAN}focus.step{C_RESET}  = {C_WHITE}{step_fmt}{C_RESET} ({step_sec}s)",
            f"  {C_CYAN}focus.noise{C_RESET} = {C_WHITE}{get_focus_noise()}{C_RESET}",
            f"  {C_CYAN}sound{C_RESET}       = {C_WHITE}{snd}{C_RESET}",
        ]
        if font_line:
            lines.append(font_line)
        anim = _web_toggle_value("getAnimations")
        if anim:
            lines.append(f"  {C_CYAN}animations{C_RESET}  = {C_WHITE}{anim}{C_RESET}")
        retro = _web_toggle_value("getRetro")
        if retro:
            lines.append(f"  {C_CYAN}retro{C_RESET}       = {C_WHITE}{retro}{C_RESET} (CRT screen look)")
        try:
            notify = str(runtime.window.PyTodoBridge.getNotifications())
        except Exception:
            notify = ""
        if notify in ("on", "off", "blocked", "unsupported"):
            lines.append(f"  {C_CYAN}notifications{C_RESET} = {C_WHITE}{notify}{C_RESET}")
        lines.append(f"  {C_GRAY}email: 'config email' shows email reminder status{C_RESET}")
        lines += [
            "",
            f"{C_DIM}Usage: config <key> <val> (e.g. config retention 7, config theme matrix){C_RESET}"
        ]
        return "\n".join(lines)

    key = args[0].lower().strip()
    subargs = args[1:]

    if key in ("retention", "retention_days", "retention.days"):
        if not subargs:
            return f"{C_CYAN}[i] Current overdue retention window:{C_RESET} {get_retention_days()} days"
        try:
            val = int(subargs[0])
            if val < 1 or val > 7:
                return f"{C_RED}Error: Retention window must be between 1 and 7 days.{C_RESET}"
            set_retention_days(val)
            today = get_local_date_str()
            history = get_history_todos()
            cleaned, pruned = prune_history_retention(history, val, today)
            save_history_todos(cleaned)
            prune_msg = f" (pruned {pruned} older tasks)" if pruned > 0 else ""
            return f"{C_GREEN}[✔] Overdue retention window set to {val} days{prune_msg}.{C_RESET}"
        except ValueError:
            return f"{C_RED}Error: Invalid retention day count '{subargs[0]}'. Must be integer 1-7.{C_RESET}"

    elif key in ("focus.step", "focus_step", "step"):
        return handle_focus_step_command(subargs)

    elif key in ("focus.noise", "focus_noise", "noise", "focus.sound"):
        return handle_focus_noise_command(subargs)

    elif key in ("max.tasks", "max_tasks", "maxtasks", "max", "limit", "cap"):
        return handle_max_tasks_command(subargs)

    elif key in ("notifications", "notification", "notify", "alerts"):
        return notifications_command(subargs)  # a coroutine: handle_command awaits it

    elif key in ("email", "mail", "e-mail"):
        return email_command(subargs)  # a coroutine: handle_command awaits it

    elif key in ("theme", "color"):
        return cli_theme(subargs)

    elif key in ("sound", "audio"):
        return cli_sound(subargs)

    elif key in ("fontsize", "font", "font.size", "font_size"):
        try:
            current = float(runtime.window.PyTodoBridge.getFontSize())
        except Exception:
            return f"{C_YELLOW}[i] Text size is set by your terminal app here. 'config fontsize' works in the web app.{C_RESET}"
        if not subargs:
            return f"{C_CYAN}[i] Current text size:{C_RESET} {current:g}px (range 10 - 24)"
        raw = subargs[0].lower().replace("px", "").strip()
        if raw in ("reset", "default"):
            raw = "0"
        try:
            val = float(raw)
        except ValueError:
            return f"{C_RED}Error: Text size must be a number between 10 and 24 (or 'reset').{C_RESET}"
        if val != 0 and not (10 <= val <= 24):
            return f"{C_RED}Error: Text size must be between 10 and 24.{C_RESET}"
        new_size = float(runtime.window.PyTodoBridge.setFontSize(val))
        return f"{C_GREEN}[✔] Text size set to {new_size:g}px.{C_RESET}"

    elif key in ("animations", "animation", "anim", "motion"):
        return _web_toggle_command("animations", "getAnimations", "setAnimations", subargs,
                                   on_msg="Animations on: output fades in line by line.",
                                   off_msg="Animations off: output appears instantly.")

    elif key in ("retro", "crt"):
        return _web_toggle_command("retro", "getRetro", "setRetro", subargs,
                                   on_msg="Retro screen on. 'config retro off' to go back.",
                                   off_msg="Retro screen off.")

    else:
        return f"{C_RED}Error: Unknown config key '{key}'. Available keys: {', '.join(CONFIG_KEYS)}{C_RESET}"


def _web_toggle_value(getter: str):
    """'on'/'off' from a web-only bridge setting, or None outside the browser."""
    try:
        val = str(getattr(runtime.window.PyTodoBridge, getter)())
    except Exception:
        return None
    return val if val in ("on", "off") else None


def _web_toggle_command(name, getter, setter, subargs, on_msg, off_msg):
    current = _web_toggle_value(getter)
    if current is None:
        return f"{C_YELLOW}[i] '{name}' only applies to the web app.{C_RESET}"
    if not subargs:
        return f"{C_CYAN}[i] {name}:{C_RESET} {current}  {C_GRAY}(config {name} on|off){C_RESET}"
    choice = subargs[0].lower()
    if choice in ("on", "true", "yes", "1", "enable"):
        choice = "on"
    elif choice in ("off", "false", "no", "0", "disable"):
        choice = "off"
    elif choice == "toggle":
        choice = "off" if current == "on" else "on"
    else:
        return f"{C_RED}Error: Use 'config {name} on' or 'config {name} off'.{C_RESET}"
    getattr(runtime.window.PyTodoBridge, setter)(choice)
    return f"{C_GREEN}[✔] {on_msg if choice == 'on' else off_msg}{C_RESET}"
