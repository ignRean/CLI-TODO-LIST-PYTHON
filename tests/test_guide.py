"""The `guide` command: opens the user guide PDF in the browser or the terminal."""

import os
import re
import sys
import types

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pytodo import runtime  # noqa: E402
from pytodo.commands import guide as guide_mod  # noqa: E402
from pytodo.commands.guide import GUIDE_URL, cli_guide  # noqa: E402
from pytodo.dispatch import COMMANDS  # noqa: E402
from pytodo.help import cli_help  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def plain(s):
    return ANSI.sub("", str(s))


class OpeningBridge:
    def __init__(self, result=True):
        self.opened = []
        self.result = result

    def openUrl(self, url):
        self.opened.append(url)
        return self.result


@pytest.fixture
def window(monkeypatch):
    def install(bridge):
        win = types.SimpleNamespace(PyTodoBridge=bridge)
        monkeypatch.setattr(runtime, "window", win)
        return bridge
    return install


def test_guide_url_is_the_hosted_pdf():
    assert GUIDE_URL == "https://pytodo.netlify.app/guide.pdf"


def test_guide_opens_pdf_through_bridge(window):
    bridge = window(OpeningBridge())
    out = plain(cli_guide([]))
    assert bridge.opened == ["guide.pdf"]
    assert "Opening the PyTodo guide" in out
    assert GUIDE_URL in out


def test_guide_when_bridge_cannot_open_prints_link(window):
    window(OpeningBridge(result=False))
    out = plain(cli_guide([]))
    assert "couldn't open" in out.lower()
    assert GUIDE_URL in out


def test_guide_with_old_bridge_without_openurl(window):
    window(types.SimpleNamespace())  # cached older JS: no openUrl
    out = plain(cli_guide([]))
    assert GUIDE_URL in out


def test_guide_when_bridge_raises(window):
    class Broken:
        def openUrl(self, url):
            raise RuntimeError("popup blocked")
    window(Broken())
    assert GUIDE_URL in plain(cli_guide([]))


def test_guide_registered_and_help_pdf_routes_to_it(window):
    bridge = window(OpeningBridge())
    assert COMMANDS["guide"] is cli_guide
    out = plain(cli_help(["pdf"]))
    assert bridge.opened == ["guide.pdf"]
    assert GUIDE_URL in out


def test_help_list_and_help_page_mention_guide():
    assert "guide" in plain(cli_help([]))
    page = plain(cli_help(["guide"]))
    assert page.startswith("guide")
    assert "PDF" in page


def test_local_bridge_opens_bundled_file(monkeypatch, tmp_path):
    from pytodo import local_runtime
    pdf = tmp_path / "guide.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    calls = []
    monkeypatch.setattr(local_runtime, "GUIDE_FILE", str(pdf))
    monkeypatch.setattr(local_runtime.webbrowser, "open", lambda url: calls.append(url) or True)
    bridge = local_runtime.LocalBridge(local_runtime.LocalStorage(str(tmp_path / "d.json")))
    assert bridge.openUrl("guide.pdf") is True
    assert calls == [pdf.as_uri()]


def test_local_bridge_falls_back_to_hosted_url(monkeypatch, tmp_path):
    from pytodo import local_runtime
    calls = []
    monkeypatch.setattr(local_runtime, "GUIDE_FILE", str(tmp_path / "missing.pdf"))
    monkeypatch.setattr(local_runtime.webbrowser, "open", lambda url: calls.append(url) or True)
    bridge = local_runtime.LocalBridge(local_runtime.LocalStorage(str(tmp_path / "d.json")))
    assert bridge.openUrl("guide.pdf") is True
    assert calls == [GUIDE_URL]


def test_local_bridge_without_a_browser(monkeypatch, tmp_path):
    from pytodo import local_runtime

    def boom(url):
        raise local_runtime.webbrowser.Error("no browser")
    monkeypatch.setattr(local_runtime.webbrowser, "open", boom)
    bridge = local_runtime.LocalBridge(local_runtime.LocalStorage(str(tmp_path / "d.json")))
    assert bridge.openUrl("guide.pdf") is False


def test_guide_pdf_is_shipped_and_small():
    path = os.path.join(ROOT, "guide.pdf")
    assert os.path.exists(path)
    assert os.path.getsize(path) < 500 * 1024
    with open(path, "rb") as f:
        assert f.read(5) == b"%PDF-"


def test_guide_is_precached_by_service_worker():
    with open(os.path.join(ROOT, "sw.js"), encoding="utf-8") as f:
        assert 'BASE_PATH + "guide.pdf"' in f.read()
