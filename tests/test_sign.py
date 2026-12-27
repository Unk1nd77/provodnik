"""Подписанные отчёты проверяющих: sign.py как чёрный ящик.

Проверяющего зовут через `claude -p`; модель подменена заглушкой в PATH (правило 10: подменять
можно только модель). Подпись живёт в ~/.provodnik/signed, путь считается при импорте, поэтому
скрипты идут отдельным процессом с подменённым HOME. Свидетель подписи — `sign.py verify`
и запись в route/gates.json, а не внутренности модуля (правило 1).
"""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
ROLE_VAR = "PROVODNIK_" + "ROLE"
# Запуск скрипта как отдельной программы; первый аргумент — замороженное «сейчас» (правило 11) или "".
DRIVER = """
import datetime, runpy, sys
frozen = sys.argv[1]
if frozen:
    real = datetime.datetime
    class Frozen(real):
        @classmethod
        def now(cls, tz=None):
            return real.fromisoformat(frozen)
    datetime.datetime = Frozen
sys.argv = sys.argv[2:]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
STUB = """#!{python}
import json, os, sys
with open(os.environ["STUB_LOG"], "a") as h:
    h.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "role": os.environ.get("{role}")}},
                       ensure_ascii=False) + "\\n")
with open(os.environ["STUB_REPLY"]) as h:
    sys.stdout.write(h.read())
