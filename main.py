"""
PyTodo CLI: entry point.

The app itself lives in the `pytodo/` package (see pytodo/__init__.py for a map).
This file gathers its public functions into one namespace, which is what the
web client and the terminal runner use:

  * In the browser, js/boot.js runs `from main import *` inside Pyodide and then
    calls handle_command(), get_dashboard_frame(), etc. by name.
  * In a terminal, `python main.py [command ...]` runs commands (see README).
"""

import sys as _sys
import types as _types

from pytodo import runtime as _runtime
from pytodo.ansi import *  # noqa: F401,F403
from pytodo.text import *  # noqa: F401,F403
from pytodo.clock import *  # noqa: F401,F403
from pytodo.storage import *  # noqa: F401,F403
from pytodo.timeparse import *  # noqa: F401,F403
from pytodo.deadlines import *  # noqa: F401,F403
from pytodo.rules import *  # noqa: F401,F403
from pytodo.interactive import *  # noqa: F401,F403
from pytodo.commands.tasks import *  # noqa: F401,F403
from pytodo.commands.sync import *  # noqa: F401,F403
from pytodo.commands.focus import *  # noqa: F401,F403
from pytodo.commands.dashboard import *  # noqa: F401,F403
from pytodo.commands.settings import *  # noqa: F401,F403
from pytodo.commands.history import *  # noqa: F401,F403
from pytodo.commands.backup import *  # noqa: F401,F403
from pytodo.commands.accountability import *  # noqa: F401,F403
from pytodo.commands.routines import *  # noqa: F401,F403
from pytodo.commands.planning import *  # noqa: F401,F403
from pytodo.commands.notes import *  # noqa: F401,F403
from pytodo.commands.stats import *  # noqa: F401,F403
from pytodo.commands.reminders import *  # noqa: F401,F403
from pytodo.help import *  # noqa: F401,F403
from pytodo.shell import *  # noqa: F401,F403
from pytodo.dispatch import *  # noqa: F401,F403

# The browser bridge, re-exported so `main.window` keeps working.
window = _runtime.window
supabaseClient = _runtime.supabaseClient


class _MainModule(_types.ModuleType):
    """Assigning main.window / main.supabaseClient (tests do) also updates pytodo.runtime,
    which is where every module reads them from."""

    def __setattr__(self, name, value):
        if name in ("window", "supabaseClient"):
            setattr(_runtime, name, value)
        super().__setattr__(name, value)


_sys.modules[__name__].__class__ = _MainModule


# Terminal entry point. Pyodide also runs code as __main__, so skip it in the browser.
if __name__ == "__main__" and _sys.platform != "emscripten":
    from pytodo.local_runtime import run as _run
    _sys.exit(_run(_sys.modules[__name__], _sys.argv[1:]))
