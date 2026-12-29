"""Приёмка по скрытым сценариям: holdout.py как чёрный ящик.

Сценарист и приёмщик — `claude -p`; модель подменена заглушкой в PATH (правило 10). Сценарии живут
в ~/.provodnik (путь считается при импорте), поэтому скрипт идёт отдельным процессом с подменённым HOME.
Закрепляется, кто что видит: строитель получает только «пройдено N из M» и часть после черты;
текст сценариев остаётся вне проекта. Свидетели — файлы на диске, `sign.py verify` и route/gates.json.
"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
ROLE_VAR = "PROVODNIK_" + "ROLE"
FOLDER_VAR = "PROVODNIK_" + "HOLDOUT"
GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
STUB = """#!{python}
import json, os, sys
with open(os.environ["STUB_LOG"], "a") as h:
    h.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd(), "role": os.environ.get("{role}"),
                        "folder": os.environ.get("{folder}")}}, ensure_ascii=False) + "\\n")
if os.environ.get("STUB_ADD"):
    with open(os.path.join(os.environ["{folder}"], "scenarios.md"), "a") as h:
        h.write(os.environ["STUB_ADD"])
with open(os.environ["STUB_REPLY"]) as h:
    sys.stdout.write(h.read())
"""
SECRET = "## Сценарий 1: ввести пароль qwerty-тайна и увидеть кабинет\n"
CUT = "=== ДЛЯ СТРОИТЕЛЯ ==="


def acceptor_reply(public, full="Полный отчёт\n| Сценарий 1: qwerty-тайна | ввёл | кабинет | пройден |\n"):
    return full + "\n" + CUT + "\n" + public


class Stand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.base, "home")
        self.bin = os.path.join(self.base, "bin")
        os.makedirs(self.home)
        os.makedirs(self.bin)
        self.p = self.project("proj")
        stub = os.path.join(self.bin, "claude")
        with open(stub, "w") as handle:
            handle.write(STUB.format(python=sys.executable, role=ROLE_VAR, folder=FOLDER_VAR))
        os.chmod(stub, 0o755)
        self.log = os.path.join(self.base, "claude.log")
        self.reply_file = os.path.join(self.base, "reply.json")
        self.reply("")

    def tearDown(self):
        self.tmp.cleanup()

    def project(self, *parts):
        path = os.path.join(self.base, *parts)
        os.makedirs(path)
        with open(os.path.join(path, "ROUTE.md"), "w") as handle:
            handle.write("# Маршрут\n")
        subprocess.run(GIT + ["-C", path, "init", "-q", "-b", "main"], check=True, capture_output=True)
        subprocess.run(GIT + ["-C", path, "add", "-A"], check=True, capture_output=True)
        subprocess.run(GIT + ["-C", path, "commit", "-qm", "init"], check=True, capture_output=True)
        return path

    def reply(self, text, raw=None):
        with open(self.reply_file, "w") as handle:
            handle.write(raw if raw is not None else json.dumps({"result": text, "total_cost_usd": 0.2}))

    def script(self, name, *args, add=""):
        env = {k: v for k, v in os.environ.items() if k not in (ROLE_VAR, FOLDER_VAR)}
        env.update(HOME=self.home, PATH=self.bin + os.pathsep + env.get("PATH", ""),
                   STUB_LOG=self.log, STUB_REPLY=self.reply_file, STUB_ADD=add)
        out = subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *args],
                             capture_output=True, text=True, env=env, timeout=60)
        self.assertNotIn("Traceback", out.stderr, out.stderr)
        return out

    def holdout(self, *args, **kw):
        return self.script("holdout.py", *args, **kw)

    def folders(self):
        return glob.glob(os.path.join(self.home, ".provodnik", "holdout", "*"))

    def scenarios(self, text, project=None):
        """Сценарии кладёт сценарист (заглушка) — тем же путём, что в жизни."""
        self.reply("Записал.")
        out = self.holdout("write", project or self.p, add=text)
        self.assertEqual(out.returncode, 0, out.stdout)
        os.remove(self.log)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as handle:
            return [json.loads(line) for line in handle]

    def acceptance(self, project=None):
        return glob.glob(os.path.join(project or self.p, "route", "acceptance", "*.md"))

    def gates(self):
        with open(os.path.join(self.p, "route", "gates.json")) as handle:
            return json.load(handle)["steps"]


class WriteTests(Stand):
    def test_scenarios_live_outside_the_project_and_are_not_shown(self):
        self.reply("Записал два сценария.")
        out = self.holdout("write", self.p, add=SECRET + "## Сценарий 2: выйти\n")
        self.assertEqual(out.returncode, 0, out.stdout)
        [folder] = self.folders()
        with open(os.path.join(folder, "scenarios.md")) as handle:
            self.assertIn("qwerty-тайна", handle.read())
        self.assertNotIn("qwerty-тайна", out.stdout)
        self.assertIn("2", out.stdout)
        [call] = self.calls()
        self.assertEqual((call["role"], call["folder"], call["cwd"]), ("сценарист", folder, self.p))
        argv = call["argv"]
        self.assertEqual(argv[argv.index("--add-dir") + 1], folder)
        self.assertEqual(argv[argv.index("--plugin-dir") + 1], os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

    def test_count_shows_number_not_text(self):
        self.scenarios(SECRET + "### подробность\n## Сценарий 2: выйти\n")
        out = self.holdout("count", self.p)
        self.assertEqual(out.returncode, 0)
        self.assertIn("2", out.stdout)
        self.assertNotIn("qwerty-тайна", out.stdout)
        self.assertNotIn("выйти", out.stdout)

    def test_writer_that_adds_no_scenario_fails(self):
        self.scenarios(SECRET)
        for add in ("", "### подробность к первому\n", "текст ## не заголовок\n", "##без пробела\n"):
            with self.subTest(add=add):
                out = self.holdout("write", self.p, add=add)
                self.assertEqual(out.returncode, 1, f"добавка {add!r} засчитана за новый сценарий")

    def test_words_file_is_read_from_the_project(self):
        with open(os.path.join(self.p, "words.md"), "w") as handle:
            handle.write("Хочу, чтобы кабинет открывался за секунду.\n")
        self.holdout("write", self.p, "--words", "words.md", add=SECRET)
        [call] = self.calls()
        self.assertIn("кабинет открывался за секунду", call["argv"][call["argv"].index("-p") + 1])

    def test_empty_or_missing_words_do_not_call_the_writer(self):
        with open(os.path.join(self.p, "words.md"), "w") as handle:
            handle.write("  \n")
        for words in ("words.md", "nothing.md"):
            with self.subTest(words=words):
                self.assertEqual(self.holdout("write", self.p, "--words", words, add=SECRET).returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_scenarios_of_one_project_are_not_counted_for_another(self):
        self.scenarios(SECRET)
        namesake = self.project("elsewhere", "proj")  # то же имя папки, другой путь
        out = self.holdout("accept", namesake)
        self.assertEqual(out.returncode, 1)
        self.assertEqual(self.calls(), [])


class AcceptTests(Stand):
    def test_no_scenarios_no_acceptance(self):
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 0 из 0\n"))
        out = self.holdout("accept", self.p, "--step", "3")
        self.assertEqual(out.returncode, 1)
        self.assertEqual((self.calls(), self.acceptance()), ([], []))
        self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))

    def test_only_subheadings_are_not_scenarios(self):
        self.scenarios(SECRET)
        [folder] = self.folders()
        with open(os.path.join(folder, "scenarios.md"), "w") as handle:
            handle.write("# Сценарии\n### подробность\n")
        self.assertEqual(self.holdout("accept", self.p).returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_builder_gets_only_the_part_after_the_cut(self):
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        out = self.holdout("accept", self.p)
        self.assertEqual(out.returncode, 0, out.stdout)
        [report] = self.acceptance()
        with open(report) as handle:
            text = handle.read()
        self.assertIn("Пройдено: 1 из 1", text)
        self.assertNotIn("qwerty-тайна", text)
        self.assertNotIn("qwerty-тайна", out.stdout)
        self.assertIn("1 из 1", out.stdout)
        [full] = glob.glob(os.path.join(self.folders()[0], "runs", "*.md"))
        with open(full) as handle:
            self.assertIn("qwerty-тайна", handle.read(), "полного отчёта для человека нет")

    def test_accept_word_is_checked_against_the_count(self):
        """Найдено в В1: приёмщик писал «принять» при «Пройдено: 6 из 10» — решает счёт, а не слово."""
        two = SECRET + "## Сценарий 2: выйти\n"
        cases = {"Пройдено: 2 из 2\n": 0, "Пройдено: 1 из 2\nНе проверено: 1 (нужен телефон)\n": 0,
                 "Пройдено: 1 из 2\n": 1, "Пройдено: 1 из 2\nНе проверено: 0\n": 1, "": 1,
                 "Пройдено: 1 из 1\n": 1, "Пройдено: 0 из 2\nНе проверено: 2\n": 1}
        self.scenarios(two)
        for counts, code in cases.items():
            with self.subTest(counts=counts):
                self.reply(acceptor_reply("Вердикт: принять\n" + counts))
                out = self.holdout("accept", self.p)
                self.assertEqual(out.returncode, code, out.stdout)
                if code:
                    self.assertIn("Приёмка: вернуть", out.stdout)
                    with open(max(self.acceptance(), key=os.path.getmtime)) as handle:
                        self.assertIn("не засчитан", handle.read())

    def test_weak_test_is_not_accepted_when_the_task_asks_for_a_test(self):
        """Ночь 14-10: тест зелёный при сломанном коде, «тест ловит поломку» ушёл в «не проверено» — принято.
        Теперь задача с «тест» в словах принимается только со строкой «Тест ловит поломку: да»."""
        self.scenarios(SECRET)
        os.makedirs(os.path.join(self.p, "route"), exist_ok=True)
        words = os.path.join(self.p, "route", "words.md")
        cases = {"": (1, "строки «Тест ловит поломку: да» нет"),
                 "Тест ловит поломку: нет\n": (1, "не падает на сломанном коде"),
                 # «да» приёмщика мало: решает программа (night.acceptance, 14.12); здесь новых тестов нет
                 "Тест ловит поломку: да\n": (1, "новых или изменённых тестов на Python нет"),
                 "Тест ловит поломку: Да\n": (1, "новых или изменённых тестов на Python нет")}
        with open(words, "w") as handle:
            handle.write("Слова владельца: тест для measure_cost_memory.py на золотой записи\n")
        for line, (code, why) in cases.items():
            with self.subTest(line=line):
                self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n" + line))
                out = self.holdout("accept", self.p)
                self.assertEqual(out.returncode, code, out.stdout)
                if code:
                    self.assertIn("Приёмка: вернуть", out.stdout)
                    with open(max(self.acceptance(), key=os.path.getmtime)) as handle:
                        self.assertIn(why, handle.read())
        with open(words, "w") as handle:
            handle.write("Слова владельца: справка по -h\n")
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        self.assertEqual(self.holdout("accept", self.p).returncode, 0)  # без теста в задаче — как раньше

    def test_mismatch_breakage_rule(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import importlib
        holdout = importlib.import_module("hold" + "out")
        self.assertEqual(holdout.mismatch("Пройдено: 2 из 2\n", 2, ""), "")
        self.assertEqual(holdout.mismatch("Пройдено: 2 из 2\n", 2, "добавь Тест"),
                         "задача просит тест, а строки «Тест ловит поломку: да» нет — поломка не проверена подменой")
        self.assertEqual(holdout.mismatch("Пройдено: 2 из 2\nТест ловит поломку: да", 2, "тест"), "")
        self.assertEqual(holdout.mismatch("Пройдено: 1 из 2\nТест ловит поломку: да", 2, "тест"),
                         "пройдено 1 из 2, не проверено 0 — остальные провалены")  # счёт — первым
        self.assertEqual(holdout.words_of(os.path.join(self.p, "нет")), "")

    def test_acceptance_report_is_signed(self):
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: вернуть\nПройдено: 0 из 1\n"))
        self.assertEqual(self.holdout("accept", self.p).returncode, 1, "«вернуть» без шага — успех")
        [report] = self.acceptance()
        rel = os.path.relpath(report, self.p)
        self.assertEqual(self.script("sign.py", "verify", self.p, rel).returncode, 0)
        with open(report, "a") as handle:
            handle.write("Вердикт: принять\n")
        self.assertEqual(self.script("sign.py", "verify", self.p, rel).returncode, 1)

    def test_acceptor_reads_but_cannot_write(self):
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        self.holdout("accept", self.p)
        [call] = self.calls()
        argv = call["argv"]
        self.assertEqual((call["role"], call["folder"]), ("приёмщик", self.folders()[0]))
        tools = argv[argv.index("--allowedTools") + 1].split(",")
        self.assertNotIn("Write", tools)
        self.assertNotIn("Edit", tools)

    def test_reply_without_builder_part_saves_nothing(self):
        self.scenarios(SECRET)
        for text in ("Вердикт: принять\nПройдено: 1 из 1\n", acceptor_reply("  \n")):
            with self.subTest(text=text):
                self.reply(text)
                out = self.holdout("accept", self.p, "--step", "3")
                self.assertEqual(out.returncode, 1)
                self.assertEqual(self.acceptance(), [])
                self.assertEqual(glob.glob(os.path.join(self.folders()[0], "runs", "*")), [])
        self.assertFalse(os.path.exists(os.path.join(self.p, "route", "gates.json")))

    def test_model_failure_is_reported(self):
        self.scenarios(SECRET)
        for raw in ("не json", json.dumps({"is_error": True, "result": "limit"})):
            with self.subTest(raw=raw):
                self.reply("", raw=raw)
                self.assertEqual(self.holdout("accept", self.p).returncode, 1)
                self.assertEqual(self.acceptance(), [])

    # --- вердикт и запись шага
    def test_accept_with_step_records_pass_and_what_was_accepted(self):
        self.scenarios(SECRET)
        with open(os.path.join(self.p, "a.py"), "w") as handle:
            handle.write("x = 1\n")
        self.reply(acceptor_reply("Вердикт: Принять\nПройдено: 1 из 1\n"))
        out = self.holdout("accept", self.p, "--step", "3")
        self.assertEqual(out.returncode, 0, out.stdout)
        row = self.gates()["3"]["приёмка"][-1]
        [report] = self.acceptance()
        self.assertEqual((row["result"], row["by"], row["report"]),
                         ("pass", "приёмщик", os.path.relpath(report, self.p)))
        self.assertEqual(row["files"], ["a.py"])
        self.assertEqual(len(row["commit"]), 40)

    def test_acceptance_of_one_step_does_not_pass_another(self):
        """Регрессия d7206c1: подпись приёмки хранит шаг — отчёт приёмки шага 3 не годится шагу 4."""
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        self.assertEqual(self.holdout("accept", self.p, "--step", "3").returncode, 0)
        [report] = self.acceptance()
        out = self.script("steps.py", "pass", self.p, "4", "приёмка", "--by", "приёмщик",
                          "--report", os.path.relpath(report, self.p))
        self.assertEqual(out.returncode, 1, "приёмка шага 3 засчитана шагу 4: " + out.stdout)
        self.assertNotIn("4", self.gates())

    def test_return_or_missing_verdict_records_return(self):
        self.scenarios(SECRET)
        for public in ("Вердикт: вернуть\nПройдено: 0 из 1\n", "Пройдено: 1 из 1\n", "Вердикт: не принять\n"):
            with self.subTest(public=public):
                self.reply(acceptor_reply(public))
                out = self.holdout("accept", self.p, "--step", "3")
                self.assertNotEqual(out.returncode, 0, f"{public!r} принят")
                self.assertEqual(self.gates()["3"]["приёмка"][-1]["result"], "return")

    def test_acceptance_can_be_repeated_after_return(self):
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: вернуть\nПройдено: 0 из 1\n"))
        self.holdout("accept", self.p, "--step", "3")
        self.reply(acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        out = self.holdout("accept", self.p, "--step", "3")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertEqual([r["result"] for r in self.gates()["3"]["приёмка"]], ["return", "pass"])

    def test_verdict_line_must_say_exactly_accept(self):
        """«Принять нельзя» и «принять частично» читались как «принять»."""
        self.scenarios(SECRET)
        cases = {"принять": 0, "принять.": 0, "Принять. ": 0,
                 "принять нельзя": 1, "принять нельзя — вернуть": 1, "принять частично": 1,
                 "принять, но позже": 1, "принять | вернуть": 1}
        for verdict, code in cases.items():
            with self.subTest(verdict=verdict):
                self.reply(acceptor_reply(f"Вердикт: {verdict}\nПройдено: 1 из 1\n"))
                out = self.holdout("accept", self.p)
                self.assertEqual(out.returncode, code, out.stdout)
                self.assertIn("Приёмка: вернуть" if code else "Приёмка: принять", out.stdout)

    def test_verdict_in_hidden_part_does_not_count(self):
        self.scenarios(SECRET)
        self.reply(acceptor_reply("Вердикт: вернуть\nПройдено: 0 из 1\n", full="Вердикт: принять\n"))
        self.assertEqual(self.holdout("accept", self.p, "--step", "3").returncode, 1)
        self.assertEqual(self.gates()["3"]["приёмка"][-1]["result"], "return")


if __name__ == "__main__":
    unittest.main()
