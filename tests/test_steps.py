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
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
import holdout  # noqa: E402
import sign  # noqa: E402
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


class UnknownStepTests(Stand):
    """Команда steps.py не пишет проверку шагу, которого нет в таблице маршрута."""

    def test_step_must_be_in_the_route(self):
        for result in ("pass", "return"):
            with self.subTest(result=result):
                out = self.steps_py(result, self.p, "99", "ревью", "--by", "человек", "--note", "да")
                self.assertEqual(out.returncode, 1, out.stdout)
                self.assertIn("шага 99 в маршруте нет", out.stdout)
                self.assertTrue(self.no_gates())
        out = self.steps_py("pass", self.p, "3", "ревью", "--by", "человек", "--note", "да")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual(self.history("3", "ревью")[-1]["result"], "pass")

    def test_signed_checks_refuse_unknown_step_before_the_paid_run(self):
        runs = {"sign": (sign, lambda: sign.run(self.p, "code-reviewer", {"step": "99", "task": "проверь правку шага целиком"})),
                "holdout": (holdout, lambda: holdout.accept(self.p, {"step": "99"}))}
        for name, (module, run) in runs.items():
            with self.subTest(program=name), mock.patch.object(module, "run_claude") as claude:
                with self.assertRaisesRegex(ValueError, "шага 99 в маршруте нет"):
                    run()
                claude.assert_not_called()
                self.assertTrue(self.no_gates())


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

    def test_forget_unknown_path_fails_and_keeps_list(self):
        state = os.path.join(self.home, ".claude", "provodnik")
        os.makedirs(state)
        path = os.path.join(state, "projects.json")
        with open(path, "w") as handle:
            json.dump(["/srv/a", "/srv/b"], handle)
        os.utime(path, (1_000_000_000, 1_000_000_000))
        with open(path) as handle:
            before = (handle.read(), os.stat(path).st_mtime_ns)
        out = self.steps_py("need", "--forget", "/srv/нет")
        self.assertEqual(out.returncode, 1)
        self.assertIn("Такого проекта в списке нет: /srv/нет", out.stdout)
        self.assertNotIn("Убран из списка", out.stdout)
        with open(path) as handle:
            self.assertEqual((handle.read(), os.stat(path).st_mtime_ns), before)

    def test_forget_empty_path_fails_and_keeps_list(self):
        state = os.path.join(self.home, ".claude", "provodnik")
        os.makedirs(state)
        path = os.path.join(state, "projects.json")
        with open(path, "w") as handle:
            json.dump(["/srv/a"], handle)
        os.utime(path, (1_000_000_000, 1_000_000_000))
        with open(path) as handle:
            before = (handle.read(), os.stat(path).st_mtime_ns)
        for value in ("", "  "):
            with self.subTest(value=value):
                out = self.steps_py("need", "--forget", value)
                self.assertEqual(out.returncode, 1)
                self.assertIn("Такого проекта в списке нет", out.stdout)
                self.assertNotIn("Ждёт человека", out.stdout)
                with open(path) as handle:
                    self.assertEqual((handle.read(), os.stat(path).st_mtime_ns), before)


