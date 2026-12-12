"""Переходы шагов: route/gates.json пишет только steps.record и только по правилам.

Правила, которые закрепляются (правило 3 docs/TESTING.md — сработать / граница / не сработать):
кто проверял; решение человека — его словами; отчёт — непустой файл внутри проекта; ревью,
аудит и приёмка — только по подписанному и не изменённому отчёту с тем же итогом; аудит — с показом;
три возврата подряд — эскалация; приёмка запоминает коммит и несохранённые файлы (свидетель — git).
Где нужна подпись (~/.provodnik, путь считается при импорте) — отдельный процесс с подменённым HOME.
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
import steps  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
ROLE_VAR = "PROVODNIK_" + "ROLE"
ROUTE = """# Маршрут

| № | Шаг | Кто | Статус | Проверка |
|---|---|---|---|---|
| 3 | Вход | строитель | готово | наблюдатель |
| 4 | Выход | строитель | в работе | — |
"""


class Stand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.base, "home")
        os.makedirs(self.home)
        self.p = os.path.join(self.base, "proj")
        os.makedirs(self.p)
        self.put("ROUTE.md", ROUTE)
        self.put("report.md", "Отчёт: всё проверено.\n")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, rel, text, project=None):
        path = os.path.join(project or self.p, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def record(self, result, step, kind, **opt):
        with redirect_stdout(io.StringIO()):
            return steps.record(self.p, result, step, kind, opt)

    def history(self, step, kind):
        with open(os.path.join(self.p, "route", "gates.json")) as handle:
            return json.load(handle)["steps"][step][kind]

    def no_gates(self):
        return not os.path.exists(os.path.join(self.p, "route", "gates.json"))

    # отдельный процесс со своим HOME: подпись и программа steps.py
    def env(self):
        env = {k: v for k, v in os.environ.items() if k != ROLE_VAR}
        env["HOME"] = self.home
        return env

    def sign(self, rel, verdict="pass", role="code-reviewer"):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import sign; "
                "sign.stamp(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5])")
        subprocess.run([sys.executable, "-c", code, SCRIPTS, self.p, rel, role, verdict],
                       check=True, capture_output=True, env=self.env(), timeout=30)

    def steps_py(self, *args):
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "steps.py"), *args],
                             capture_output=True, text=True, env=self.env(), timeout=30)
        self.assertNotIn("Traceback", out.stderr, out.stderr)
        return out


class RecordTests(Stand):
    # --- кто проверял
    def test_unknown_check_and_missing_checker_are_refused(self):
        for kind, opt in (("тест", {"by": "человек", "note": "да"}), ("наблюдатель", {"report": "report.md"}),
                          ("наблюдатель", {"by": "", "report": "report.md"})):
            with self.subTest(kind=kind, opt=opt):
                with self.assertRaises(ValueError):
                    self.record("pass", "3", kind, **opt)
        self.assertTrue(self.no_gates())

    def test_human_decision_needs_his_words(self):
        with self.assertRaises(ValueError):
            self.record("pass", "3", "ревью", by="человек")
        self.assertTrue(self.no_gates())
        self.assertEqual(self.record("pass", "3", "ревью", by="человек", note="принимаю как есть"), 0)
        row = self.history("3", "ревью")[-1]
        self.assertEqual((row["result"], row["by"], row["note"]), ("pass", "человек", "принимаю как есть"))
        self.assertNotIn("report", row)

    # --- отчёт: файл внутри проекта и не пустой
    def test_checker_needs_a_report(self):
        with self.assertRaises(ValueError):
            self.record("pass", "3", "наблюдатель", by="observer")
        self.assertTrue(self.no_gates())

    def test_report_inside_project_is_recorded_relative(self):
        self.put("route/reviews/o.md", "Ответ наблюдателя.\n")
        self.record("pass", "3", "наблюдатель", by="observer", report="./route/../route/reviews/o.md")
        self.assertEqual(self.history("3", "наблюдатель")[-1]["report"], "route/reviews/o.md")

    def test_report_outside_project_is_refused(self):
        sibling = self.put("r.md", "чужой отчёт\n", project=os.path.join(self.base, "proj-other"))
        outside = self.put("r.md", "чужой отчёт\n", project=self.base)
        os.symlink(outside, os.path.join(self.p, "link.md"))
        for report in ("../proj-other/r.md", sibling, "../r.md", "link.md", "."):
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    self.record("pass", "3", "наблюдатель", by="observer", report=report)
        self.assertTrue(self.no_gates())

    def test_missing_or_empty_report_is_refused(self):
        self.put("empty.md", "")
        for report in ("empty.md", "nothing.md"):
            with self.subTest(report=report):
                with self.assertRaises(ValueError):
                    self.record("pass", "3", "наблюдатель", by="observer", report=report)
        self.put("one.md", "x")
        self.assertEqual(self.record("pass", "3", "наблюдатель", by="observer", report="one.md"), 0)

    # --- история и эскалация
    def test_records_are_appended_not_replaced(self):
        self.record("return", "3", "наблюдатель", by="observer", report="report.md")
        self.record("pass", "3", "наблюдатель", by="observer", report="report.md")
        self.record("pass", "31", "наблюдатель", by="observer", report="report.md")
        self.assertEqual([r["result"] for r in self.history("3", "наблюдатель")], ["return", "pass"])
        self.assertEqual(len(self.history("31", "наблюдатель")), 1)

    def test_third_return_in_a_row_escalates(self):
        codes = [self.record("return", "3", "наблюдатель", by="observer", report="report.md") for _ in range(3)]
        self.assertEqual(codes, [0, 0, 2])

    def test_pass_between_returns_resets_escalation(self):
        for result in ("return", "return", "pass", "return", "return"):
            code = self.record(result, "3", "наблюдатель", by="observer", report="report.md")
        self.assertEqual(code, 0)
        self.assertEqual(self.record("return", "3", "наблюдатель", by="observer", report="report.md"), 2)

    def test_broken_gates_file_is_not_overwritten(self):
        path = self.put("route/gates.json", "{битый")
        with self.assertRaises(ValueError):
            self.record("pass", "3", "наблюдатель", by="observer", report="report.md")
        with open(path) as handle:
            self.assertEqual(handle.read(), "{битый")

    # --- приёмка запоминает, что именно приняли (свидетель — настоящий git)
    def test_acceptance_records_head_and_unsaved_files(self):
        self.git("init", "-q", "-b", "main")
        self.put("a.py", "x = 1\n")
        self.put("old.py", "y = 1\n")
        self.put("z.py", "z = 1\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "init")
        head = subprocess.run(GIT + ["-C", self.p, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        self.put("a.py", "x = 2\n")                       # первая строка porcelain начинается с пробела
        self.git("mv", "old.py", "new.py")                # переименование: старое имя не нужно,
        self.put("z.py", "z = 2\n")                       # а запись следом за ним — нужна
        self.put("b", "имя в одну букву\n")               # граница длины записи porcelain
        self.put("дом/план работ.md", "текст\n")          # кириллица и пробел без кавычек git
        self.put("route/notes.md", "журнал\n")            # маршрут не в счёт
        self.put("routes.md", "не маршрут\n")             # граница: только папка route/
        self.put("ROUTE.md", ROUTE + "\nправка\n")
        self.record("pass", "3", "приёмка", by="человек", note="принято")
        row = self.history("3", "приёмка")[-1]
        self.assertEqual(row["commit"], head)
        self.assertEqual(row["files"], ["a.py", "b", "new.py", "routes.md", "z.py", "дом/план работ.md"])

    def test_returned_acceptance_does_not_record_files(self):
        self.record("return", "3", "приёмка", by="человек", note="не то")
        self.assertNotIn("files", self.history("3", "приёмка")[-1])

    # --- список переходов: код выхода читает проверялка
    def test_list_fails_while_done_step_has_no_passed_check(self):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(steps.show(self.p), 1)
        self.record("pass", "3", "наблюдатель", by="observer", report="report.md")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(steps.show(self.p), 0)


class SignedReportTests(Stand):
    """Ревью, аудит и приёмка — только по подписанному отчёту (подпись ставит sign.py)."""

    def setUp(self):
        super().setUp()
        self.rel = "route/reviews/r.md"
        self.put(self.rel, "Находок нет.\nИТОГ: pass\n")

    def test_signed_report_passes(self):
        self.sign(self.rel)
        out = self.steps_py("pass", self.p, "3", "ревью", "--by", "code-reviewer", "--report", self.rel)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual(self.history("3", "ревью")[-1]["report"], self.rel)

    def test_unsigned_or_edited_report_is_refused(self):
        out = self.steps_py("pass", self.p, "3", "ревью", "--by", "code-reviewer", "--report", self.rel)
        self.assertEqual(out.returncode, 1, "неподписанный отчёт принят")
        self.sign(self.rel)
        self.put(self.rel, "Находок нет.\nИТОГ: pass\n\n(дописано строителем)\n")
        for kind in ("ревью", "аудит", "приёмка"):
            with self.subTest(kind=kind):
                out = self.steps_py("return", self.p, "3", kind, "--by", "code-reviewer", "--report", self.rel)
                self.assertEqual(out.returncode, 1, f"{kind}: правленый после подписи отчёт принят")
        self.assertTrue(self.no_gates())

    def test_observer_needs_no_signature(self):
        out = self.steps_py("pass", self.p, "3", "наблюдатель", "--by", "observer", "--report", self.rel)
        self.assertEqual(out.returncode, 0, out.stdout)

    def test_signed_report_of_another_project_is_refused(self):
        other = os.path.join(self.base, "other")
        self.put("ROUTE.md", ROUTE, project=other)
        self.put(self.rel, "Находок нет.\nИТОГ: pass\n", project=other)
        self.sign(self.rel)  # подписан в proj, а запись — в other
        out = self.steps_py("pass", other, "3", "ревью", "--by", "code-reviewer", "--report", self.rel)
        self.assertEqual(out.returncode, 1)

    def test_audit_pass_needs_show_inside_project(self):
        self.sign(self.rel, role="auditor")
        args = ("pass", self.p, "3", "аудит", "--by", "auditor", "--report", self.rel)
        self.assertEqual(self.steps_py(*args).returncode, 1, "аудит без показа принят")
        self.put("../shot.png", "png")
        self.assertEqual(self.steps_py(*args, "--show", "../shot.png").returncode, 1, "показ вне проекта принят")
        self.assertTrue(self.no_gates())
        self.put("route/show/shot.png", "png")
        self.assertEqual(self.steps_py(*args, "--show", "route/show/shot.png").returncode, 0)
        self.assertEqual(self.history("3", "аудит")[-1]["show"], "route/show/shot.png")

    def test_audit_return_needs_no_show(self):
        self.sign(self.rel, verdict="return", role="auditor")
        out = self.steps_py("return", self.p, "3", "аудит", "--by", "auditor", "--report", self.rel)
        self.assertEqual(out.returncode, 0, out.stdout)

    def test_report_that_returned_work_cannot_pass_the_step(self):
        """Обход: ревьюер вернул работу (подписано «return»), строитель записывает pass с тем же отчётом."""
        self.put(self.rel, "HIGH: дыра.\nИТОГ: return\n")
        self.sign(self.rel, verdict="return")
        out = self.steps_py("pass", self.p, "3", "ревью", "--by", "code-reviewer", "--report", self.rel)
        self.assertEqual(out.returncode, 1, "отчёт с итогом return засчитан как pass: " + out.stdout)
        self.assertTrue(self.no_gates())

    def test_step_needs_route(self):
        os.remove(os.path.join(self.p, "ROUTE.md"))
        out = self.steps_py("pass", self.p, "3", "ревью", "--by", "человек", "--note", "да")
        self.assertEqual(out.returncode, 1)
        self.assertTrue(self.no_gates())


class NeedTests(Stand):
    """steps.py need: список проектов в ~/.claude/provodnik/projects.json читает хук начала сессии."""

    def known(self):
        with open(os.path.join(self.home, ".claude", "provodnik", "projects.json")) as handle:
            return json.load(handle)

    def test_scan_finds_projects_two_levels_deep(self):
        root = os.path.join(self.base, "work")
        for rel in ("a", "b/c", "d/e/f"):
            self.put("ROUTE.md", "# М\n", project=os.path.join(root, rel))
        self.assertEqual(self.steps_py("need", "--scan", root).returncode, 0)
        self.assertEqual(self.known(), [os.path.join(root, "a"), os.path.join(root, "b", "c")])

    def test_forget_removes_only_that_project(self):
        state = os.path.join(self.home, ".claude", "provodnik")
        os.makedirs(state)
        with open(os.path.join(state, "projects.json"), "w") as handle:
            json.dump(["/srv/a", "/srv/b"], handle)
        self.steps_py("need", "--forget", "/srv/a")
        self.assertEqual(self.known(), ["/srv/b"])


if __name__ == "__main__":
    unittest.main()
