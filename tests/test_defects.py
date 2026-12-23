"""Журнал брака: приёмка записывает коммит и файлы, defects.py находит правки после неё."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import defects  # noqa: E402
import steps  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]


class DefectsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.realpath(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.put("ROUTE.md", "# Маршрут\n")
        self.commit("Маршрут")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def put(self, name, text):
        with open(os.path.join(self.p, name), "w") as handle:
            handle.write(text)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def accept(self, step):
        with redirect_stdout(io.StringIO()):
            code = steps.record(self.p, "pass", step, "приёмка", {"by": "человек", "note": "принято"})
        self.assertEqual(code, 0)

    def status(self, step):
        report = defects.journal(self.p)
        return next(s for s in report["steps"] if s["step"] == step), report

    def test_acceptance_records_commit_and_pending_files(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        row = steps.rules.gates(self.p)["steps"]["3"]["приёмка"][-1]
        self.assertEqual(len(row["commit"]), 40)
        self.assertEqual(row["files"], ["a.py"])

    def test_untouched_after_step_commit(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        self.commit("Шаг 3: a")  # сохранение принятой работы — не правка
        item, report = self.status("3")
        self.assertEqual(item["status"], "не правили")
        self.assertEqual(report["share_high"], 0)

    def test_later_edit_without_mark(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        self.commit("Шаг 3: a")
        self.put("a.py", "x = 2\n")
        self.commit("Шаг 4: другое")
        item, report = self.status("3")
        self.assertEqual(item["status"], "правка без отметки")
        self.assertEqual((report["defects"], report["unmarked"]), (0, 1))

    def test_marked_defect(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        self.commit("Шаг 3: a")
        self.put("a.py", "x = 2\n")
        self.commit("Исправление a\n\nБрак: шаг 3 — x был не тот")
        item, report = self.status("3")
        self.assertEqual(item["status"], "брак")
        self.assertEqual(report["share_low"], 1.0)

    def test_mark_for_other_step_is_not_this_step(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        self.commit("Шаг 3: a")
        self.put("a.py", "x = 2\n")
        self.commit("Правка\n\nБрак: шаг 31 — другое")
        self.assertEqual(self.status("3")[0]["status"], "правка без отметки")

    def test_accepted_after_commit_uses_step_commits(self):
        self.put("b.py", "y = 1\n")
        self.commit("Шаг 5: b")
        self.accept("5")
        self.put("b.py", "y = 2\n")
        self.commit("Шаг 6: b дальше\n\nБрак: шаг 5 — y")
        item, _ = self.status("5")
        self.assertEqual(item["files"], ["b.py"])
        self.assertEqual(item["status"], "брак")

    def test_route_edits_are_not_defects(self):
        self.put("a.py", "x = 1\n")
        self.accept("3")
        self.commit("Шаг 3: a")
        self.put("ROUTE.md", "# Маршрут\nшаг 3 готов\n")
        self.commit("Журнал")
        self.assertEqual(self.status("3")[0]["status"], "не правили")

    def test_saving_accepted_work_in_two_commits_is_not_an_edit(self):
        self.put("a.py", "x = 1\n")
        self.put("b.py", "y = 1\n")
        self.accept("3")
        self.git("add", "a.py")
        self.git("commit", "-q", "-m", "Шаг 3: a")
        self.commit("Шаг 3: b")
        self.assertEqual(self.status("3")[0]["status"], "не правили")

    def test_edit_hidden_in_the_commit_that_saves_the_rest_is_seen(self):
        """Замер мутантами 12.12.2026: коммит, досохраняющий принятую работу, целиком считался сохранением."""
        self.put("a.py", "x = 1\n")
        self.put("b.py", "y = 1\n")
        self.accept("3")
        self.git("add", "a.py")
        self.git("commit", "-q", "-m", "Шаг 3: a")
        self.put("a.py", "x = 2\n")
        self.commit("Шаг 3: b и правка a\n\nБрак: шаг 3 — x был не тот")
        item, _ = self.status("3")
        self.assertEqual((item["status"], item["defects"][0]["files"]), ("брак", ["a.py"]))

    def test_step_files_stop_at_the_acceptance_commit(self):
        self.put("b.py", "y = 1\n")
        self.commit("Шаг 5: b")
        self.accept("5")
        self.put("c.py", "z = 1\n")
        self.commit("Шаг 5: дополнение после приёмки")
        self.assertEqual(self.status("5")[0]["files"], ["b.py"])

    def test_step_is_read_from_the_title_not_the_body(self):
        self.put("b.py", "y = 1\n")
        self.commit("Шаг 5: b")
        self.put("c.py", "z = 1\n")
        self.commit("Другое\n\nсвязано с шаг 5")
        self.accept("5")
        self.assertEqual(self.status("5")[0]["files"], ["b.py"])

    def test_broken_gates_is_a_message_not_a_traceback(self):
        os.mkdir(os.path.join(self.p, "route"))
        self.put("route/gates.json", "{bad")
        script = os.path.abspath(defects.__file__)
        for flags in ([], ["--json"]):
            with self.subTest(flags=flags):
                run = subprocess.run([sys.executable, script, self.p, *flags],
                                     capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 1)
                self.assertNotIn("Traceback", run.stdout + run.stderr)
                self.assertIn("Не сделано: route/gates.json не читается (", run.stdout)
                self.assertIn("— восстанови файл из гита", run.stdout)


if __name__ == "__main__":
    unittest.main()
