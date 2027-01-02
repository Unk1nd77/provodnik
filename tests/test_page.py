"""Страница tools/page.py: цифры совпадают с ROUTE.md, файлом проверок и журналом брака (тест приёмки В3)."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import defects  # noqa: E402
import measure_page  # noqa: E402
import page  # noqa: E402
import rules  # noqa: E402
import steps  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]

ALPHA = """# Маршрут: Альфа

Режим: **Задача**.

**Бюджет:** потолок **~10 заходов** (утверждён 24.11.2026). Израсходовано ≈7 (≈$62 по API); остаток ≈3.

| № | Шаг | Что делаем | Кто | Класс | Статус |
|---|-----|------------|-----|-------|--------|
| 1 | Сбор | a.py | Claude | скрипты | готово |
| 2 | Проверка | b.py | Claude | скрипты | готово |
| 3 | Сайт | c.html | Claude | сайт | ждёт приёмки |
| 4 | Ключ | d.py | Claude | сайт | в работе |

## Понадобится от тебя

- [ ] ключ API — к шагу 4, ждёт с 12.12
- [x] оплата хостинга — 10.12
"""

BETA = """# Маршрут: Бета

Режим: **Продукт**, проектирование — лёгкое.

**Бюджет:** потолок 6 заходов (утверждён 2026-11-12). Текущая оценка: 3–4.

| № | Шаг | Что делаем | Кто | Статус |
|---|-----|------------|-----|--------|
| 1 | Ядро | core.py | Claude | готово |
| 2 | Отчёт | report.py | Claude | в работе |
"""

GAMMA = """# Маршрут: Гамма

Режим: **Задача**.

**Бюджет:** потолок **~24 захода** (вилка 20–30). Израсходовано: 0 из 24.

| № | Шаг | Что делаем | Кто | Класс | Статус |
|---|-----|------------|-----|-------|--------|
| 1 | Решение | таблица | ты | решение | ждёт |

## Понадобится от тебя

