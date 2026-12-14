"""Страница tools/page.py: цифры совпадают с ROUTE.md, файлом проверок и журналом брака (тест приёмки В3)."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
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
        parser.feed(page.render(page.collect([self.alpha, self.beta, self.gamma])))
        return parser

    def test_numbers_match_route_checks_and_defect_journal_on_three_projects(self):
        got = self.cells()
        rows = got.rows
        self.assertEqual(got.top, {"projects": "3", "waiting-total": "3"})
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
        self.assertNotRegex(text, r"(?i)(src|href)\s*=|@import|url\(|https?://")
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
            self.assertEqual(page.main(["--project", self.alpha, "--out", out]), 0)
            self.assertEqual(page.main(["--help"]), 0)
        self.assertIn("проектов 1, ждёт слова 2", said.getvalue())
        with open(out) as handle:
            self.assertIn('data-k="waiting">2<', handle.read())


if __name__ == "__main__":
    unittest.main()
