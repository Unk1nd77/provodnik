"""Правило устава night.acceptance на подставной ночи: новый тест зелёный на готовом коде и красный на сломанном.

Владелец 14.12: тест не должен быть красным постоянно. На работе строителя он зелёный; красным обязан стать при
намеренной поломке — на коде до правки или на мутанте. Слабый тест (зелёный и на сломанном) и тест, красный на
готовом коде, — «вернуть». Ночь 14-10: тест был зелёным при сломанном счёте и был принят.
"""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_holdout  # noqa: E402 — стенд с заглушкой модели; через модуль, чтобы его тесты не шли второй раз

GIT = test_holdout.GIT
sys.path.insert(0, test_holdout.SCRIPTS)
import holdout  # noqa: E402

CODE = "def f(x):\n    if x > 0:\n        return x + 1\n    return 0\n"
STRONG = ("import unittest\nfrom app import f\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n"
          "        self.assertEqual(f(1), 2)\n        self.assertEqual(f(5), 6)\n        self.assertEqual(f(0), 0)\n"
          "        self.assertEqual(f(-3), 0)\n")
WEAK = ("import unittest\nfrom app import f\n\n\nclass T(unittest.TestCase):\n    def test_f(self):\n"
        "        self.assertTrue(callable(f))\n")
RED = STRONG.replace("f(1), 2", "f(1), 3")
WORDS = "Слова владельца (ночь 2026-12-15-1): тест для app.py — счёт f на положительных и прочих\n"
SCENARIOS = "## Сценарий 1: тест есть\n"


class Night(test_holdout.Stand):
    """Проект с кодом на main; ночная ветка от него — как у прогонщика."""

    def setUp(self):
        super().setUp()
        self.put("app.py", CODE)
        self.git("add", "-A")
        self.git("commit", "-qm", "код")
        self.git("checkout", "-qb", "night/2026-12-15-1")
        self.put("route/words.md", WORDS)

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def put(self, name, text):
        path = os.path.join(self.p, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def why(self, base=None):
        return holdout.breakage(self.p, base or holdout.base_of(self.p, {}), WORDS)

    def accept(self):
        self.reply(test_holdout.acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\nТест ловит поломку: да\n"))
        return self.holdout("accept", self.p)


class BreakageTests(Night):
    def test_strong_test_on_unchanged_code_is_red_on_mutants(self):
        self.put("tests/test_app.py", STRONG)
        self.assertEqual(self.why(), "")

    def test_weak_test_is_green_on_mutants(self):
        self.put("tests/test_app.py", WEAK)
        why = self.why()
        self.assertTrue(why.startswith("новый тест не отличает сломанный код: на коде до правки зелёный, логических "
                                       "мутантов убито 0 из "), why)
        self.assertIn("app.py:", why)

    def test_test_red_on_ready_code_is_returned(self):
        self.put("tests/test_app.py", RED)
        self.assertEqual(self.why(), "новый тест красный на готовом коде (tests/test_app.py) — тест должен быть "
                                     "зелёным на работе")

    def test_test_red_on_code_before_change_passes_without_mutants(self):
        self.put("app.py", CODE + "\n\ndef g(x):\n    return x * 2\n")
        self.put("tests/test_g.py", "import unittest\nfrom app import g\n\n\nclass T(unittest.TestCase):\n"
                                    "    def test_g(self):\n        self.assertEqual(g(2), 4)\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "g и тест")
        self.assertEqual(self.why(), "")  # на main g нет — тест красный на коде до правки

    def test_no_test_no_base_nothing_to_break(self):
        self.assertEqual(self.why(), "задача просит тест, а новых или изменённых тестов на Python нет")
        self.assertEqual(holdout.breakage(self.p, "", WORDS), "база работы не найдена — нечем сломать код")
        self.put("tests/test_app.py", WEAK)
        self.assertEqual(holdout.breakage(self.p, holdout.base_of(self.p, {}), "тест без названного файла"),
                         "на коде до правки новый тест зелёный, а ломать нечего: код задачи не назван и не менялся")

    def test_base_of(self):
        main = subprocess.run(GIT + ["-C", self.p, "rev-parse", "main"], capture_output=True, text=True).stdout.strip()
        self.put("x.txt", "x")
        self.git("add", "-A")
        self.git("commit", "-qm", "работа")
        self.assertEqual(holdout.base_of(self.p, {}), main)
        self.assertEqual(holdout.base_of(self.p, {"base": "main"}), main)
        self.assertEqual(holdout.base_of(self.p, {"base": "нет-такого"}), "")

    def test_project_is_untouched(self):
        self.put("tests/test_app.py", STRONG)
        before = subprocess.run(GIT + ["-C", self.p, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.why()
        with open(os.path.join(self.p, "app.py")) as handle:
            self.assertEqual(handle.read(), CODE)
        after = subprocess.run(GIT + ["-C", self.p, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(after, before)


class AcceptOnFakeNight(Night):
    """Через holdout.py accept: приёмщик пишет «принять» и «Тест ловит поломку: да», решает программа."""

    def test_weak_test_is_returned_strong_is_accepted(self):
        self.scenarios(SCENARIOS)
        self.put("tests/test_app.py", WEAK)
        out = self.accept()
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("Приёмка: вернуть", out.stdout)
        with open(max(self.acceptance(), key=os.path.getmtime)) as handle:
            self.assertIn("новый тест не отличает сломанный код", handle.read())
        self.put("tests/test_app.py", RED)
        out = self.accept()
        self.assertEqual(out.returncode, 1, out.stdout)
        self.put("tests/test_app.py", STRONG)
        out = self.accept()
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("Приёмка: принять", out.stdout)


if __name__ == "__main__":
    unittest.main()
