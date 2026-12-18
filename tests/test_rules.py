"""Общие правила rules.py: чтение маршрута, быстрые проверки, гит, переходы шагов, что ждёт человека.

git настоящий, во временной папке (правило 10); подписи sign.py и список проектов живут в подменённых
папках. На каждое правило — сработать, граница, не сработать (правило 3).
"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
import rules  # noqa: E402
import sign  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
HEAD = "**Масштаб:** один человек\n\n**Бюджет:** 5 заходов\n\n"
TABLE = "| № | Шаг | Кто | Проверка | Статус |\n|---|---|---|---|---|\n"


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.p = os.path.join(self.base, "proj")
        os.makedirs(self.p)
        self.saved = sign.SIGNED, rules.STATE
        sign.SIGNED = os.path.join(self.base, "signed")
        rules.STATE = os.path.join(self.base, "state")

    def tearDown(self):
        sign.SIGNED, rules.STATE = self.saved
        self.tmp.cleanup()

    def put(self, name, text):
        path = os.path.join(self.p, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def route(self, body="", head=HEAD):
        self.put("ROUTE.md", "# Маршрут\n\n" + head + body)

    def gates(self, steps):
        self.put("route/gates.json", json.dumps({"steps": steps}, ensure_ascii=False))

    def git(self, *args):
        return subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True, text=True).stdout

    def repo(self):
        self.git("init", "-q", "-b", "main")

    def commit(self, subject, files=(), date=None):
        for name in files:
            self.put(name, subject + name)
        self.git("add", "-A")
        env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date) if date else None
        subprocess.run(GIT + ["-C", self.p, "commit", "-qm", subject, "--allow-empty"], check=True,
                       capture_output=True, env=env)


class ReadTest(Project):
    def test_line_after_label_forms_and_continuation(self):
        text = ("**Масштаб:** один\nчеловек\n\n**Бюджет**: 5\n| a |\n**Готово, когда:** работает\n**Цена:** 1\n"
                "**Хорошо, когда** удобно\n# Заголовок")
        self.assertEqual(rules.line_after(text, "Масштаб"), "один человек")
        self.assertEqual(rules.line_after(text, "Бюджет"), "5")  # таблица не продолжает значение
        self.assertEqual(rules.line_after(text, "Готово, когда"), "работает")  # строка с ** — уже другая метка
        self.assertEqual(rules.line_after(text, "Хорошо, когда"), "удобно")
        self.assertEqual(rules.line_after(text, "Мера"), "")

    def test_empty_label_does_not_take_the_next_label(self):
        """Находка «Библиотеки» 14.12: пустой «**Масштаб:**» брал значением строку «**Бюджет:** …»."""
        for text in ("**Масштаб:**\n**Бюджет:** 5", "**Масштаб:**   \n**Бюджет:** 5", "**Масштаб:**\n\nтекст",
                     "**Масштаб:**\n# Заголовок", "**Масштаб:**\n| a |", "**Масштаб:**"):
            with self.subTest(text=text):
                self.assertEqual(rules.line_after(text, "Масштаб"), "")
        self.assertEqual(rules.line_after("**Бюджет:**\n**Масштаб:** один", "Бюджет"), "")
        self.assertEqual(rules.line_after("**Масштаб:**\nодин человек\n\n", "Масштаб"), "один человек")
        self.assertEqual(rules.line_after("**Масштаб:** один\t\n**Бюджет:** 5", "Масштаб"), "один")

    def test_section_stops_at_next_heading(self):
        text = "## Журнал (кратко)\n- раз\n## Журнал-2\n- два\n### подраздел\n"
        self.assertEqual(rules.section(text, "Журнал"), "- раз")
        self.assertEqual(rules.section(text, "Журнал-2"), "- два\n### подраздел")
        self.assertEqual(rules.section(text, "Нет"), "")

    def test_mode_is_looked_for_only_near_the_top(self):
        self.assertEqual(rules.mode_of("x" * 1400 + "Режим: Оживление"), "Оживление")
        self.assertEqual(rules.mode_of("x" * 1500 + "Режим: Оживление"), "Задача")
        self.assertEqual(rules.mode_of("x" * 1484 + "Режим: Оживление"), "Оживление")  # кончается на 1500-м знаке
        self.assertEqual(rules.mode_of("x" * 1485 + "Режим: Оживление"), "Задача")
        self.assertEqual(rules.mode_of("x" * 393 + "Продукт"), "Продукт")
        self.assertEqual(rules.mode_of("x" * 394 + "Продукт"), "Задача")

    def test_route_info(self):
        self.assertIsNone(rules.route_info(self.p))
        self.route("Режим: **Продукт**, лёгкое\n\n**Бюджет первой версии:** 3 захода\n\n"
                   "## Текущая веха\nВеха 2\nещё\n\n## Шаги\n\n" + TABLE
                   + "| 1 | Ждущий | я | ревью | ждёт |\n| 2 | Рабочий | я | ревью | в работе |\n"
                   "| 3 | Последний | я | ревью | в работе |\n\n"
                   "## Бригада\n| Кто | Зачем |\n|---|---|\n| критик | смотрит |\n| аудитор | сверяет |\n\n"
                   "## Журнал\n- 1\n- 2\n| 3 |\n- 4\nне пункт\n")
        info = rules.route_info(self.p)
        self.assertEqual(info["title"], "Маршрут")
        self.assertTrue(info["product"] and info["light"])
        self.assertEqual(info["budget"], "3 захода")
        self.assertEqual(info["current"], "2. Рабочий — в работе")  # «в работе» важнее «ждёт», первый из них
        self.assertEqual(info["milestone"], "Веха 2")
        self.assertEqual(info["brigade"], 2)
        self.assertEqual(info["journal"], ["- 2", "| 3 |", "- 4"])

    def test_route_info_without_open_steps_title_or_milestone(self):
        self.put("ROUTE.md", "Режим: Задача\n# Заголовок не первой строкой\n\n**Готово, когда:** работает\n\n"
                             "| 1 | Шаг | готово |\n|  | x | в работе с оговоркой |\n")
        info = rules.route_info(self.p)
        self.assertEqual((info["title"], info["current"], info["milestone"], info["ready"]),
                         ("Заголовок не первой строкой", "", "", "работает"))
        self.put("ROUTE.md", "без заголовка\n| 3 | Короткая | ждёт |\n| 4 | ждёт |\n")
        info = rules.route_info(self.p)
        self.assertEqual((info["title"], info["current"]), ("", "3. Короткая — ждёт"))

    def test_light_design_is_read_from_the_first_800_characters(self):
        self.put("ROUTE.md", "# М\n" + "x" * 790 + "лёгкое")
        self.assertTrue(rules.route_info(self.p)["light"])
        self.put("ROUTE.md", "# М\n" + "x" * 791 + "лёгкое")
        self.assertFalse(rules.route_info(self.p)["light"])

    def test_route_with_broken_bytes_is_still_read(self):
        with open(os.path.join(self.p, "ROUTE.md"), "wb") as handle:
            handle.write("# Маршрут\n\n**Масштаб:** один\n".encode() + b"\xff\xfe\n")
        self.assertEqual(rules.route_info(self.p)["scale"], "один")

    def test_route_info_waiting_step_when_nothing_is_in_work(self):
        self.route(TABLE + "| 1 | Ждущий | я | ревью | ждёт |\n| 2 | Готовый | я | ревью | готово |\n")
        info = rules.route_info(self.p)
        self.assertEqual(info["current"], "1. Ждущий — ждёт")
        self.assertFalse(info["product"] or info["light"])

    def test_steps_table(self):
        self.route("| Кто | Статус |\n|---|---|\n| я | готово |\n\n"
                   "| # | Шаг | Статус |\n|:--|---|---|\n| 1 | Без проверки | готово |\n\n" + TABLE
                   + "| 2 | Ревью | я | Ревью и аудит | в работе |\n| 3 | короткая |\n| 31 | Тоже | ты | приёмка | ждёт |\n"
                   "текст\n| 4 | После текста | я | ревью | в работе |\n")
        steps = rules.steps_table(self.p)
        self.assertEqual([(s["id"], s["status"], s["need"], s["who"]) for s in steps],
                         [("1", "готово", [], ""), ("2", "в работе", ["ревью", "аудит"], "я"),
                          ("31", "ждёт", ["приёмка"], "ты")])

    def test_gates_file(self):
        self.assertEqual(rules.gates(self.p), {})
        self.put("route/gates.json", "[1]")
        self.assertEqual(rules.gates(self.p), {})
        self.put("route/gates.json", "{битый")
        with self.assertRaises(ValueError) as caught:
            rules.gates(self.p)
        self.assertIn("route/gates.json не читается", str(caught.exception))

    def test_git_output_and_failure(self):
        self.assertEqual(rules.git(self.p, "log"), "")  # не репозиторий — пусто, а не исключение
        self.repo()
        self.commit("первый")
        self.commit("второй")
        self.assertEqual(rules.git(self.p, "log", "--format=%s").splitlines(), ["второй", "первый"])
        self.assertEqual(rules.git(os.path.join(self.base, "нет"), "status"), "")

    def test_returns_in_a_row(self):
        self.assertEqual(rules.returns_in_a_row([]), 0)
        self.assertEqual(rules.returns_in_a_row([{"result": "return"}, {"result": "pass"}, {"result": "return"},
                                                 {"result": "return"}]), 2)
        self.assertEqual(rules.returns_in_a_row([{"result": "return"}, {"result": "pass"}]), 0)


class QuickChecksTest(Project):
    def test_no_route_no_checks(self):
        self.assertEqual(rules.quick_checks(self.p), [])

    def test_missing_scale_and_budget(self):
        self.route(head="")
        found = " ".join(rules.quick_checks(self.p))
        self.assertIn("масштаб (закон 1)", found)
        self.assertIn("бюджет (закон 3)", found)

    def test_empty_scale_or_budget_is_caught(self):
        for head, law in (("**Масштаб:**\n**Бюджет:** 5 заходов\n\n", "масштаб (закон 1)"),
                          ("**Бюджет:**\n**Масштаб:** один человек\n\n", "бюджет (закон 3)")):
            with self.subTest(head=head):
                self.route(head=head)
                found = rules.quick_checks(self.p)
                self.assertEqual(len(found), 1, found)
                self.assertIn(law, found[0])
        self.route()  # обычный маршрут не задет
        self.assertEqual(rules.quick_checks(self.p), [])

    def test_route_size_limit(self):
        self.route("x" * (10000 - len("# Маршрут\n\n" + HEAD)))
        self.assertEqual(rules.quick_checks(self.p), [])
        self.route("x" * (10001 - len("# Маршрут\n\n" + HEAD)))
        self.assertIn("ROUTE.md — 10001 знаков", rules.quick_checks(self.p)[0])

    def test_product_docs_limit_depends_on_light_design(self):
        self.route()
        self.put("docs/product/01-concept.md", "x" * 7000)
        self.put("docs/product/costs.md", "x" * 20000)  # смета не ограничена
        self.put("docs/product/zz-after-costs.md", "x" * 100)
        self.assertEqual(rules.quick_checks(self.p), [])
        self.route(head=HEAD + "лёгкое\n")
        found = rules.quick_checks(self.p)
        self.assertEqual(len(found), 1)
        self.assertIn("01-concept.md — 7000 знаков при пределе 6000", found[0])
        self.put("docs/product/01-concept.md", "x" * 6000)
        self.assertEqual(rules.quick_checks(self.p), [])
        self.put("docs/product/zz-after-costs.md", "x" * 6001)
        self.assertIn("zz-after-costs.md — 6001", rules.quick_checks(self.p)[0])

    def test_good_when_is_required_only_in_new_style_routes(self):
        self.route("| № | Шаг | Кто | Проверка | Статус |\n|---|---|---|---|---|\n")
        self.assertEqual(rules.quick_checks(self.p), [])  # таблица без проверок — старый маршрут
        self.route("**Порог цены разговора:** $20\n")
        self.assertIn("Хорошо, когда", rules.quick_checks(self.p)[0])
        self.route(TABLE + "| 1 | Шаг | я | аудит, приёмка | в работе |\n")
        self.assertIn("Хорошо, когда", rules.quick_checks(self.p)[0])
        self.route("**Хорошо, когда:** пользуются\n\n" + TABLE + "| 1 | Шаг | я | аудит, приёмка | в работе |\n")
        self.assertEqual(rules.quick_checks(self.p), [])

    def test_bad_commit_names_last_one_or_twenty(self):
        self.route()
        self.repo()
        self.commit("wip: черновик", ["a.txt"])
        self.commit("Добавлен вход", ["b.txt"])
        self.assertIn("1 коммит(ов)", " ".join(rules.quick_checks(self.p)))
        self.assertEqual(rules.quick_checks(self.p, only_fixable=True), [])
        self.commit("ещё правки", ["c.txt"])
        self.assertIn("«ещё правки»", " ".join(rules.quick_checks(self.p, only_fixable=True)))
        self.commit("Swipe по экрану", ["d.txt"])  # wip внутри слова — не мусор
        self.assertEqual(rules.quick_checks(self.p, only_fixable=True), [])

    def test_secret_files_in_git(self):
        self.route()
        self.repo()
        self.commit("пример", [".env.example", "keys.pem.txt", "sub/.envrc"])
        self.assertEqual(rules.quick_checks(self.p), [])
        self.commit("ключ", ["sub/.env"])
        self.assertIn("sub/.env (закон 8)", " ".join(rules.quick_checks(self.p)))
        self.commit("сертификат", ["a.key"])
        self.assertIn("с секретами", " ".join(rules.quick_checks(self.p)))


class WorkChecksTest(Project):
    def test_step_table_without_check_column(self):
        self.assertIn("без колонки «Проверка»",
                      rules.work_checks(self.p, "| № | Шаг | Статус |\n|---|---|---|\n| 1 | a | b |\n")[0])
        self.assertEqual(rules.work_checks(self.p, TABLE + "| 1 | a | я | аудит+приёмка | b |\n"), [])

    def test_code_without_step_in_work(self):
        self.repo()
        self.route(TABLE + "| 1 | a | я | аудит, приёмка | готово |\n")
        self.commit("шаг 1", ["ROUTE.md"])
        self.commit("правка", ["app.py"])
        route = rules.read(os.path.join(self.p, "ROUTE.md"))
        self.assertTrue(any("вне маршрута" in f for f in rules.work_checks(self.p, route)))
        self.commit("заметки", ["notes.md", "route/x.py"])  # последний коммит без кода — молчим
        self.assertFalse(any("вне маршрута" in f for f in rules.work_checks(self.p, route)))
        self.route(TABLE + "| 1 | a | я | аудит, приёмка | В работе |\n")
        self.commit("правка 2", ["app.py"])
        route = rules.read(os.path.join(self.p, "ROUTE.md"))
        self.assertFalse(any("вне маршрута" in f for f in rules.work_checks(self.p, route)))

    def test_nested_project_files_are_not_ours(self):
        self.repo()
        self.put("inner/ROUTE.md", "# Вложенный\n")
        self.commit("правка вложенного", ["inner/src/app.py"])
        self.assertTrue(rules.nested_route(self.p, "inner/src/app.py"))
        self.assertFalse(rules.nested_route(self.p, "src/app.py"))
        self.assertEqual(rules.work_checks(self.p, ""), [])

    def test_patch_loop_five_of_last_twelve(self):
        self.repo()
        self.route(TABLE + "| 1 | a | я | аудит, приёмка | в работе |\n")
        for i in range(4):
            self.commit(f"заплатка {i}", ["app.py"])
        route = rules.read(os.path.join(self.p, "ROUTE.md"))
        self.assertEqual(rules.work_checks(self.p, route), [])
        self.commit("шаг 2: по маршруту", ["app.py"])  # по шагу — не заплатка
        self.commit("AC-3 готово", ["app.py"])
        self.assertEqual(rules.work_checks(self.p, route), [])
        self.commit("заплатка 5", ["app.py"])
        self.assertIn("app.py правился в 5 из последних 7", rules.work_checks(self.p, route)[0])

    def test_patch_loop_looks_only_at_last_twelve_commits_and_names_the_hottest(self):
        self.repo()
        self.route(TABLE + "| 1 | a | я | аудит, приёмка | в работе |\n")
        route = rules.read(os.path.join(self.p, "ROUTE.md"))
        for i in range(6):
            self.commit(f"заплатка b{i}", ["b.py"])
        for i in range(5):
            self.commit(f"заплатка a{i}", ["a.py"])
        self.assertIn("b.py правился в 6 из последних 11", rules.work_checks(self.p, route)[0])
        for i in range(12):
            self.commit(f"доки {i}", [f"d{i}.md"])
        self.assertEqual(rules.work_checks(self.p, route), [])  # заплатки старше 12 коммитов

    def test_patch_loop_is_silent_when_steps_are_gated(self):
        self.repo()
        for i in range(5):
            self.commit(f"заплатка {i}", ["app.py"])
        self.gates({})
        self.commit("проверка записана", ["route/gates.json"])
        self.assertEqual(rules.work_checks(self.p, ""), [])

    def test_last_step_needs_audit_and_acceptance(self):
        bad = TABLE + "| 1 | Первый | я | аудит, приёмка | готово |\n| 2 | Итог вехи | я | аудит | в работе |\n"
        self.assertIn("«Итог вехи»", rules.check_drift(self.p, bad)[0])
        good = TABLE + "| 1 | Первый | я | ревью | готово |\n| 2 | Итог | я | Аудит+приёмка | в работе |\n"
        self.assertEqual(rules.check_drift(self.p, good), [])
        self.assertEqual(rules.check_drift(self.p, TABLE), [])  # таблица без строк
        self.assertIn("«Один»", rules.check_drift(self.p, TABLE + "| 1 | Один | я | ревью | готово |\n")[0])
        short = TABLE + "| 1 | Короткая | я |\n"  # клетки «Проверка» в строке нет — значит, проверки нет
        self.assertIn("«Короткая»", rules.check_drift(self.p, short)[0])
        two = "| № | Шаг | Статус |\n|---|---|---|\n| 1 | a | b |\n\n" + bad
        self.assertIn("«Итог вехи»", rules.check_drift(self.p, two)[0])

    def test_drift_fifteen_code_commits_without_a_recorded_check(self):
        self.repo()
        for i in range(13):
            self.commit(f"к{i}", [f"m{i}.py"])
        self.commit("доки", ["a.md"])
        self.commit("два файла кода в одном коммите", ["x1.py", "x2.py"])  # считаются коммиты, а не файлы
        self.commit("вложенный", ["inner/ROUTE.md", "inner/z.py"])
        self.assertEqual(rules.check_drift(self.p, ""), [])
        self.commit("к14", ["m14.py"])
        self.assertIn("15 коммитов с кодом за 30 дней", rules.check_drift(self.p, "")[0])
        later = (datetime.datetime.now() + datetime.timedelta(days=1)).isoformat(timespec="seconds")
        self.gates({"1": {"ревью": [{"result": "pass", "date": later}]}})
        self.assertEqual(rules.check_drift(self.p, ""), [])  # после записанной проверки кода не было
        earlier = (datetime.datetime.now() - datetime.timedelta(days=1)).isoformat(timespec="seconds")
        self.gates({"1": {"ревью": [{"result": "pass", "date": earlier}, {"result": "pass"}]}})
        self.assertIn(f"после последней записанной проверки ({earlier[:10]})", rules.check_drift(self.p, "")[0])
        self.gates({"1": {"ревью": [{"result": "pass"}]}})  # запись без даты — как будто проверок не было
        self.assertIn("за 30 дней", rules.check_drift(self.p, "")[0])
        self.put("route/gates.json", "{битый")
        self.assertIn("за 30 дней", rules.check_drift(self.p, "")[0])


class GateChecksTest(Project):
    def setUp(self):
        super().setUp()
        self.route(TABLE + "| 1 | Вход | я | ревью | готово |\n| 2 | Выход | я | приёмка | в работе |\n")

    def test_done_step_needs_a_pass(self):
        self.assertIn("шаг 1 отмечен «готово», но ревью не пройдено", rules.gate_checks(self.p)[0])
        self.gates({"1": {"ревью": [{"result": "pass", "by": "человек"}]}})
        self.assertEqual(rules.gate_checks(self.p), [])
        self.gates({"1": {"ревью": [{"result": "pass", "by": "человек"}, {"result": "return", "by": "человек"}]}})
        self.assertEqual(len(rules.gate_checks(self.p)), 1)

    def test_three_returns_go_to_the_human(self):
        rows = [{"result": "return", "by": "человек"}] * 3
        self.gates({"2": {"приёмка": rows[:2]}})
        self.assertEqual(rules.gate_checks(self.p)[1:], [])
        self.gates({"2": {"приёмка": rows}})
        found = rules.gate_checks(self.p)
        self.assertIn("шаг 2: приёмка вернуло работу 3 раза подряд", found[1])
        self.assertEqual(rules.waiting(self.p), [found[1]])

    def test_broken_gates_file_is_reported(self):
        self.put("route/gates.json", "{битый")
        self.assertIn("не читается", rules.gate_checks(self.p)[0])

    def test_unsigned_check_record(self):
        self.put("route/reviews/r1.md", "отчёт")
        recent = {"result": "pass", "by": "code-reviewer", "date": sign.SINCE, "report": "route/reviews/r1.md"}
        self.gates({"1": {"ревью": [recent]}})
        self.assertIn("без подписанного отчёта (route/reviews/r1.md)", rules.gate_checks(self.p)[0])
        self.gates({"1": {"ревью": [dict(recent, date="2026-12-04")]}})  # до подписей — не спрашиваем
        self.assertEqual(rules.gate_checks(self.p), [])
        sign.stamp(self.p, "route/reviews/r1.md", "code-reviewer", "pass")
        self.gates({"1": {"ревью": [dict(recent, date="2026-01-01")]}})
        self.assertEqual(rules.gate_checks(self.p), [])
        self.put("route/reviews/r1.md", "отчёт, правленый после подписи")
        self.assertIn("без подписанного отчёта", rules.gate_checks(self.p)[0])

    def test_hand_written_record_with_misfit_signed_report_is_caught(self):
        """Регрессия d7206c1: запись в gates.json мимо steps.py. Подписанный отчёт годится только записи
        с тем же итогом и того же шага; иначе ворота видят запись как неподписанную."""
        self.put("route/reviews/r1.md", "HIGH: дыра.\nИТОГ: return\n")
        sign.stamp(self.p, "route/reviews/r1.md", "code-reviewer", "return", step="1")
        row = {"result": "pass", "by": "code-reviewer", "date": "2026-12-12T10:00", "report": "route/reviews/r1.md"}
        self.gates({"1": {"ревью": [row]}})
        self.assertIn("без подписанного отчёта", " ".join(rules.gate_checks(self.p)), "pass по отчёту «вернуть» принят")
        sign.stamp(self.p, "route/reviews/r1.md", "code-reviewer", "pass", step="2")
        self.assertIn("без подписанного отчёта", " ".join(rules.gate_checks(self.p)), "отчёт шага 2 засчитан шагу 1")
        sign.stamp(self.p, "route/reviews/r1.md", "code-reviewer", "pass", step="1")
        self.assertEqual(rules.gate_checks(self.p), [], "годный отчёт того же шага не принят")

    def test_unsigned_ignores_human_decisions_and_other_kinds(self):
        row = {"result": "pass", "date": "2027-01-01"}
        self.assertTrue(rules.unsigned(self.p, "аудит", row))
        self.assertFalse(rules.unsigned(self.p, "аудит", dict(row, by="человек")))
        self.assertFalse(rules.unsigned(self.p, "наблюдатель", row))
        self.assertTrue(rules.unsigned(self.p, "приёмка", row))
        self.assertFalse(rules.unsigned(self.p, "ревью", {"result": "pass"}))  # без даты — старая запись


class CraftChecksTest(Project):
    """Опыт 2 (13.12, Gleam и Zig): конец хода молчал — отчётов шагов нет, .gitignore нет, карточка негодна."""

    def setUp(self):
        super().setUp()
        self.route()
        self.put("src/main.zig", "x\n")

    def found(self):
        return " ".join(rules.craft_checks(self.p))

    def test_code_without_step_report_gitignore_and_costs(self):
        found = self.found()
        self.assertIn("отчёта шага нет", found)
        self.assertIn(".gitignore нет", found)
        self.assertIn("сметы нет", found)
        self.assertIn("книга для zig пуста", found)

    def test_deviation_does_not_replace_library_and_etalon(self):
        self.put("route/craft-deviations.md", "- zig: книги нет — по карточке 002 — слово пользователя\n")
        self.put("route/reports/2026-12-13-шаг-1.md", "До кода: книги нет — строка отступления.\n")
        found = self.found()
        self.assertNotIn("книга для zig пуста", found)
        self.assertIn("«До кода» без библиотеки или эталона", found)
        self.put("route/reports/2026-12-13-шаг-1.md",
                 "До кода: книги нет; library.py find zig — пусто, embedded-iot-mentor — не нанят: про ESP-IDF на C; "
                 "etalon.py find zig:microzig — в эталоне нет.\n")
        self.assertNotIn("До кода", self.found())

    def test_no_code_no_checks(self):
        os.remove(os.path.join(self.p, "src", "main.zig"))
        self.assertEqual(rules.craft_checks(self.p), [])

    def test_folder_without_route_has_no_law_checks(self):
        """Репозиторий оболочки без ROUTE.md (слово владельца 13.12): законы маршрута к нему не применяются."""
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.assertEqual(rules.quick_checks(self.p), [])


class HumanTest(Project):
    def test_projects_are_remembered_without_temporary_folders(self):
        self.assertEqual(rules.projects(), set())
        rules.projects(save={"/old"})
        temp = {"/tmp/x", "/private/var/folders/y", "/private/tmp/z", "/var/folders/w"}
        self.assertEqual(rules.projects(save={"/a", "/b"} | temp), {"/a", "/b"} | temp)
        self.assertEqual(rules.projects(), {"/a", "/b"})
        with open(os.path.join(rules.STATE, "projects.json"), "w") as handle:
            handle.write('["/c", 5]')
        self.assertEqual(rules.projects(), {"/c"})

    def test_waiting_lists_open_requests_and_steps_for_acceptance(self):
        self.assertIsNone(rules.waiting(self.p))
        self.route("## Понадобится от тебя\n- [ ] ключ API\n- [x] оплата\n- [ ] <пример из шаблона>\n\n## Шаги\n\n"
                   + TABLE + "| 1 | Вход в систему | я | приёмка | Ждёт приёмки |\n| 2 | Б | я | — | нужен ты |\n"
                   "| 3 | В | я | — | в работе |\n| 4 | Г | я | — | Need me |\n")
        self.assertEqual(rules.waiting(self.p), ["ключ API", "шаг 1 «Вход в систему» ждёт твоей приёмки",
                                                 "шаг 2 «Б» ждёт твоей приёмки", "шаг 4 «Г» ждёт твоей приёмки"])


if __name__ == "__main__":
    unittest.main()
