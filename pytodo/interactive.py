"""Asking the user a question in the middle of a command (confirmations, the 'plan' wizard).

The web client and the terminal runner each provide two bridge calls:
  * canAsk()        -> True when someone can answer (always in the web app; in a terminal
                       only when input comes from a keyboard, not a pipe)
  * askLine(prompt) -> shows the prompt, waits for one line and returns it, or None if the
                       user cancelled (Ctrl+C / Esc)
Anywhere else (tests, older web clients) can_ask() is False and commands explain the
non-interactive way to do the same thing instead.
"""

import inspect

from . import runtime

YES_WORDS = ("y", "yes", "yep", "sure", "ok")


def can_ask() -> bool:
    try:
        fn = getattr(runtime.window.PyTodoBridge, "canAsk", None)
        return fn is not None and fn() is True
    except Exception:
        return False


async def ask_line(prompt: str):
    """The user's answer as a string, or None if they cancelled or nobody can answer."""
    if not can_ask():
        return None
    try:
        answer = runtime.window.PyTodoBridge.askLine(prompt)
        if inspect.isawaitable(answer):
            answer = await answer
    except Exception:
        return None
    return answer if isinstance(answer, str) else None


async def confirm(prompt: str):
    """True / False for a yes-or-no question, or None if nobody can answer or they cancelled."""
    answer = await ask_line(prompt)
    if answer is None:
        return None
    return answer.strip().lower() in YES_WORDS
