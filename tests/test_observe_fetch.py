"""observe.py --fetch: ветки night/* берутся из origin до чтения; сбой виден в отчёте, нет git — ошибка как раньше."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import observe  # noqa: E402

REFSPEC = "+refs/heads/night/*:refs/remotes/origin/night/*"


class FetchTest(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = os.path.join(tmp.name, "runs")
        os.makedirs(self.out)
        self.fences = os.path.join(tmp.name, "fences.jsonl")
        with open(self.fences, "w", encoding="utf-8"):
            pass
        self.calls = []
        patch = mock.patch.object(observe, "OUT", self.out)
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, fetch, *argv):
        """main с подменённым subprocess.run: fetch — что вернуть (код, stderr) или бросить на git fetch."""
        def fake(command, **options):
            self.calls.append((command, options))
            if command[1] == "fetch":
                if isinstance(fetch, BaseException):
                    raise fetch
                return subprocess.CompletedProcess(command, fetch[0], "", fetch[1])
            return subprocess.CompletedProcess(command, 0, "", "")

        out = io.StringIO()
        with mock.patch.object(observe.subprocess, "run", fake), contextlib.redirect_stdout(out):
            code = observe.main(["--fences", self.fences, "--date", "2000-01-01", *argv])
        return code, out.getvalue()

    def test_timeout_is_a_line_in_the_report(self):
        code, out = self.call(subprocess.TimeoutExpired("git", 60), "--fetch")
        self.assertEqual(code, 0)
        self.assertIn("\nветки не обновлены: таймаут 60 с\n", out)
        with open(os.path.join(self.out, "observer-2000-01-01.md"), encoding="utf-8") as handle:
            self.assertIn("\nветки не обновлены: таймаут 60 с\n", handle.read())
        self.assertEqual([c[1] for c, _ in self.calls], ["fetch", "for-each-ref"])  # разбор идёт дальше

    def test_fetch_command_timeout_and_no_prompt(self):
        code, out = self.call((0, ""), "--fetch", "--print")
        self.assertEqual(code, 0)
        self.assertNotIn("ветки не обновлены", out)
        command, options = self.calls[0]
        self.assertEqual(command, ["git", "fetch", "origin", REFSPEC])
        self.assertEqual(options["timeout"], 60)
        self.assertEqual(options["env"]["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(options["env"].get("PATH"), os.environ.get("PATH"))

    def test_failure_names_the_reason(self):
        said = "warning: x\nfatal: 'origin' does not appear to be a git repository\nfatal: Could not read.\n"
        code, out = self.call((128, said), "--fetch", "--print")
        self.assertEqual(code, 0)
        self.assertIn("\nветки не обновлены: fatal: 'origin' does not appear to be a git repository\n", out)

    def test_silent_failure_names_the_code(self):
        code, out = self.call((1, ""), "--fetch", "--print")
        self.assertEqual(code, 0)
        self.assertIn("\nветки не обновлены: git fetch вышел с кодом 1\n", out)

    def test_no_fetch_without_the_key_or_with_rows(self):
        self.assertEqual(self.call((0, ""), "--print")[0], 0)
        self.assertEqual(self.call((0, ""), "--fetch", "--rows", self.fences, "--print")[0], 0)
        self.assertEqual([c[1] for c, _ in self.calls], ["for-each-ref"])

    def test_without_git_the_error_is_the_same_as_before(self):
        missing = FileNotFoundError(2, "No such file or directory", "git")
        with mock.patch.object(observe.subprocess, "run", side_effect=missing):
            for read in (observe.fetch_nights, observe.branch_rows):
                with self.assertRaises(FileNotFoundError) as caught:
                    read()
                self.assertIs(caught.exception, missing)
        code, out = self.call(missing, "--fetch", "--print")
        self.assertEqual((code, out), (2, f"Не сделано: {missing}\n"))


if __name__ == "__main__":
    unittest.main()