- [ ] утвердить решение — к шагу 1
"""


FOLD = '<p class="more">'  # ниже этой строки — свёрнутые блоки, выше — первый экран


class Cells(HTMLParser):
    """data-k ячейки страницы: {(проект, класс или None): {ключ: текст}} и итоги страницы."""

    def __init__(self):
        super().__init__()
        self.rows, self.top, self.row, self.key, self.depth = {}, {}, None, None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-project" in a:
            self.row = self.rows.setdefault((a["data-project"], a.get("data-class")), {})
        if "data-k" in a:
            self.key = a["data-k"]

    def handle_endtag(self, tag):
        if tag in ("tr", "div"):
            self.row = None

    def handle_data(self, text):
        if self.key:
            (self.row if self.row is not None else self.top)[self.key] = text.strip()
            self.key = None


class PageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.alpha, self.beta, self.gamma = (os.path.join(base, n) for n in ("alpha", "beta", "gamma"))
        # Ночи и Ц1–Ц5 — только из подставных данных: без root страница читала бы живые ветки night/* оболочки
        real = page.collect
        page.collect = lambda projects=None, root=None: real(projects, root=root or self.alpha)
        self.addCleanup(setattr, page, "collect", real)
        for p, route in ((self.alpha, ALPHA), (self.beta, BETA), (self.gamma, GAMMA)):
            os.makedirs(p)
            self.git(p, "init", "-q", "-b", "main")
            self.put(p, "ROUTE.md", route)
            self.commit(p, "Маршрут")
        # Альфа: шаг 1 принят и потом исправлен с отметкой «Брак», шаг 2 принят и не тронут.
        self.put(self.alpha, "a.py", "x = 1\n")
        self.accept(self.alpha, "1")
        self.commit(self.alpha, "Шаг 1: a")
        self.put(self.alpha, "b.py", "y = 1\n")
        self.accept(self.alpha, "2")
        self.commit(self.alpha, "Шаг 2: b")
        self.put(self.alpha, "a.py", "x = 2\n")
        self.commit(self.alpha, "Починка a\n\nБрак: шаг 1 — x был не тот")
        # Бета: шаг 1 принят, потом правка без отметки; класса в таблице нет.
        self.put(self.beta, "core.py", "z = 1\n")
        self.accept(self.beta, "1")
        self.commit(self.beta, "Шаг 1: ядро")
        self.put(self.beta, "core.py", "z = 2\n")
        self.commit(self.beta, "Шаг 2: другое")

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, p, *args):
        subprocess.run(GIT + ["-C", p, *args], check=True, capture_output=True)

    def put(self, p, name, text):
        with open(os.path.join(p, name), "w") as handle:
            handle.write(text)

    def commit(self, p, message):
        self.git(p, "add", "-A")
        self.git(p, "commit", "-q", "-m", message)

    def accept(self, p, step):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(steps.record(p, "pass", step, "приёмка", {"by": "человек", "note": "принято"}), 0)

    def cells(self):
        parser = Cells()
        parser.feed(page.render(page.collect([self.alpha, self.beta, self.gamma], root=self.alpha)))
        return parser

    def test_numbers_match_route_checks_and_defect_journal_on_three_projects(self):
        got = self.cells()
        rows = got.rows
        self.assertEqual({k: got.top[k] for k in ("projects", "waiting-total", "runs-total")},
                         {"projects": "3", "waiting-total": "3", "runs-total": "0"})
        # что ждёт слова — столько же, сколько у rules.waiting (основа steps.py need)
        for p, name, n in ((self.alpha, "alpha", 2), (self.gamma, "gamma", 1)):
            self.assertEqual(len(rules.waiting(p)), n)
            self.assertEqual(rows[(name, None)]["waiting"], str(n))
        # бюджет — как записан в строке «Бюджет» ROUTE.md
        expect = {"alpha": ("10", "7", "3", "4"), "beta": ("6", "—", "—", "2"), "gamma": ("24", "0", "24", "1")}
        for name, (ceiling, spent, left, count) in expect.items():
            row = rows[(name, None)]
            self.assertEqual((row["ceiling"], row["spent"], row["left"], row["steps"]), (ceiling, spent, left, count))
        self.assertEqual(rows[("alpha", None)]["now"], "4. Ключ — в работе")  # как status.py
        # шаг «ждёт приёмки» в «Сейчас» не попадает (как status.py), зато стоит карточкой на первом экране
        text = page.render(page.collect([self.alpha], root=self.alpha))
        self.assertIn('<p class="q">Принять шаг 3 «Сайт»?</p>', text[:text.index(FOLD)])
        self.assertEqual(rows[("beta", None)]["mode"], "Продукт")
        # брак — как в журнале defects.py, разложенный по колонке «Класс»
        self.assertEqual({k: rows[("alpha", "скрипты")][k] for k in ("accepted", "defects", "unmarked", "share")},
                         {"accepted": "2", "defects": "1", "unmarked": "0", "share": "50%"})
        self.assertEqual({k: rows[("beta", page.NO_CLASS)][k] for k in ("accepted", "defects", "unmarked", "share")},
                         {"accepted": "1", "defects": "0", "unmarked": "1", "share": "0%–100%"})
        self.assertIn(("gamma", ""), rows)  # приёмок нет — строка без чисел
        for p, name in ((self.alpha, "alpha"), (self.beta, "beta")):
            journal = defects.journal(p)
            shown = [r for (proj, cls), r in rows.items() if proj == name and cls]
            self.assertEqual(sum(int(r["accepted"]) for r in shown), journal["accepted"])
            self.assertEqual(sum(int(r["defects"]) for r in shown), journal["defects"])
            self.assertEqual(sum(int(r["unmarked"]) for r in shown), journal["unmarked"])
        self.assertEqual(len(rules.gates(self.alpha)["steps"]), 2)

    def test_page_is_self_contained_and_escaped(self):
        self.put(self.gamma, "ROUTE.md", GAMMA.replace("Гамма", "<script>alert(1)</script>"))
        text = page.render(page.collect([self.alpha, self.beta, self.gamma]))
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertNotIn("<script", text)
        self.assertNotRegex(text, r"(?i)\bsrc\s*=|<link|@import|url\(")  # ничего не загружает
        self.assertIn("&lt;script&gt;", text)

    def test_broken_checks_file_is_shown_not_zero(self):
        os.makedirs(os.path.join(self.gamma, "route"), exist_ok=True)
        self.put(self.gamma, os.path.join("route", "gates" + ".json"), "{битый")
        data = page.project_data(self.gamma)
        self.assertIn("не читается", data["defects"]["broken"])
        self.assertIn("не читается", page.render({"made": "", "projects": [data], "waiting": 0}))

    def test_measure_page_recounts_from_files_and_catches_a_wrong_number(self):
        projects = [self.alpha, self.beta, self.gamma]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(measure_page.main(projects), 0)
        result = measure_page.compare(projects)
        self.assertEqual([i["diffs"] for i in result["projects"]], [[], [], []])
        self.assertEqual(result["projects"][0]["files"]["defects"], 1)
        real = page.budget_of
        page.budget_of = lambda line: dict(real(line), spent=5)  # страница врёт про расход
        try:
            broken = measure_page.compare(projects)
        finally:
            page.budget_of = real
        self.assertEqual([len(i["diffs"]) for i in broken["projects"]], [1, 1, 1])
        self.assertIn("spent", broken["projects"][0]["diffs"][0])

    def test_night_runs_from_main_and_night_branches_and_goals(self):
        repo = os.path.join(os.path.realpath(self.tmp.name), "factory")
        os.makedirs(os.path.join(repo, "docs", "runs"))
        self.git(repo, "init", "-q", "-b", "main")
        old = {"id": "n1", "date": "2026-12-12T23:00", "verdict": "принять", "branch": "night/n1"}
        probe = {"id": "2026-12-13-plant-test", "date": "2026-12-13T01:00", "verdict": "сигнал", "usd": 0.7,
                 "forecast": {"low": 0.5, "high": 1.0, "named": "2026-12-13T00:59"}}  # проба: не в счёт Ц2
        self.put(repo, page.LEDGER, json.dumps(old) + "\n" + json.dumps(probe) + "\n")
        v1 = [{"verdict": "принять", "audit": "чисто"}] * 3 + [{"verdict": "принять", "audit": "брак"},
                                                              {"verdict": "вернуть"}, {"verdict": "принять", "audit": "чисто"}]
        self.put(repo, page.V1, "".join(json.dumps(r) + "\n" for r in v1))
        self.commit(repo, "main")
        self.git(repo, "checkout", "-q", "-b", "night/n2")
        new = {"id": "n2", "date": "2026-12-13T03:09", "verdict": "принять", "usd": 0.65, "step": "приёмка",
               "score": "принять, пройдено 8 из 8", "report_url": "https://github.com/o/r/blob/night/n2/x.md",
               "forecast": {"low": 0.5, "high": 1.0, "named": "2026-12-13T03:00"},
               "audit": "брак"}  # теневой аудит нашёл брак — строка только на ветке ночи
        self.put(repo, page.LEDGER, json.dumps(old) + "\n" + json.dumps(new) + "\n")
        os.makedirs(os.path.join(repo, "docs", "runs", "night"))
        self.put(repo, os.path.join("docs", "runs", "night", "n2.md"), "# Ночь n2\n")
        self.commit(repo, "ночь n2")
        self.git(repo, "update-ref", "refs/remotes/origin/night/n2", "HEAD")
        self.git(repo, "checkout", "-q", "main")
        self.put(repo, page.CHARTER, '{"name": "provodnik"}')  # устав самой оболочки — не фабрика
        self.put(self.gamma, page.CHARTER, '{"name": "videogen"}')
        runs = page.night_runs(repo)
        # n1 с ветки не задвоился; проба — тоже прогон (в таблице и в Ц4), но не задача для Ц2
        self.assertEqual([r["id"] for r in runs], ["n1", "2026-12-13-plant-test", "n2"])
        got = {g[0]: (g[2], g[3]) for g in page.goals(runs, page.records(repo), [{"path": self.beta}], repo)}
        self.assertIn("фабрик с уставом (factory.json): 0 из 2", got["Ц5"][0])  # корень оболочки не в счёт
        got = {g[0]: (g[2], g[3]) for g in page.goals(runs, page.records(repo), [{"path": self.gamma}], repo)}
        # Ц1 — как autonomy.streaks по autonomy.night_rows: брак ночи n2 с ветки сбрасывает и запись
        self.assertIn("подряд без находок 0 из 59 по аудитам с разбором, 0 по записи", got["Ц1"][0])
        self.assertEqual([r.get("audit") for r in page.records(repo)][-1], "брак")
        self.assertIn("внутри названной вилки 1 из последних 2", got["Ц2"][0])
        # Ц3 — как night.runs: ветка night/n2 с отчётом и расходом (локальная и origin — одна ветка)
        self.assertIn("с отчётом и расходом: 1 из 10 — итог любой, кроме сбоя", got["Ц3"][0])
        self.assertIn("строго «принять» с чистым аудитом подряд — 0; веток ночей 1", got["Ц3"][0])  # у n2 аудит «брак»
        self.assertIn("у 1 из последних 3 прогонов", got["Ц4"][0])
        self.assertIn("фабрик с уставом (factory.json): 1 из 2", got["Ц5"][0])
        self.put(self.beta, page.CHARTER, "{битый")  # устав не читается — не фабрика
        broken = [g for g in page.goals(runs, [], [{"path": self.beta}], repo) if g[0] == "Ц5"][0]
        self.assertIn("0 из 2", broken[2])
        self.assertEqual({k: v[1] for k, v in got.items()}, dict.fromkeys(got, False))
        text = page.render(page.collect([self.gamma], root=repo))
        self.assertIn('data-k="runs-total">3<', text)
        self.assertIn('<a href="https://github.com/o/r/blob/night/n2/x.md">отчёт</a>', text)
        self.assertLess(text.index("Ждёт вас"), text.index("Цели Ц1–Ц5"))
        self.assertIn('data-k="waiting-total">1<', text)

    def test_public_page_has_counts_but_no_paths_names_or_tasks(self):
        out = os.path.join(os.path.realpath(self.tmp.name), "public.html")
        with redirect_stdout(io.StringIO()) as said:
            self.assertEqual(page.main(["--project", self.alpha, "--project", self.beta, "--project", self.gamma,
                                        "--out", out, "--public"]), 0)
        self.assertIn("(публичная)", said.getvalue())
        with open(out) as handle:
            text = handle.read()
        home = os.path.expanduser("~")
        for secret in (home, os.path.realpath(self.tmp.name), "alpha", "beta", "gamma", "Альфа", "ключ API",
                       "утвердить решение", "Сайт", "Израсходовано", "скрипты"):
            self.assertNotIn(secret, text)
        parser = Cells()
        parser.feed(text)
        self.assertEqual({k: parser.top[k] for k in ("projects", "waiting", "accepted", "defects", "unmarked")},
                         {"projects": "3", "waiting": "3", "accepted": "3", "defects": "1", "unmarked": "1"})
        self.assertIn("Цели Ц1–Ц5", text)
        with redirect_stdout(io.StringIO()) as said:
            page.main(["--project", self.alpha, "--public", "--json"])
        self.assertNotIn(home, said.getvalue())

    def test_c3_says_what_it_counts_and_strict_series(self):
        verdicts = (("a", "принять", "чисто"), ("b", "вернуть", None), ("c", "принять", "брак"),
                    ("d", "принять", "чисто"), ("e", "принять", "чисто"))
        found = [{"id": i, "ok": True, "verdict": v} for i, v, _ in verdicts] + [{"id": "r", "ok": True,
                                                                                  "verdict": "принять"}]
        ledger = [{"id": i, "audit": a} for i, _, a in verdicts]  # «r» — повтор: в ledger_rows его нет
        runs, rows = page.night.runs, page.night.ledger_rows
        page.night.runs, page.night.ledger_rows = (lambda root: (found, 6)), (lambda root: ledger)
        try:
            c3 = [g for g in page.goals([], [], [], self.alpha) if g[0] == "Ц3"][0][2]
        finally:
            page.night.runs, page.night.ledger_rows = runs, rows
        self.assertIn("6 из 10 — итог любой, кроме сбоя", c3)  # «вернуть» в серии Ц3
        self.assertIn("строго «принять» с чистым аудитом подряд — 2", c3)  # брак «c» обрывает строгую серию

    def test_c4_counts_last_five_runs_only(self):
        full = {"verdict": "принять", "usd": 0.5, "step": "приёмка, круг 1", "score": "принять",
                "run_url": "https://claude.ai/code/session_x"}
        old = [{"id": "o", "date": "2026-12-12", "verdict": "принять"}]
        fresh = [dict(full, id=f"n{i}", date=f"2026-12-14T0{i}") for i in range(5)]
        c4 = lambda runs: [g for g in page.goals(runs, [], [], self.alpha) if g[0] == "Ц4"][0]  # noqa: E731
        self.assertEqual(c4(old + fresh)[2:], ("у 5 из последних 5 прогонов (нужно 5) есть ссылка, шаг, расход и "
                                               "оценка; «меньше минуты» меряет человек", True))
        self.assertFalse(c4(old + fresh[:4])[3])  # старый прогон без полей попал в последние пять
        self.assertFalse(c4(fresh[:4])[3])  # прогонов меньше пяти
        self.assertFalse(c4(fresh[:4] + [dict(fresh[4], score="")])[3])

    def test_first_screen_is_counter_and_cards_and_the_rest_is_folded(self):
        text = page.render(page.collect([self.alpha, self.beta, self.gamma], root=self.alpha))
        first, rest = text[text.index("<body>"):text.index(FOLD)], text[text.index(FOLD):]
        self.assertIn('<p class="count">Ждёт вас: <b data-k="waiting-total">3</b></p>', first)
        self.assertIn("решения в 2 проектах", first)
        self.assertEqual(first.count('<article class="card'), 3)  # по карточке на решение
        for junk in ("<table", "<details", "<li", self.alpha, os.path.realpath(self.tmp.name)):
            self.assertNotIn(junk, first)  # ни таблиц, ни путей на первом экране
        self.assertLess(first.index('data-project="alpha"'), first.index('data-project="gamma"'))  # приёмка раньше
        alpha = first[first.index('data-project="alpha"'):first.index('data-project="gamma"')]
        self.assertLess(alpha.index("Принять шаг 3"), alpha.index("Ключ API"))
        self.assertIn("После этого: пойдёт шаг 4", alpha)
        self.assertIn("Когда: к шагу 4, ждёт с 12.12", alpha)
        # всё остальное — в свёрнутых блоках со строкой-итогом в заголовке; таблиц вне блоков нет
        self.assertEqual(rest.count("<details>"), 4)
        self.assertNotIn("<details open", rest)
        self.assertEqual(rest.count("<table"), rest.count("</table>"))
        for part in rest.split("</details>")[:-1]:
            self.assertIn('<span class="sum">', part[:part.index("</summary>")])
            self.assertNotIn("<table", part[:part.index("<details>")])
        self.assertIn('<span class="sum">достигнуто 0 из 5</span>', rest)
        self.assertIn('<span class="sum">принято шагов 3, брак 1, правок без отметки 1</span>', rest)
        self.assertIn("width=device-width", text)
        self.assertIn("prefers-color-scheme:dark", text)

    def test_nothing_waits_says_so_in_one_big_line(self):
        text = page.render(page.collect([self.beta], root=self.alpha))
        first = text[text.index("<body>"):text.index(FOLD)]
        self.assertIn('<p class="count zero">Сейчас от вас ничего не нужно</p>', first)
        self.assertIn('data-k="waiting-total">0<', first)
        self.assertNotIn("<article", first)

    def test_card_from_waiting_line_and_order(self):
        urgent = page.card("**заменить ключ** и вписать в `.env` — сейчас")
        self.assertEqual((urgent["q"], urgent["when"], urgent["urgent"], urgent["order"]),
                         ("**Заменить ключ** и вписать в `.env`", "сейчас", True, (0, 0)))
        step = page.card("Поставить ссылку — к шагу 4")
        self.assertEqual((step["q"], step["then"], step["when"], step["order"]),
                         ("Поставить ссылку", "пойдёт шаг 4", "", (2, 4.0)))
        self.assertEqual(page.card("Пройти сценарий — к этапу 5")["then"], "пойдёт этап 5")
        other = page.card("Цифры по рекламе — к инфоповоду, не к шагу 2")  # «не к шагу» — не ссылка на шаг
        self.assertEqual((other["then"], other["when"], other["order"]),
                         ("пункт закроется, проект пойдёт дальше", "к инфоповоду, не к шагу 2", (3, 0)))
        plain = page.card("выбрать вариант — А или Б")  # хвост не про срок — вопрос целиком
        self.assertEqual((plain["q"], plain["when"]), ("Выбрать вариант — А или Б", ""))
        old, new = page.card("ключ — ждёт с 12.12"), page.card("оплата — ждёт с 3.11")
        self.assertLess(new["order"], old["order"])  # давнее — выше
        gate = page.card("шаг 2: приёмка вернуло работу 3 раза подряд — не чини дальше, вынеси человеку с вариантами")
        self.assertEqual((gate["q"], gate["urgent"], gate["order"]),
                         ("шаг 2: приёмка вернуло работу 3 раза подряд", True, (0, 0)))
        self.assertEqual([page.plural(n, "решение", "решения", "решений") for n in (1, 3, 5, 11, 21)],
                         ["решение", "решения", "решений", "решений", "решение"])

    def test_inline_markdown_after_escaping(self):
        self.assertEqual(page.inline("**Утвердить** `docs/a.md` <b>"),
                         "<b>Утвердить</b> <code>docs/a.md</code> &lt;b&gt;")

    def test_budget_line_parsing(self):
        cases = {"потолок ~10 заходов. Израсходовано ≈7": (10, 7), "потолок **6 заходов**": (6, None),
                 "потолок 1,5 захода, израсходовано: 2": (1.5, 2), "": (None, None)}
        for line, (ceiling, spent) in cases.items():
            with self.subTest(line):
                b = page.budget_of(line)
                self.assertEqual((b["ceiling"], b["spent"]), (ceiling, spent))

    def test_cli_writes_file(self):
        out = os.path.join(os.path.realpath(self.tmp.name), "page.html")
        with redirect_stdout(io.StringIO()) as said:
            self.assertEqual(page.main(["--project", self.alpha, "--out", out, "--note", "Засеки <время>"]), 0)
            self.assertEqual(page.main(["--help"]), 0)
        self.assertIn("проектов 1, ждёт слова 2", said.getvalue())
        with open(out) as handle:
            text = handle.read()
        self.assertIn('data-k="waiting">2<', text)
        self.assertIn('data-k="note">Засеки &lt;время&gt;<', text)

    def test_cli_out_into_missing_folder_is_refused_before_collecting(self):
        folder = os.path.join(os.path.realpath(self.tmp.name), "нет", "такой")
        args = ["--project", self.alpha, "--out", os.path.join(folder, "p.html")]
        run = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "page.py"), *args],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn(f"папки нет: {folder}", run.stderr)
        self.assertNotIn("Traceback", run.stdout + run.stderr)
        page.collect = lambda *a, **k: self.fail("страница собирается")  # setUp вернёт настоящую
        with redirect_stderr(io.StringIO()):
            self.assertEqual(page.main(args), 2)

    def test_cli_out_that_is_a_folder_is_refused_before_collecting(self):
        folder = os.path.realpath(self.tmp.name)
        args = ["--project", self.alpha, "--out", folder]
        run = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "page.py"), *args],
                             capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertIn(f"--out ждёт файл, а {folder} — папка", run.stderr)
        self.assertNotIn("Traceback", run.stdout + run.stderr)
        page.collect = lambda *a, **k: self.fail("страница собирается")  # setUp вернёт настоящую
        with redirect_stderr(io.StringIO()):
            self.assertEqual(page.main(args), 2)


if __name__ == "__main__":
    unittest.main()
