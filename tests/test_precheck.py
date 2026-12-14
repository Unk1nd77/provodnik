"""tools/precheck.py на подставном репозитории: шаги CI от коммита, копия с ветками и клон без них, уборка."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import precheck  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "user.name=t",
       "-c", "user.email=t@t"]
WORKFLOW = """name: check
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Файл на месте
        run: test -f a.txt
      - name: Без веток ночей
        run: test -z "$(git for-each-ref refs/heads/night refs/remotes/origin/night)"
  night-issue:
    steps:
      - name: Чужое задание
        run: exit 1
"""


class PrecheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.realpath(os.path.join(self.tmp.name, "repo"))
        os.makedirs(os.path.join(self.repo, ".github", "workflows"))
        self.git("init", "-q", "-b", "main")
        self.write(".github/workflows/check.yml", WORKFLOW)
        self.write("a.txt", "a")
        self.git("add", ".")
        self.git("commit", "-qm", "начало")
        temp = os.path.join(self.tmp.name, "temp")
        os.makedirs(temp)
        patcher = mock.patch.object(tempfile, "tempdir", temp)  # копии — внутри теста, их уборка видна
        patcher.start()
        self.addCleanup(patcher.stop)
        self.temp = temp

    def git(self, *args):
        return subprocess.run(GIT + list(args), cwd=self.repo, capture_output=True, text=True, check=True).stdout

    def write(self, rel, text):
        with open(os.path.join(self.repo, rel), "w", encoding="utf-8") as handle:
            handle.write(text)

    def assert_clean(self):
        self.assertEqual(os.listdir(self.temp), [])
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)

    def test_steps_come_from_the_check_job_only(self):
        self.assertEqual([n for n, _ in precheck.ci_steps(WORKFLOW)], ["Файл на месте", "Без веток ночей"])
        with open(os.path.join(ROOT, precheck.WORKFLOW), encoding="utf-8") as handle:
            real = precheck.ci_steps(handle.read())
        self.assertEqual(len(real), 4)
        self.assertIn("unittest discover", real[-1][1])

    def test_green_commit_passes_both(self):
        result = precheck.precheck(self.repo)
        self.assertEqual((result["copy"][0], result["clone"][0]), (True, True))
        self.assertIn("копия 2 из 2, клон без веток 2 из 2 — можно пушить", precheck.say(result)[-1])
        self.assert_clean()

    def test_live_branch_dependency_shows_in_the_copy_not_the_clone(self):
        """Копия видит ветки night/*, клон — нет: тест, зависящий от живых веток, ведёт себя по-разному."""
        self.git("branch", "night/2026-12-14-1")
        result = precheck.precheck(self.repo)
        self.assertEqual((result["copy"][0], result["clone"][0]), (False, True))
        lines = precheck.say(result)
        self.assertIn("— копия: упал шаг «Без веток ночей»", lines)
        self.assertTrue(lines[-1].endswith("НЕ пушить"))
        self.assert_clean()

    def test_uncommitted_change_is_not_checked(self):
        os.remove(os.path.join(self.repo, "a.txt"))  # чужая незакоммиченная правка в общей папке
        result = precheck.precheck(self.repo)
        self.assertTrue(result["copy"][0] and result["clone"][0])
        self.git("rm", "-q", "a.txt")
        self.git("commit", "-qm", "без файла")
        result = precheck.precheck(self.repo)
        self.assertEqual(result["clone"][1][0][:2], ("Файл на месте", False))
        self.assert_clean()

    def test_only_and_rev(self):
        first = self.git("rev-parse", "HEAD").strip()
        self.git("rm", "-q", "a.txt")
        self.git("commit", "-qm", "без файла")
        result = precheck.precheck(self.repo, rev=first, only="clone")
        self.assertEqual((result["rev"], result["copy"], result["clone"][0]), (first, None, True))
        self.assertEqual(precheck.precheck(self.repo, rev="нет-такого")["error"], "нет коммита нет-такого")
        self.assert_clean()

    def test_main_exit_codes(self):
        def run(*args):
            out = io.StringIO()
            with mock.patch.object(precheck, "ROOT", self.repo), contextlib.redirect_stdout(out):
                return precheck.main(list(args)), out.getvalue()
        code, out = run()
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.git("branch", "night/x")
        self.assertEqual(run("--only", "copy")[0], 1)
        self.assertEqual(run("--only", "clone")[0], 0)
        self.assertEqual(run("--rev", "нет")[0], 2)
        self.assertEqual(run("--only", "всё")[0], 2)
        self.assertEqual(run("--rev")[0], 2)
        self.assert_clean()


if __name__ == "__main__":
    unittest.main()
