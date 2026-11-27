"""
Shared pytest setup.

Each test file installs its own fake `js` module (browser window + bridge)
before importing main.py. When pytest runs every file in one process, the
last file imported wins and earlier files end up testing against the wrong
fake window. This conftest remembers which fake `js` module each test file
installed and puts it back before each of that file's tests run.

It also points PYTODO_HOME at a temporary folder so no test can touch the
real ~/.pytodo data file.
"""

import os
import sys
import tempfile

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

os.environ["PYTODO_HOME"] = tempfile.mkdtemp(prefix="pytodo-test-")

_JS_BY_FILE = {}


def pytest_collectreport(report):
    # Called right after a test file has been imported and collected.
    path = str(getattr(report, "fspath", "") or "")
    if path.endswith(".py") and os.path.basename(path).startswith("test_"):
        _JS_BY_FILE[os.path.abspath(path)] = sys.modules.get("js")


@pytest.fixture(autouse=True)
def _restore_file_js_mock(request):
    js = _JS_BY_FILE.get(os.path.abspath(str(request.node.fspath)))
    if js is not None:
        sys.modules["js"] = js
        main = sys.modules.get("main")
        if main is not None:
            if getattr(js, "window", None) is not None:
                main.window = js.window
            main.supabaseClient = getattr(js, "supabaseClient", None)
    # "New day" notices are kept in memory until the next command shows them; a test
    # that only calls enforce_day_rollover() mustn't leave them for the next test.
    storage = sys.modules.get("pytodo.storage")
    if storage is not None:
        storage.pop_notices()
    yield