class MessagesTests(Stand):
    """Что видит агент: тексты отказов и итогов называют, что делать (мутанты 14.12: выживали тексты)."""

    def out(self, result, step, kind, **opt):
        said = io.StringIO()
        with redirect_stdout(said):
            code = steps.record(self.p, result, step, kind, opt)
        return code, said.getvalue()

    def refused(self, kind="наблюдатель", **opt):
        with self.assertRaises(ValueError) as caught:
            self.record("pass", "3", kind, **opt)
        return str(caught.exception)

    def test_refusals_name_the_fix(self):
        self.assertIn("проверка — одна из: ревью", self.refused("тест", by="x", report="report.md"))
        self.assertIn("назови, кто проверял: --by", self.refused(report="report.md"))
        self.assertIn("решение человека записывается его словами: --note", self.refused(by="человек"))
        self.assertIn("нужен сохранённый ответ проверяющего: --report", self.refused(by="observer"))
        outside = self.put("r.md", "x\n", project=os.path.join(self.base, "other"))
        self.assertEqual(self.refused(by="o", report=outside),
                         f"--report: файл должен лежать в папке проекта — {outside}")
        self.put("empty.md", "")
        self.assertEqual(self.refused(by="o", report="empty.md"), "--report: файла нет или он пустой — empty.md")
        text = self.refused("ревью", by="code-reviewer", report="report.md")
        self.assertIn("отчёт report.md не подписан или изменён после подписи", text)
        self.assertIn("sign.py run <проект> <роль> --task … --step 3 (ревью, аудит)", text)
        self.assertIn("Решение человека — --by человек --note", text)

    def test_pass_return_and_escalation_lines(self):
        self.assertEqual(self.out("pass", "3", "наблюдатель", by="observer", report="report.md"),
                         (0, "Шаг 3: наблюдатель пройдено (observer).\n"))
        for n in (1, 2):
            self.assertEqual(self.out("return", "3", "наблюдатель", by="observer", report="report.md"),
                             (0, f"Шаг 3: наблюдатель вернуло работу, возврат {n} из 3.\n"))
        code, said = self.out("return", "3", "наблюдатель", by="observer", report="report.md")
        self.assertEqual(code, 2)
        self.assertIn("возврат 3 из 3.\nЭСКАЛАЦИЯ: 3 возврата подряд. Не чини в четвёртый раз", said)
        self.assertIn('steps.py pass <проект> 3 наблюдатель --by человек --note "…"', said)

    def test_gates_file_is_readable_json_with_cyrillic_and_newline(self):
        self.record("pass", "3", "ревью", by="человек", note="принято")
        with open(os.path.join(self.p, "route", "gates.json"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.endswith("}\n"))
        self.assertIn('"note": "принято"', text)
        self.assertIn('\n "steps": {', text)  # отступ 1 — файл читает человек
        self.assertRegex(json.loads(text)["steps"]["3"]["ревью"][0]["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")


class ShowTests(Stand):
    """steps.py list: строка на шаг с проверкой и что записано."""

    TABLE = """# Маршрут

| № | Шаг | Кто | Статус | Проверка |
|---|---|---|---|---|
| 1 | Каркас | строитель | готово | ревью+аудит |
| 2 | Без проверки | строитель | готово | — |
| 3 | Сборка | строитель | в работе | ревью |
"""

    def show(self):
        said = io.StringIO()
        with redirect_stdout(said):
            code = steps.show(self.p)
        return code, said.getvalue()

    def test_marks_per_check_and_steps_without_check_are_skipped(self):
        self.put("ROUTE.md", self.TABLE)
        self.record("pass", "1", "ревью", by="человек", note="да")
        self.record("return", "3", "ревью", by="человек", note="нет")
        self.record("return", "3", "ревью", by="человек", note="нет")
        code, said = self.show()
        lines = said.splitlines()
        self.assertEqual(lines[0], "    1  готово              ревью: пройдено (человек); аудит: не было  — Каркас")
        self.assertEqual(lines[1], "    3  в работе            ревью: возврат ×2 (человек)  — Сборка")
        self.assertNotIn("Без проверки", said)
        self.assertEqual(code, 1)  # у шага 1 «готово» без пройденного аудита
        self.assertEqual(lines[2], "Не в порядке:")
        self.assertTrue(lines[3].startswith("  - "))

    def test_all_in_order(self):
        self.put("ROUTE.md", self.TABLE.replace("| ревью+аудит |", "| ревью |"))
        self.record("pass", "1", "ревью", by="человек", note="да")
        code, said = self.show()
        self.assertEqual((code, said.splitlines()[-1]), (0, "Переходы в порядке."))

    def test_table_without_checks_says_so(self):
        self.put("ROUTE.md", "# М\n\n| № | Шаг | Кто | Статус |\n|---|---|---|---|\n| 1 | А | я | готово |\n")
        code, said = self.show()
        self.assertEqual(said.splitlines()[0], "В таблице шагов нет колонки «Проверка» или она пустая: переходы "
                                               "не проверяются.")
        self.assertEqual(code, 0)


class CliTests(Stand):
    """Разбор командной строки steps.py — отдельным процессом."""

    def test_help_and_usage(self):
        for args in (("--help",), ("-h",), ("list", self.p, "-h")):
            out = self.steps_py(*args)
            self.assertEqual((out.returncode, out.stdout.strip()), (0, steps.__doc__.strip()))
        for args in ((), ("pass", self.p, "3"), ("list",), ("что-то", self.p)):
            out = self.steps_py(*args)
            self.assertEqual((out.returncode, out.stdout.strip()), (1, steps.__doc__.strip()), args)

    def test_option_without_value(self):
        out = self.steps_py("pass", self.p, "3", "ревью", "--by")
        self.assertEqual((out.returncode, out.stdout), (1, "Не сделано: у опции --by нет значения\n"))
        self.assertTrue(self.no_gates())

    def test_pass_list_and_refusal_through_the_program(self):
        out = self.steps_py("pass", self.p, "3", "наблюдатель", "--by", "observer", "--report", "report.md")
        self.assertEqual((out.returncode, out.stdout), (0, "Шаг 3: наблюдатель пройдено (observer).\n"))
        out = self.steps_py("list", self.p)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("наблюдатель: пройдено (observer)", out.stdout)
        os.remove(os.path.join(self.p, "ROUTE.md"))
        out = self.steps_py("pass", self.p, "3", "наблюдатель", "--by", "observer", "--report", "report.md")
        self.assertEqual((out.returncode, out.stdout), (1, f"Не сделано: в {self.p} нет ROUTE.md\n"))


class NeedOutputTests(Stand):
    """steps.py need: что ждёт человека, по проектам, и итог."""

    def save_known(self, paths):
        state = os.path.join(self.home, ".claude", "provodnik")
        os.makedirs(state, exist_ok=True)
        with open(os.path.join(state, "projects.json"), "w") as handle:
            json.dump(paths, handle)

    def test_waiting_items_per_project_and_total(self):
        self.put("ROUTE.md", ROUTE.replace("| 4 | Выход | строитель | в работе | — |",
                                           "| 4 | Выход | строитель | ждёт приёмки | — |")
                 + "\n## Понадобится от тебя\n\n- [ ] ключ API\n- [x] уже дал\n")
        quiet = os.path.join(self.base, "quiet")
        self.put("ROUTE.md", "# М\n", project=quiet)
        out = self.steps_py("need", "--scan", self.base)  # временные папки в списке не держатся — даёт --scan
        self.assertEqual(out.returncode, 0)
        self.assertIn(f"\nproj  ({self.p}; маршрут менялся дата неизвестна)\n  • ключ API\n"
                      "  • шаг 4 «Выход» ждёт твоей приёмки\n", out.stdout)
        self.assertNotIn("quiet  (", out.stdout)
        self.assertTrue(out.stdout.rstrip().endswith("Ждёт человека: 2 в 2 известных проектах."))
        self.git("init", "-q")
        self.git("add", "ROUTE.md")
        self.git("commit", "-qm", "маршрут")
        self.assertRegex(self.steps_py("need", "--scan", self.base).stdout, r"маршрут менялся \d{4}-\d\d-\d\d\)")

    def test_no_projects_and_forget_message(self):
        out = self.steps_py("need")
        self.assertEqual((out.returncode, out.stdout.strip()),
                         (0, "Проводник ещё не знает ни одного проекта: steps.py need --scan <папка с проектами>"))
        self.save_known(["/srv/a"])
        out = self.steps_py("need", "--forget", "/srv/a")
        self.assertTrue(out.stdout.startswith("Убран из списка: /srv/a\n"))

    def test_scan_missing_folder_fails_but_empty_folder_does_not(self):
        missing = os.path.join(self.base, "нет-такой")
        out = self.steps_py("need", "--scan", missing)
        self.assertEqual(out.returncode, 1)
        self.assertIn(f"папки нет: {missing}", out.stdout)
        self.assertNotIn("ещё не знает", out.stdout)
        empty = os.path.join(self.base, "empty")
        os.makedirs(empty)
        out = self.steps_py("need", "--scan", empty)
        self.assertEqual((out.returncode, out.stdout.strip()),
                         (0, "Проводник ещё не знает ни одного проекта: steps.py need --scan <папка с проектами>"))



class RoleOfSignatureTests(Stand):
    """Подпись чужой роли не проходит шаг (18.12: отчёт code-reviewer засчитывался как приёмка приёмщика,
    карточка scout — как ревью, critic — как аудит; --by не сверялся с подписью)."""

    ROLES = ("code-reviewer", "security-reviewer", "auditor", "приёмщик", "scout", "critic")
    OWN = {"ревью": ("code-reviewer", "security-reviewer"), "аудит": ("auditor",), "приёмка": ("приёмщик",)}

    def setUp(self):
        super().setUp()
        self.put("route/show/run.txt", "вывод\n")
        self.n = 0

    def signed(self, role, verdict="pass"):
        self.n += 1
        rel = f"route/reviews/{self.n}-{role}.md"
        self.put(rel, f"Отчёт {role}.\nИТОГ: {verdict}\n")
        self.sign(rel, verdict, role=role)
        return rel

    def test_each_role_passes_only_its_own_check(self):
        self.assertEqual(steps.KIND_ROLES, self.OWN)
        for kind, own in self.OWN.items():
            for role in self.ROLES:
                with self.subTest(kind=kind, role=role):
                    rel = self.signed(role)
                    out = self.steps_py("pass", self.p, "3", kind, "--by", role, "--report", rel,
                                        "--show", "route/show/run.txt")
                    if role in own:
                        self.assertEqual(out.returncode, 0, out.stdout)
                        self.assertEqual(self.history("3", kind)[-1]["by"], role)
                    else:
                        self.assertEqual(out.returncode, 1, f"{role} прошёл «{kind}»: {out.stdout}")
                        self.assertIn(f"отчёт подписан ролью «{role}», а «{kind}» записывает только "
                                      + ", ".join(own), out.stdout)
        with open(os.path.join(self.p, "route", "gates.json")) as handle:
            recorded = json.load(handle)["steps"]["3"]
        self.assertEqual({k: [r["by"] for r in v] for k, v in recorded.items()},
                         {"ревью": ["code-reviewer", "security-reviewer"], "аудит": ["auditor"], "приёмка": ["приёмщик"]})

    def test_return_by_another_role_is_refused_too(self):
        rel = self.signed("code-reviewer", "return")
        out = self.steps_py("return", self.p, "3", "приёмка", "--by", "приёмщик", "--report", rel)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertTrue(self.no_gates())

    def test_by_must_name_the_signer(self):
        for kind, role, by in (("ревью", "code-reviewer", "security-reviewer"), ("аудит", "auditor", "code-reviewer"),
                               ("приёмка", "приёмщик", "наблюдатель")):
            with self.subTest(kind=kind, by=by):
                rel = self.signed(role)
                out = self.steps_py("pass", self.p, "3", kind, "--by", by, "--report", rel,
                                    "--show", "route/show/run.txt")
                self.assertEqual(out.returncode, 1, out.stdout)
                self.assertIn(f"--by {by} не совпадает с подписью отчёта {rel} ({role})", out.stdout)
        self.assertTrue(self.no_gates())

    def test_human_and_observer_are_not_affected(self):
        self.assertEqual(self.record("pass", "3", "приёмка", by="человек", note="принимаю сам"), 0)
        self.assertEqual(self.record("pass", "3", "наблюдатель", by="observer", report="report.md"), 0)

    def test_old_records_of_another_role_are_still_read(self):
        """Записи, сделанные до правки, читаются: list и проверка переходов не падают и не меняют записи."""
        rel = self.signed("code-reviewer")
        self.put("ROUTE.md", ROUTE.replace("| готово | наблюдатель |", "| в работе | приёмка |"))
        self.put("route/gates.json", json.dumps({"steps": {"3": {"приёмка": [
            {"result": "pass", "by": "приёмщик", "date": "2026-12-14T05:00", "report": rel}]}}}, ensure_ascii=False))
        out = self.steps_py("list", self.p)
        self.assertNotIn("Traceback", out.stdout + out.stderr)
        self.assertIn("приёмка: пройдено (приёмщик)", out.stdout)
        self.assertEqual(self.history("3", "приёмка")[-1]["by"], "приёмщик", "запись не переписана")
        # проверка переходов (rules.unsigned) такую запись в счёт не берёт — ревью безопасности 18.12, MEDIUM
        self.assertEqual(out.returncode, 1)
        self.assertIn("шаг 3: запись «приёмка» в route/gates.json без подписанного отчёта", out.stdout)
        own = self.signed("приёмщик")
        self.put("route/gates.json", json.dumps({"steps": {"3": {"приёмка": [
            {"result": "pass", "by": "приёмщик", "date": "2026-12-14T05:00", "report": own}]}}}, ensure_ascii=False))
        out = self.steps_py("list", self.p)
        self.assertEqual(out.returncode, 0, "своя роль в старой записи — в порядке: " + out.stdout)

    def test_scout_card_and_role_spelling_do_not_pass(self):
        for role, verdict in (("scout", "card"), ("Code-Reviewer", "pass"), (" code-reviewer", "pass")):
            with self.subTest(role=role, verdict=verdict):
                rel = self.signed(role, verdict)
                out = self.steps_py("pass", self.p, "3", "ревью", "--by", role, "--report", rel)
                self.assertEqual(out.returncode, 1, out.stdout)
        self.assertTrue(self.no_gates())


if __name__ == "__main__":
    unittest.main()
