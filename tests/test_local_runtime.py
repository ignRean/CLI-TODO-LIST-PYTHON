"""Tests for running main.py as a real terminal CLI (local_runtime.py)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from pytodo.local_runtime import LocalStorage  # noqa: E402


def run_cli(home, *args, stdin=None):
    env = dict(os.environ, PYTODO_HOME=home, PYTODO_OFFLINE="1", NO_COLOR="1")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "main.py"), *args],
        input=stdin, capture_output=True, text=True, encoding="utf-8", env=env, timeout=60,
    )
    return proc.returncode, proc.stdout + proc.stderr


class TestLocalStorage(unittest.TestCase):
    def test_roundtrip_and_atomic_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "data.json")
            s = LocalStorage(path)
            self.assertIsNone(s.getItem("k"))
            s.setItem("k", "v")
            self.assertEqual(LocalStorage(path).getItem("k"), "v")
            s.removeItem("k")
            self.assertIsNone(LocalStorage(path).getItem("k"))
            self.assertEqual([f for f in os.listdir(d) if f.startswith(".data-")], [])

    def test_corrupt_file_is_moved_aside_not_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "data.json")
            with open(path, "w") as fh:
                fh.write("{not json")
            s = LocalStorage(path)
            self.assertIsNone(s.getItem("k"))
            self.assertTrue(os.path.exists(path + ".corrupt"))


class TestCliEndToEnd(unittest.TestCase):
    def test_tasks_persist_between_runs(self):
        with tempfile.TemporaryDirectory() as home:
            code, out = run_cli(home, "add", "Write", "report", "for", "30m")
            self.assertEqual(code, 0)
            self.assertIn("Task added", out)

            code, out = run_cli(home, "ls")
            self.assertIn("Write report", out)

            run_cli(home, "done", "1")
            with open(os.path.join(home, "data.json"), encoding="utf-8") as fh:
                todos = json.loads(json.load(fh)["py_pwa_todos"])
            self.assertTrue(todos[0]["done"])

    def test_help_flag(self):
        with tempfile.TemporaryDirectory() as home:
            code, out = run_cli(home, "--help")
            self.assertEqual(code, 0)
            self.assertIn("PyTodo Commands", out)
            self.assertNotIn("\x1b[", out)  # NO_COLOR respected

    def test_interactive_mode(self):
        with tempfile.TemporaryDirectory() as home:
            code, out = run_cli(home, stdin="add Buy milk\nls\nexit\n")
            self.assertEqual(code, 0)
            self.assertIn("Buy milk", out)


if __name__ == "__main__":
    unittest.main()
