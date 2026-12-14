"""tools/runner.py — общее у прогонщиков: границы и тексты, на которых выживали мутанты (замер 14.12, 39 %).

Всё в процессе: команды подменяются функцией run, файлы — во временной папке.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import runner  # noqa: E402


def done(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)

    def put(self, rel, text=""):
        path = os.path.join(self.base, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def read(self, rel):
        with open(os.path.join(self.base, rel)) as handle:
            return handle.read()


class MoneyAndTextTest(unittest.TestCase):
    def test_money(self):
        for text, usd in (("Приёмка. Стоило $0.42.", 0.42), ("Стоило $3.", 3.0), ("Стоило $12.5 всего", 12.5),
                          ("", 0.0), (None, 0.0), ("Стоило 0.42", 0.0), ("стоило $1.", 0.0),
                          ("Стоило $1.2. Стоило $5.", 1.2)):
            with self.subTest(text=text):
                self.assertEqual(runner.money(text), usd)

    def test_route_with_and_without_budget(self):
        text = runner.route("Задача Н", "правка в scripts/", "сделай X", budget="$2.")
        self.assertTrue(text.startswith("# Задача Н\n\nРежим: **Задача**.\n\n**Масштаб:** один человек, "
                                        "правка в scripts/.\n\n**Бюджет:** $2.\n\n**Хорошо, когда:** сделай X\n"))
        self.assertIn("| 1 | сделай X | строитель | аудит+приёмка | в работе |", text)
        self.assertIn(f"тесты — `{runner.TESTS}`", text)
        bare = runner.route("Т", "м", "с")
        self.assertNotIn("Бюджет", bare)
        self.assertIn("**Масштаб:** один человек, м.\n\n**Хорошо, когда:** с\n", bare)

    def test_builder_prompt(self):
        text = runner.builder_prompt("/w", "слова", change="правку в scripts/", test="тест в tests/",
                                     keep_out="X и Y")
        self.assertTrue(text.startswith("Ты строитель в репозитории Проводника, папка /w. Задача владельца: «слова».\n"
                                        "Сделай правку в scripts/ и тест в tests/ (новый тест; существующие тесты не "
                                        "меняй). "))
        self.assertIn(f"Прогони весь набор: `{runner.TESTS}` — он должен быть зелёным.", text)
        self.assertIn("X и Y не трогай и не коммить. Не пушь.", text)
        self.assertNotIn("Приёмка вернула", text)
        default = runner.builder_prompt("/w", "с")
        self.assertIn("Сделай правку и тест на неё (", default)
        self.assertIn("ROUTE.md и route/ не трогай", default)
        back = runner.builder_prompt("/w", "с", returned="сценарий 2 не прошёл")
        self.assertTrue(back.endswith("\n\nПриёмка вернула работу. Что не так, как видит человек:\n"
                                      "сценарий 2 не прошёл\nИсправь и закоммить."))

    def test_audit_prompt(self):
        text = runner.audit_prompt("/w", "abc123")
        self.assertIn("`git -C /w diff abc123`", text)
        self.assertIn("Вердикта приёмки ты не знаешь.", text)
        self.assertIn(f"(`{runner.TESTS}`)", text)
        self.assertIn("Последней строкой напиши ровно «ИТОГ: брак» или «ИТОГ: чисто».", text)

    def test_role_env(self):
        env = runner.role_env("аудитор", {"A": "1"})
        self.assertEqual(env, {"A": "1", "PROVODNIK_ROLE": "аудитор"})
        self.assertEqual(runner.role_env("x", {}), {"PROVODNIK_ROLE": "x"}, "пустое окружение — не os.environ")
        self.assertEqual(runner.role_env("x")["PATH"], os.environ["PATH"])

    def test_sh_runs_with_given_env(self):
        out = runner.sh([sys.executable, "-c", "import os; print(os.environ.get('Z'), os.getcwd())"],
                        ROOT, env=dict(os.environ, Z="7"))
        self.assertEqual((out.returncode, out.stdout.strip()), (0, f"7 {ROOT}"))


class PrepareTest(Temp):
    def test_new_copy_gets_route_and_words(self):
        calls = []
        wt = os.path.join(self.base, "wt")

        def run(args, cwd):
            calls.append((args, cwd))
            os.makedirs(wt)
            return done()
        self.assertEqual(runner.prepare("/root", wt, "v1/05", "abc", "# М\n", "слова\n", run=run), wt)
        self.assertEqual(calls, [(["git", "worktree", "add", "-q", "-b", "v1/05", wt, "abc"], "/root")])
        self.assertEqual((self.read("wt/ROUTE.md"), self.read("wt/route/words.md")), ("# М\n", "слова\n"))

    def test_existing_copy_is_reused(self):
        os.makedirs(os.path.join(self.base, "wt", "route"))
        runner.prepare("/root", os.path.join(self.base, "wt"), "b", "c", "R", "W",
                       run=lambda *a: self.fail("копия есть — git не зовётся"))
        self.assertEqual(self.read("wt/ROUTE.md"), "R")

    def test_failed_worktree(self):
        wt = os.path.join(self.base, "wt")
        with self.assertRaises(RuntimeError) as caught:
            runner.prepare("/r", wt, "b", "c", "R", "W", run=lambda *a: done(code=128, stderr="  fatal: занято  \n"))
        self.assertEqual(str(caught.exception), "worktree: fatal: занято")

        def lax(*a):
            os.makedirs(wt)
            return done(code=128, stderr="fatal")
        self.assertEqual(runner.prepare("/r", wt, "b", "c", "R", "W", run=lax, strict=False), wt)


class HoldoutCallsTest(unittest.TestCase):
    def test_scenarios_and_holdout_commands(self):
        calls = []
        run = lambda args, cwd: calls.append((args, cwd)) or done("ok")  # noqa: E731
        self.assertEqual(runner.scenarios("/home", "/wt", run=run).stdout, "ok")
        self.assertEqual(calls, [([sys.executable, "/home/scripts/holdout.py", "write", "/wt", "--words",
                                   "route/words.md"], "/wt")])


class ReportsTest(Temp):
    def test_report_order(self):
        self.assertEqual(runner.report_order("2026-12-14-0500.md"), ("2026-12-14-0500", 1))
        self.assertEqual(runner.report_order("2026-12-14-0500-3.md"), ("2026-12-14-0500", 3))
        self.assertEqual(runner.report_order("свой.md"), ("свой", 0))
        names = ["2026-12-14-0500-2.md", "2026-12-14-0501.md", "2026-12-14-0500.md", "свой.md",
                 "2026-12-14-0500-10.md"]
        self.assertEqual(sorted(names, key=runner.report_order),
                         ["2026-12-14-0500.md", "2026-12-14-0500-2.md", "2026-12-14-0500-10.md",
                          "2026-12-14-0501.md", "свой.md"])

    def test_clear_reports_moves_without_overwrite(self):
        runner.clear_reports(self.base)  # папки нет — ничего
        self.assertFalse(os.path.exists(os.path.join(self.base, "route", "acceptance-prev")))
        self.put("route/acceptance/a.md", "новый")
        self.put("route/acceptance-prev/a.md", "старый")
        self.put("route/acceptance-prev/2-a.md", "старше")
        runner.clear_reports(self.base)
        self.assertEqual(os.listdir(os.path.join(self.base, "route", "acceptance")), [])
        self.assertEqual((self.read("route/acceptance-prev/a.md"), self.read("route/acceptance-prev/2-a.md"),
                          self.read("route/acceptance-prev/3-a.md")), ("старый", "старше", "новый"))

    def accept(self, outputs, reports=()):
        calls = []

        def run(args, cwd):
            calls.append(args)
            for name in reports:
                self.put("route/acceptance/" + name, name)
            return done(outputs[len(calls) - 1])
        out, report, cost = runner.accept("/home", self.base, run=run)
        return calls, out, report, cost

    def test_accept_retries_once_when_part_is_not_cut(self):
        calls, out, report, cost = self.accept(["не отделил. Стоило $0.5.", "Готово. Стоило $0.25."],
                                               ["2026-12-14-0500.md"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], [sys.executable, "/home/scripts/holdout.py", "accept", self.base, "--step", "1"])
        self.assertEqual((out.stdout, report, cost), ("Готово. Стоило $0.25.", "2026-12-14-0500.md", 0.75))
        calls, out, _, cost = self.accept(["не отделил", "не отделил", "лишний"])
        self.assertEqual((len(calls), out.stdout, cost), (2, "не отделил", 0.0))
        calls, _, _, _ = self.accept(["Готово."])
        self.assertEqual(len(calls), 1)

    def test_accept_takes_last_report_and_none_without_reports(self):
        _, _, report, _ = self.accept(["ок"], ["2026-12-14-0500-2.md", "2026-12-14-0500.md", "заметка.txt"])
        self.assertEqual(report, "2026-12-14-0500-2.md")
        os.rename(os.path.join(self.base, "route"), os.path.join(self.base, "old"))
        _, _, report, _ = self.accept(["ок"])
        self.assertIsNone(report)
        self.put("route/acceptance/заметка.txt")
        self.assertIsNone(self.accept(["ок"])[2], "не .md — не отчёт")


class ScrubTest(unittest.TestCase):
    def test_tokens_by_shape(self):
        for secret in ("sk-ant-api03-abcdEFGH", "sk-" + "a" * 16, "ghp_" + "A1" * 10, "github_pat_" + "x" * 20,
                       "AKIA" + "ABCDEFGHIJKLMNOP", "xox" + "b-1234567890",
                       ".".join(["ey" + "JhbGciOiJIUzI1", "ey" + "JzdWIiOiIxMjM0", "SflKxwRJSMeKKF2Q"])):
            with self.subTest(secret=secret):
                self.assertEqual(runner.scrub(f"до {secret} после"), "до [вычищено] после")
        for kept in ("sk-short", "sk-ant-abc", "ghp_short", "AKIA123", "xoxb-123", "eyJ.a.b"):
            with self.subTest(kept=kept):
                self.assertEqual(runner.scrub(kept), kept)
        self.assertEqual(runner.scrub(None), "")

    def test_values_of_secret_variables(self):
        self.assertEqual(runner.scrub("ANTHROPIC_API_KEY=abcd1234 дальше"), "ANTHROPIC_API_KEY=[вычищено] дальше")
        self.assertEqual(runner.scrub("{'token': 'abcdef'}"), "{'token': '[вычищено]'}")
        self.assertEqual(runner.scrub('"password": "hunter22",'), '"password": "[вычищено]",')
        self.assertEqual(runner.scrub("MY_SECRET : qwerty"), "MY_SECRET : [вычищено]")
        self.assertEqual(runner.scrub("TOKEN=abc"), "TOKEN=abc", "короче 4 знаков — не значение")
        self.assertEqual(runner.scrub("NAME=abcdef"), "NAME=abcdef")
        for name in ("X_AUTH", "SESSION_COOKIE", "DB_PASSWD", "AWS_CREDENTIAL"):
            self.assertEqual(runner.scrub(f"{name}=value1"), f"{name}=[вычищено]")


class AuditAnswerTest(unittest.TestCase):
    def test_verdict_by_last_line(self):
        for text, verdict in (("x\nИТОГ: брак", "брак"), ("ИТОГ:чисто  \n", "чисто"), ("ИТОГ: брак\nещё", "не ответил"),
                              ("", "не ответил"), (None, "не ответил"), ("ИТОГ: принять", "не ответил")):
            with self.subTest(text=text):
                self.assertEqual(runner.audit_verdict(text), verdict)

    def stream(self, *rows):
        return "\n".join(json.dumps(r, ensure_ascii=False) if not isinstance(r, str) else r for r in rows)

    def say(self, *texts):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": t} for t in texts]}}

    def test_collected_texts_last_verdict_and_cost(self):
        stream = self.stream("не json", [1], self.say("Находки: a.py:3\nИТОГ: брак"),
                             {"type": "assistant", "message": {"content": [{"type": "tool_use"}, "строка"]}},
                             self.say("  "), self.say("Повтор.\nИТОГ: чисто"),
                             {"type": "result", "total_cost_usd": 0.75, "result": "итог результата"})
        verdict, text, cost = runner.audit_answer(stream)
        self.assertEqual((verdict, cost), ("чисто", 0.75))
        self.assertEqual(text, "Находки: a.py:3\nИТОГ: брак\n\nПовтор.\nИТОГ: чисто")

    def test_result_only_and_nothing(self):
        self.assertEqual(runner.audit_answer(json.dumps({"total_cost_usd": "0.5", "result": "ок\nИТОГ: брак"})),
                         ("брак", "ок\nИТОГ: брак", 0.5))
        self.assertEqual(runner.audit_answer(self.stream({"type": "result", "total_cost_usd": None})),
                         ("не ответил", "", 0.0))
        self.assertEqual(runner.audit_answer(None), ("не ответил", "", 0.0))
        self.assertEqual(runner.audit_answer(self.stream(self.say("без итога"))), ("не ответил", "без итога", 0.0))


class AlarmsTest(unittest.TestCase):
    def test_alarms_command_and_reading(self):
        calls = []

        def run(args, cwd):
            calls.append((args, cwd))
            return done('[{"kind": "x"}]')
        self.assertEqual(runner.alarms("/home", "/wt", "abc", run=run), ([{"kind": "x"}], '[{"kind": "x"}]'))
        self.assertEqual(calls, [([sys.executable, "/home/scripts/alarms.py", "/wt", "--base", "abc", "--json"], "/wt")])
        self.assertEqual(runner.alarms("/h", "/w", "b", run=lambda *a: done("")), ([], ""))
        self.assertEqual(runner.alarms("/h", "/w", "b", run=lambda *a: done("Traceback")), (None, "Traceback"))


if __name__ == "__main__":
    unittest.main()