sys.exit(int(os.environ.get("STUB_CODE", "0")))
"""
TASK = "Проверь шаг: файл a.py, масштаб — один человек, хорошо, когда тесты зелёные."


CARD = "\n**Покрывает:** pkg:x\n**Проверено:** 2026-12-13\n**Убираем:** ничего\n\n## Что смотрел\n\n| Вариант | Итог | Источник |\n|---|---|---|\n| a | да | https://a.example/1 |\n| b | нет | https://b.example/2 |\n\n## Чужие грабли\n\n| На чём | Что мы | Источник |\n|---|---|---|\n| x | y | https://a.example/1 |\n"  # годная карточка: sign.py негодную не подписывает


class Stand(unittest.TestCase):
    """Проект с ROUTE.md, свой HOME, заглушка claude в PATH."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.base, "home")
        self.bin = os.path.join(self.base, "bin")
        self.p = self.project("proj")
        os.makedirs(self.home)
        os.makedirs(self.bin)
        stub = os.path.join(self.bin, "claude")
        with open(stub, "w") as handle:
            handle.write(STUB.format(python=sys.executable, role=ROLE_VAR))
        os.chmod(stub, 0o755)
        self.log = os.path.join(self.base, "claude.log")
        self.reply_file = os.path.join(self.base, "reply.json")

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, *parts):
        path = os.path.join(self.base, *parts)
        os.makedirs(path)
        with open(os.path.join(path, "ROUTE.md"), "w") as handle:
            handle.write("# Маршрут\n")
        return path

    def reply(self, text, raw=None, **extra):
        with open(self.reply_file, "w") as handle:
            handle.write(raw if raw is not None else json.dumps(dict({"result": text, "total_cost_usd": 0.1}, **extra)))

    def script(self, name, *args, frozen="", code=0):
        env = {k: v for k, v in os.environ.items() if k != ROLE_VAR}
        env.update(HOME=self.home, PATH=self.bin + os.pathsep + env.get("PATH", ""),
                   STUB_LOG=self.log, STUB_REPLY=self.reply_file, STUB_CODE=str(code))
        out = subprocess.run([sys.executable, "-c", DRIVER, frozen, os.path.join(SCRIPTS, name), *args],
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertNotIn("Traceback", out.stderr, out.stderr)
        return out

    def review(self, text, *args, role="code-reviewer", project=None, frozen=""):
        self.reply(text)
        return self.script("sign.py", "run", project or self.p, role, "--task", TASK, *args, frozen=frozen)

    def verify(self, rel, project=None):
        return self.script("sign.py", "verify", project or self.p, rel).returncode

    def reports(self, folder="reviews", project=None):
        return sorted(os.path.relpath(f, project or self.p)
                      for f in glob.glob(os.path.join(project or self.p, "route", folder, "*.md")))

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as handle:
            return [json.loads(line) for line in handle]

    def gates(self, project=None):
        with open(os.path.join(project or self.p, "route", "gates.json")) as handle:
            return json.load(handle)["steps"]

    def read(self, rel, project=None):
        with open(os.path.join(project or self.p, rel)) as handle:
            return handle.read()


class SignTests(Stand):
    # --- подпись: настоящий ответ проверяющего подписан, рукописный и правленый — нет
    def test_reply_is_saved_and_signed(self):
        out = self.review("Находок нет.\nИТОГ: pass")
        self.assertEqual(out.returncode, 0, out.stdout)
        [rel] = self.reports()
        self.assertEqual(self.read(rel), "Находок нет.\nИТОГ: pass\n")
        self.assertEqual(self.verify(rel), 0)
        self.assertEqual(self.verify("./" + rel), 0, "путь с ./ — тот же файл")

    def test_edited_report_loses_signature(self):
        self.review("Находок нет.\nИТОГ: pass")
        [rel] = self.reports()
        original = self.read(rel)
        for edited in (original + " ", original.replace("Находок нет", "Находок нет совсем"), ""):
            with self.subTest(edited=edited):
                with open(os.path.join(self.p, rel), "w") as handle:
                    handle.write(edited)
                self.assertEqual(self.verify(rel), 1, f"правленый отчёт {edited!r} считается подписанным")
        with open(os.path.join(self.p, rel), "w") as handle:
            handle.write(original)
        self.assertEqual(self.verify(rel), 0, "те же байты — подпись снова сходится")

    def test_deleted_report_is_not_signed(self):
        self.review("ИТОГ: pass")
        [rel] = self.reports()
        os.remove(os.path.join(self.p, rel))
        self.assertEqual(self.verify(rel), 1)

    def test_hand_written_report_is_not_signed(self):
        os.makedirs(os.path.join(self.p, "route", "reviews"))
        with open(os.path.join(self.p, "route", "reviews", "x.md"), "w") as handle:
            handle.write("Находок нет.\nИТОГ: pass\n")
        self.assertEqual(self.verify("route/reviews/x.md"), 1)

    def test_signature_does_not_move_to_another_project(self):
        self.review("ИТОГ: pass")
        [rel] = self.reports()
        for other in (self.project("other"), self.project("elsewhere", "proj")):  # второй — тёзка по имени
            with self.subTest(other=other):
                os.makedirs(os.path.join(other, "route", "reviews"))
                shutil.copy(os.path.join(self.p, rel), os.path.join(other, rel))
                self.assertEqual(self.verify(rel, other), 1, "подпись одного проекта приняли в другом")
        self.assertEqual(self.verify(rel), 0)

    # --- ответ без итога — не отчёт
    def test_reply_without_final_verdict_is_rejected_and_not_saved(self):
        for text in ("ИТОГ: pass\nи ещё строка", "Всё хорошо", "", "ИТОГ: принять"):
            with self.subTest(text=text):
                out = self.review(text)
                self.assertEqual(out.returncode, 1)
                self.assertEqual(self.reports(), [])
                self.assertFalse(os.path.exists(os.path.join(self.home, ".provodnik", "signed")),
                                 "без итога что-то подписано")

    def test_verdict_line_in_markup_is_read(self):
        for n, (text, verdict) in enumerate((("Находок нет.\n**ИТОГ: pass**", "pass"),
                                             ("HIGH: дыра\n`ИТОГ: return`", "return"))):
            with self.subTest(text=text):
                project = self.project(f"markup-{n}")
                out = self.review(text, project=project)
                self.assertEqual(out.returncode, 0 if verdict == "pass" else 1, out.stdout)
                self.assertIn(f"code-reviewer: {verdict}.", out.stdout)
                [rel] = self.reports(project=project)
                self.assertEqual(self.read(rel, project), text + "\n")
                self.assertEqual(self.verify(rel, project), 0)
                listed = self.script("sign.py", "list", project).stdout
                self.assertRegex(listed, rf"code-reviewer +{verdict} +{rel}")
        out = self.review("**ИТОГ: pass** и ещё строка")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertEqual(self.reports(), [])

    def test_verdict_word_is_case_insensitive(self):
        out = self.review("Итог проверки ниже.\nИТОГ: Pass", "--step", "3")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual(self.gates()["3"]["ревью"][-1]["result"], "pass")

    def test_model_failure_saves_nothing(self):
        """Сбой claude (не JSON, is_error, ненулевой код выхода) — отказ без падения скрипта."""
        for raw, code in (("не json", 0), (json.dumps({"is_error": True, "result": "limit"}), 0), ("Error", 1)):
            with self.subTest(raw=raw, code=code):
                self.reply("", raw=raw)
                out = self.script("sign.py", "run", self.p, "code-reviewer", "--task", TASK, "--step", "3", code=code)
                self.assertEqual(out.returncode, 1)
                self.assertEqual(self.reports(), [])
                self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))

    # --- кто и с чем зовётся
    def test_unknown_role_and_short_task_do_not_call_the_model(self):
        self.reply("ИТОГ: pass")
        for role, task in (("builder", TASK), ("code-reviewer", "x" * 19), ("code-reviewer", " " * 30)):
            with self.subTest(role=role, task=task):
                out = self.script("sign.py", "run", self.p, role, "--task", task)
                self.assertEqual(out.returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_task_of_twenty_chars_is_enough(self):
        self.reply("ИТОГ: pass")
        self.assertEqual(self.script("sign.py", "run", self.p, "critic", "--task", "x" * 20).returncode, 0)

    def test_task_file_is_read_from_the_project(self):
        with open(os.path.join(self.p, "task.md"), "w") as handle:
            handle.write("Задание из файла: проверь, что сценарий проходит целиком.\n")
        self.reply("ИТОГ: pass")
        self.script("sign.py", "run", self.p, "critic", "--task", "task.md")
        [call] = self.calls()
        prompt = call["argv"][call["argv"].index("-p") + 1]
        self.assertIn("Задание из файла", prompt)

    def test_checker_runs_with_its_role_in_the_project_with_its_tools(self):
        self.review("ИТОГ: pass", "--budget", "1.5")
        [call] = self.calls()
        argv = call["argv"]
        self.assertEqual((call["role"], call["cwd"]), ("code-reviewer", self.p))
        self.assertEqual(argv[argv.index("--allowedTools") + 1], "Read,Grep,Glob,Bash")  # из agents/code-reviewer.md
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "1.5")
        self.assertEqual(argv[argv.index("--plugin-dir") + 1], ROOT)  # своя копия оболочки, не установленная

    # --- с --step переход пишет программа
    def test_step_records_pass_with_signed_report(self):
        out = self.review("ИТОГ: pass", "--step", "3")
        self.assertEqual(out.returncode, 0, out.stdout)
        [rel] = self.reports()
        row = self.gates()["3"]["ревью"][-1]
        self.assertEqual((row["result"], row["by"], row["report"]), ("pass", "code-reviewer", rel))

    def test_step_records_return_and_fails(self):
        out = self.review("HIGH: дыра\nИТОГ: return", "--step", "3")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(self.gates()["3"]["ревью"][-1]["result"], "return")

    def test_return_without_step_fails(self):
        self.assertEqual(self.review("ИТОГ: return").returncode, 1)
        self.assertEqual(self.review("ИТОГ: pass", frozen="2026-12-12T11:00").returncode, 0)

    def test_auditor_pass_needs_show_line(self):
        os.makedirs(os.path.join(self.p, "route", "show"))
        with open(os.path.join(self.p, "route", "show", "run.txt"), "w") as handle:
            handle.write("вывод сценария\n")
        out = self.review("Сценарий прошёл.\nИТОГ: pass", "--step", "3", role="auditor")
        self.assertEqual(out.returncode, 1, "аудит без показа принят")
        self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))
        out = self.review("Показ: route/show/run.txt\nИТОГ: pass", "--step", "3", role="auditor",
                          frozen="2026-12-12T11:00")
        self.assertEqual(out.returncode, 0, out.stdout)
        row = self.gates()["3"]["аудит"][-1]
        self.assertEqual((row["result"], row["show"]), ("pass", "route/show/run.txt"))

    def test_kind_option_cannot_give_a_check_to_another_role(self):
        """--kind аудит у ревьюера — отказ (18.12: отчёт чужой роли проходил как аудит и как приёмка)."""
        out = self.review("ИТОГ: return", "--step", "3", "--kind", "аудит", role="code-reviewer")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("отчёт подписан ролью «code-reviewer», а «аудит» записывает только auditor", out.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))
        out = self.review("ИТОГ: return", "--step", "3", "--kind", "ревью", role="security-reviewer")
        self.assertEqual(out.returncode, 1, "возврат — код 1")
        self.assertEqual(list(self.gates()["3"]), ["ревью"])

    # --- разведчик: карточка, не итог
    def test_scout_card_is_numbered_and_signed(self):
        self.review("**Работа:** Выбор базы\n**Вердикт:** взять готовое" + CARD, role="scout")
        out = self.review("Работа: Очередь задач\nВердикт: писать своё" + CARD, role="scout")
        self.assertEqual(out.returncode, 0, out.stdout)
        cards = self.reports("decisions")
        self.assertEqual(cards, ["route/decisions/001-выбор-базы.md", "route/decisions/002-очередь-задач.md"])
        self.assertEqual([self.verify(c) for c in cards], [0, 0])

    def test_scout_notes_before_card_go_after_it(self):
        """Опыт 2 (13.12): разведчик начинал с «ВНИМАНИЕ про ROUTE.md» — карточка уходит первой, замечания за ней."""
        out = self.review("ВНИМАНИЕ: в ROUTE.md нет масштаба.\n\n# Решение\n**Работа:** Сервер\n**Вердикт:** взять готовое" + CARD,
                          role="scout")
        self.assertEqual(out.returncode, 0, out.stdout)
        with open(os.path.join(self.p, self.reports("decisions")[0])) as handle:
            text = handle.read()
        self.assertTrue(text.startswith("# Решение"), text)
        self.assertIn("## Замечания\n\nВНИМАНИЕ", text)

    def test_unfit_card_is_reordered_once_then_refused(self):
        """Опыт 3 (13.12): подписанная карточка была негодна (ссылки без https://)."""
        out = self.review("**Работа:** Выбор базы\n**Вердикт:** взять готовое\nисточник hex.pm/x", role="scout")
        self.assertEqual(out.returncode, 1)
        self.assertIn("повторяю заказ", out.stdout)
        self.assertEqual(self.reports("decisions"), [])

    def test_scout_without_verdict_line_is_rejected(self):
        out = self.review("**Работа:** Выбор базы\nбрать готовое", role="scout")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(self.reports("decisions"), [])

    def test_scout_does_not_record_a_step(self):
        self.review("Работа: X\nВердикт: взять готовое" + CARD, "--step", "3", role="scout")
        self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))

    # --- подписанный отчёт принадлежит своему шагу и своему итогу
    def test_report_signed_for_one_step_does_not_pass_another(self):
        """Обход: отчёт ревью шага 3 подставлен как ревью шага 4 — подпись его не знает шаг."""
        self.review("Шаг 3 в порядке.\nИТОГ: pass", "--step", "3")
        [rel] = self.reports()
        out = self.script("steps.py", "pass", self.p, "4", "ревью", "--by", "code-reviewer", "--report", rel)
        self.assertEqual(out.returncode, 1, "ревью шага 3 засчитано шагу 4: " + out.stdout)
        self.assertNotIn("4", self.gates())

    def test_two_reviews_in_one_minute_keep_both_reports(self):
        """Параллельные ревью двух шагов, закончившиеся в одну минуту: второй отчёт затирает первый,
        и запись шага 3 подтверждается чужим отчётом (имя файла — с точностью до минуты)."""
        self.review("Шаг 3: находок нет.\nИТОГ: pass", "--step", "3", frozen="2026-12-12T10:00")
        self.review("Шаг 4: HIGH.\nИТОГ: return", "--step", "4", frozen="2026-12-12T10:00")
        report3 = self.gates()["3"]["ревью"][-1]["report"]
        self.assertIn("Шаг 3", self.read(report3), "отчёт шага 3 подменён отчётом шага 4")


class VerifyUsageTests(Stand):
    def test_verify_without_file_prints_usage_and_exits_2(self):
        out = self.script("sign.py", "verify", self.p)
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertNotIn("Traceback", out.stdout + out.stderr)
        self.assertIn("sign.py verify <проект> <файл>", out.stdout + out.stderr, "справка не названа")


if __name__ == "__main__":
    unittest.main()
