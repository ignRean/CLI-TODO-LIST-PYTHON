"""
Local (non-browser) runtime for PyTodo.

main.py was written for the browser, where it talks to `window.localStorage`
and a JavaScript `PyTodoBridge`. When main.py runs under plain CPython there is
no `js` module, so this file provides drop-in stand-ins:

  * LocalStorage  - a JSON file on disk (default ~/.pytodo/data.json,
                    override with the PYTODO_HOME environment variable)
  * LocalBridge   - terminal versions of the bridge calls (terminal width,
                    focus timer, live dashboard, JSON export, cloud sync)

Cloud sync talks to the same Supabase RPC functions as the web app, so a
laptop terminal and a phone can share one pairing code.
"""

import asyncio
import json
import os
import re
import shlex
import shutil
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import date

DEFAULT_SUPABASE_URL = "https://hbmjlfdvrjmmqufbtieb.supabase.co"
DEFAULT_SUPABASE_KEY = "sb_publishable_hRyByLQBULkR7wBZ3i9pVA_i6420Yqs"

# The user guide PDF sits next to main.py (built by scripts/build_guide.py).
GUIDE_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "guide.pdf")
GUIDE_URL = "https://pytodo.netlify.app/guide.pdf"

_COLOR_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def data_dir() -> str:
    return os.path.abspath(os.path.expanduser(os.environ.get("PYTODO_HOME") or "~/.pytodo"))


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
class LocalStorage:
    """localStorage-compatible key/value store backed by one JSON file.

    Writes are atomic (temp file + rename) so a crash can't corrupt the data.
    Errors are raised, not hidden, so callers can report failed saves.
    """

    def __init__(self, path: str | None = None):
        self.path = path or os.path.join(data_dir(), "data.json")
        self._cache: dict | None = None

    def _load(self) -> dict:
        if self._cache is None:
            try:
                with open(self.path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                self._cache = data if isinstance(data, dict) else {}
            except FileNotFoundError:
                self._cache = {}
            except (OSError, ValueError) as err:
                # Keep the unreadable file for inspection instead of overwriting it.
                backup = self.path + ".corrupt"
                try:
                    os.replace(self.path, backup)
                except OSError:
                    pass
                print(f"[!] Could not read {self.path} ({err}); moved it to {backup}", file=sys.stderr)
                self._cache = {}
        return self._cache

    def _flush(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".data-", suffix=".json", dir=os.path.dirname(self.path))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self._cache, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def getItem(self, key):
        return self._load().get(str(key))

    def setItem(self, key, value):
        self._load()[str(key)] = str(value)
        self._flush()

    def removeItem(self, key):
        if self._load().pop(str(key), None) is not None:
            self._flush()

    def clear(self):
        self._cache = {}
        self._flush()


# ---------------------------------------------------------------------------
# Supabase RPC client (stdlib only)
# ---------------------------------------------------------------------------
def _rpc(fn: str, params: dict, timeout: float = 8.0):
    url = (os.environ.get("PYTODO_SUPABASE_URL") or DEFAULT_SUPABASE_URL).rstrip("/")
    key = os.environ.get("PYTODO_SUPABASE_KEY") or DEFAULT_SUPABASE_KEY
    req = urllib.request.Request(
        f"{url}/rest/v1/rpc/{fn}",
        data=json.dumps(params).encode("utf-8"),
        method="POST",
        headers={
            "apikey": key,
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return (json.loads(body) if body else None), None
    except urllib.error.HTTPError as err:
        try:
            detail = json.loads(err.read().decode("utf-8"))
            msg = detail.get("message") or str(detail)
        except Exception:
            msg = f"HTTP {err.code}"
        return None, msg
    except Exception as err:  # network down, DNS, timeout...
        return None, str(err) or err.__class__.__name__


async def _rpc_async(fn: str, params: dict):
    return await asyncio.to_thread(_rpc, fn, params)


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------
def _file_uri(path: str) -> str:
    from pathlib import Path
    return Path(path).resolve().as_uri()


class LocalBridge:
    def __init__(self, storage: LocalStorage):
        self._storage = storage
        self.sync_requested = False
        self.dashboard_frame = None  # set by run() to main.get_dashboard_frame
        self.focus_recorder = None   # set by run() to main.record_focus_time

    # --- questions in the middle of a command (rm's "I quit", freeze, plan) ---
    def canAsk(self):
        return _stdin_is_keyboard()

    async def askLine(self, prompt):
        text = str(prompt)
        if not _USE_COLOR:
            text = _COLOR_RE.sub("", text)
        try:
            return input(text)
        except (EOFError, KeyboardInterrupt):
            _write("\n")
            return None

    def getTimeZone(self):
        """IANA zone name (e.g. 'Europe/Berlin') when the system exposes one, else None."""
        tz = os.environ.get("TZ", "")
        if "/" in tz:
            return tz.lstrip(":")
        try:
            target = os.path.realpath("/etc/localtime")
            if "zoneinfo/" in target:
                return target.split("zoneinfo/", 1)[1]
        except OSError:
            pass
        return None

    # --- environment ---
    def getLocalISODate(self):
        return date.today().isoformat()

    def openUrl(self, url):
        """Opens the guide in the default PDF viewer / browser: the local copy when it's
        there, otherwise the hosted one. False when no viewer could be started."""
        target = GUIDE_URL
        if str(url) == "guide.pdf" and os.path.isfile(GUIDE_FILE):
            target = _file_uri(GUIDE_FILE)
        elif str(url).startswith(("http://", "https://")):
            target = str(url)
        try:
            return bool(webbrowser.open(target))
        except Exception:
            return False

    def getTerminalCols(self):
        return shutil.get_terminal_size((80, 24)).columns

    # --- settings kept in the same storage file ---
    def _get(self, key, default):
        val = self._storage.getItem(key)
        return default if val is None else val

    def getTheme(self):
        return self._get("py_todo_theme", "classic")

    def setTheme(self, name):
        self._storage.setItem("py_todo_theme", str(name))

    def getRetentionDays(self):
        return int(self._get("py_todo_retention_days", 3))

    def setRetentionDays(self, days):
        self._storage.setItem("py_todo_retention_days", str(int(days)))

    def getFocusStep(self):
        return int(self._get("py_focus_step_sec", 300))

    def setFocusStep(self, sec):
        self._storage.setItem("py_focus_step_sec", str(int(sec)))

    def isSoundEnabled(self):
        return self._get("py_sound_enabled", "true") != "false"

    def setSoundEnabled(self, enabled):
        self._storage.setItem("py_sound_enabled", "true" if enabled else "false")

    def playSound(self, _sound_type=None):
        if sys.stdout.isatty() and self.isSoundEnabled() and _sound_type in ("done", "complete", "alarm"):
            sys.stdout.write("\a")

    # --- sync state ---
    def setPairingCode(self, _code):
        pass  # main.py already stores the code in localStorage

    def setSyncStatus(self, _status):
        pass

    def triggerBackgroundSync(self):
        self.sync_requested = True

    # --- export ---
    def downloadJSON(self, filename, content):
        path = os.path.abspath(filename)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        print(f"Saved backup to {path}")

    def downloadFile(self, filename, content, _mime=None):
        path = os.path.abspath(os.path.basename(str(filename)))
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(content)
        print(f"Saved {path}")

    # --- interactive modes ---
    def enterDashboardMode(self, _is_full=False):
        if not self.dashboard_frame:
            raise RuntimeError("dashboard unavailable")
        try:
            while True:
                frame = self.dashboard_frame()
                _write("\x1b[H\x1b[2J" + frame + "\n\x1b[90m(Ctrl+C to exit)\x1b[0m\n")
                time.sleep(1)
        except KeyboardInterrupt:
            _write("\n")

    def enterFocusMode(self, payload):
        data = json.loads(payload) if isinstance(payload, str) else dict(payload)
        total = int(data.get("duration_sec") or 1500)
        remaining = total
        title = data.get("title") or "Focus"
        started = time.monotonic()
        if data.get("noise") not in (None, "", "off"):
            _write("\x1b[90m(Background sound plays in the web app only.)\x1b[0m\n")
        try:
            while remaining > 0:
                m, s = divmod(remaining, 60)
                _write(f"\r\x1b[1;36m[FOCUS]\x1b[0m {title}  \x1b[1m{m:02d}:{s:02d}\x1b[0m  \x1b[90m(Ctrl+C to stop)\x1b[0m  ")
                time.sleep(1)
                remaining -= 1
            _write("\r\x1b[1;32m[✔] Focus session complete.\x1b[0m" + " " * 30 + "\n")
            self.playSound("alarm")
        except KeyboardInterrupt:
            _write("\n\x1b[33m[!] Focus session stopped.\x1b[0m\n")
        finally:
            spent = min(total, int(time.monotonic() - started))
            if self.focus_recorder and data.get("id"):
                try:
                    self.focus_recorder(str(data["id"]), spent)
                except Exception:
                    pass

    # --- cloud (same contract as the JS bridge: JSON string results) ---
    async def supabaseInsertAccount(self, candidate):
        _, err = await _rpc_async("pytodo_create_account", {"p_code": candidate})
        return json.dumps({"error": err})

    async def supabaseCheckAccount(self, code):
        data, err = await _rpc_async("pytodo_account_exists", {"p_code": code})
        rows = [{"pairing_code": code}] if data is True else []
        return json.dumps({"data": rows, "error": err})

    async def supabaseDeleteTombstones(self, pairing_code, tombstones_json):
        ids = json.loads(tombstones_json) if isinstance(tombstones_json, str) else list(tombstones_json)
        _, err = await _rpc_async("pytodo_delete_todos", {"p_code": pairing_code, "p_ids": [str(i) for i in ids]})
        return json.dumps({"error": err})

    async def supabaseFetchTodos(self, pairing_code, today_date):
        data, err = await _rpc_async("pytodo_fetch_todos", {"p_code": pairing_code, "p_since": today_date})
        return json.dumps({"data": data or [], "error": err})

    async def supabaseRpc(self, fn, params_json):
        """Any RPC function, e.g. the email-reminder ones. Returns '{"data", "error"}'."""
        if not re.fullmatch(r"pytodo_[a-z_]+", str(fn)):
            return json.dumps({"data": None, "error": "unknown function"})
        params = json.loads(params_json) if isinstance(params_json, str) else dict(params_json)
        data, err = await _rpc_async(str(fn), params)
        return json.dumps({"data": data, "error": err})

    async def supabaseUpsertTodos(self, batch_json):
        rows = json.loads(batch_json) if isinstance(batch_json, str) else list(batch_json)
        if not rows:
            return json.dumps({"error": None})
        code = rows[0].get("pairing_code")
        if not code or any(r.get("pairing_code") != code for r in rows):
            return json.dumps({"error": "Upsert batch must belong to a single pairing code"})
        for i in range(0, len(rows), 500):
            _, err = await _rpc_async("pytodo_upsert_todos", {"p_code": code, "p_rows": rows[i:i + 500]})
            if err:
                return json.dumps({"error": err})
        return json.dumps({"error": None})


class LocalWindow:
    """Minimal stand-in for the browser `window` object."""

    def __init__(self):
        self.localStorage = LocalStorage()
        self.PyTodoBridge = LocalBridge(self.localStorage)


# ---------------------------------------------------------------------------
# Command-line entry point
# ---------------------------------------------------------------------------
_USE_COLOR = True
RAW_TEXT_VERBS = {"note", "notes", "import"}
NO_SYNC_VERBS = {"help", "h", "guide", "--help", "-h", "sync", "link", "pair", "pairing", "p",
                 "unlink", "code", "config", "clear", "cls", "c", "sound", "theme", "themes", "colors"}


def _stdin_is_keyboard() -> bool:
    """True when someone can type answers. On Windows, isatty() is also True for NUL
    (e.g. 'python main.py rm 1 < NUL' from a script), so ask the console itself."""
    try:
        if not sys.stdin or not sys.stdin.isatty():
            return False
    except (AttributeError, ValueError):
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        import msvcrt
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        mode = ctypes.c_uint32()
        return bool(ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode)))
    except Exception:
        return True


def _write(text: str) -> None:
    if not _USE_COLOR:
        text = _COLOR_RE.sub("", text)
    sys.stdout.write(text)
    sys.stdout.flush()


def _setup_console() -> None:
    global _USE_COLOR
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    _USE_COLOR = sys.stdout.isatty() and not os.environ.get("NO_COLOR")
    if os.name == "nt" and _USE_COLOR:
        os.system("")  # enables ANSI escape handling in the Windows console


async def _quiet_sync(app) -> None:
    if os.environ.get("PYTODO_OFFLINE") or not app.get_pairing_code():
        return
    res = await app.cli_sync([])
    if "complete" not in _COLOR_RE.sub("", res):
        _write(f"\x1b[90m{_COLOR_RE.sub('', res)}\x1b[0m\n")


async def _run_line(app, line: str) -> bool:
    """Runs one command line. Returns False when the REPL should exit."""
    stripped = line.strip()
    if not stripped:
        return True
    verb = stripped.split(None, 1)[0].lower()
    if verb in ("exit", "quit", "q"):
        return False
    if verb in ("--help", "-h"):
        stripped = "help"
        verb = "help"

    bridge = app.window.PyTodoBridge
    if verb not in NO_SYNC_VERBS:
        await _quiet_sync(app)  # pull changes from other devices first
    bridge.sync_requested = False

    result = await app.handle_command(stripped)
    if result == "__CLEAR_SCREEN__":
        _write("\x1b[2J\x1b[H")
    elif result:
        _write(str(result) + "\n")

    if bridge.sync_requested and verb not in NO_SYNC_VERBS:
        bridge.sync_requested = False
        await _quiet_sync(app)  # push this device's changes
    return True


async def _repl(app) -> None:
    _write("\x1b[1mPyTodo\x1b[0m - type 'help' for commands, 'exit' to quit.\n")
    while True:
        try:
            line = input("pytodo > ")
        except (EOFError, KeyboardInterrupt):
            _write("\n")
            return
        if not await _run_line(app, line):
            return


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def run(app, argv: list[str]) -> int:
    """Entry point used by `python main.py ...`."""
    _setup_console()
    app.window.PyTodoBridge.dashboard_frame = app.get_dashboard_frame
    app.window.PyTodoBridge.focus_recorder = app.record_focus_time
    # Since Python 3.11, asyncio.run() replaces Ctrl+C with "cancel the running task", which
    # a blocking input() or the focus/top loops never notice (so the first Ctrl+C was
    # ignored and the second ended in a traceback). A handler of our own keeps the plain
    # behaviour: Ctrl+C raises KeyboardInterrupt right where the program is waiting.
    previous = signal.getsignal(signal.SIGINT)
    try:
        signal.signal(signal.SIGINT, _interrupt)
    except (ValueError, OSError):
        previous = None
    try:
        if not argv:
            asyncio.run(_repl(app))
            return 0
        # The shell has already split the words. Commands that keep their text exactly as
        # typed (note, import) get it back unquoted; the rest are re-quoted for shlex.
        if argv[0].lower() in RAW_TEXT_VERBS:
            line = " ".join(argv)
        else:
            line = shlex.join(argv)
        asyncio.run(_run_line(app, line))
        return 0
    except KeyboardInterrupt:
        _write("\n")
        return 130
    finally:
        if previous is not None:
            signal.signal(signal.SIGINT, previous)
