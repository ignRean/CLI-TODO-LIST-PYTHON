"""The 'guide' command: opens the user guide PDF (built by scripts/build_guide.py)."""

from .. import runtime
from ..ansi import C_GRAY, C_GREEN, C_RESET, C_YELLOW

GUIDE_URL = "https://pytodo.netlify.app/guide.pdf"


def cli_guide(args):
    """
    Syntax: guide
    Opens the PyTodo user guide (PDF): why PyTodo works the way it does,
    your first five minutes, a daily routine, and a one-page cheat sheet.
    """
    opened = False
    try:
        bridge = runtime.window.PyTodoBridge
        if hasattr(bridge, "openUrl"):
            opened = bool(bridge.openUrl("guide.pdf"))
    except Exception:
        opened = False
    if opened:
        return (f"{C_GREEN}[✔] Opening the PyTodo guide...{C_RESET}\n"
                f"{C_GRAY}If nothing opened, visit {GUIDE_URL}{C_RESET}")
    return (f"{C_YELLOW}[!] Couldn't open the guide here.{C_RESET} "
            f"Read it at {C_GREEN}{GUIDE_URL}{C_RESET}")
