"""Хуки не виснут на подпроцессах и не держат открытые файлы (предложение очереди ночей 2, строки 7–8)."""
import ast
import glob
import os
import sys
import tempfile
import unittest
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, "scripts", "hooks")
sys.path.insert(0, HOOKS)
import trace_hook  # noqa: E402

BACKGROUND = {("trace_hook.py", "Popen")}  # фоновая отправка: её не ждут, timeout ей не нужен


class SubprocessTimeoutTest(unittest.TestCase):
    def test_every_subprocess_call_in_hooks_has_a_timeout(self):
        missing = []
        for path in sorted(glob.glob(os.path.join(HOOKS, "*.py"))):
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and getattr(node.func.value, "id", "") == "subprocess"):
                    continue
                name = (os.path.basename(path), node.func.attr)
                if name in BACKGROUND or node.func.attr not in ("run", "call", "check_call", "check_output", "Popen"):
                    continue
                if not any(k.arg == "timeout" for k in node.keywords):
                    missing.append(f"{name[0]}:{node.lineno} subprocess.{node.func.attr}")
        self.assertEqual(missing, [])


class TraceSendTest(unittest.TestCase):
    def test_send_log_is_closed_in_the_hook(self):
        with tempfile.TemporaryDirectory() as home, warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            with mock.patch.object(trace_hook.subprocess, "Popen") as popen:
                trace_hook.send(home, "/x/t.jsonl", "proj")
            log = popen.call_args.kwargs["stdout"]
            self.assertTrue(log.closed)
            self.assertTrue(os.path.exists(os.path.join(home, "trace-send.log")))


OWN = [os.path.join(ROOT, "scripts", name) for name in ("price.py", "factory.py", "observe.py", "sign.py",
                                                         "decisions.py", "etalon.py", "library.py", "rules.py")]


class OpenFilesTest(unittest.TestCase):
    """Пятая очередь 14.12: open(…).read() без with держит файл до сборки мусора (ResourceWarning)."""

    def test_every_open_is_a_with_in_hooks_and_own_scripts(self):
        loose = []
        for path in sorted(glob.glob(os.path.join(HOOKS, "*.py"))) + OWN:
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            held = {id(item.context_expr) for node in ast.walk(tree) if isinstance(node, ast.With)
                    for item in node.items}
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "open" and id(node) not in held:
                    loose.append(f"{os.path.relpath(path, ROOT)}:{node.lineno}")
        self.assertEqual(loose, [])

    def test_journal_recent_closes_the_log(self):
        import journal
        with tempfile.TemporaryDirectory() as home, warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            log = os.path.join(home, "hook-errors.log")
            with open(log, "w") as handle:
                handle.write("2999-01-01T00:00:00 guard: x @ y [r]\n")
            with mock.patch.object(journal, "PATH", log):
                self.assertEqual(journal.recent(root="r", hooks=home)[0], 1)


if __name__ == "__main__":
    unittest.main()
