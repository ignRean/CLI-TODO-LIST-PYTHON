"""Where the app runs: the browser (Pyodide `js` module) or a normal terminal (local_runtime).

Every other module reads `runtime.window` / `runtime.supabaseClient` at call time, so they
can be swapped in one place (tests do this through `main.window = ...`).
"""

try:
    from js import window, supabaseClient
except ImportError:
    # Running under plain CPython (terminal), not Pyodide: use the file-backed
    # storage and terminal bridge from local_runtime.py.
    try:
        from .local_runtime import LocalWindow
        window = LocalWindow()
    except ImportError:
        window = None
    supabaseClient = None
