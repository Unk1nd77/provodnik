"""check.py и rules.mode_of: режим «Оживление» узнаётся и проверяется по своим правилам."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import rules  # noqa: E402


class ModeTest(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(rules.mode_of("# М\n\nРежим: **Оживление**. Сейчас этап 2"), "Оживление")
        self.assertEqual(rules.mode_of("# М\n\nРежим: **Задача**."), "Задача")
        self.assertEqual(rules.mode_of("# М\n\n**Режим:** Продукт, лёгкое"), "Продукт")
        self.assertEqual(rules.mode_of("# М\n\nПродукт с нуля"), "Продукт")  # старый маршрут без строки
        self.assertEqual(rules.mode_of("# М\n\nчто-то"), "Задача")


class CheckReviveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.realpath(self.tmp.name)
        os.makedirs(os.path.join(self.p, "docs", "revive"))
        os.makedirs(os.path.join(self.p, "route", "archive"))
        self.put("ROUTE.md", "# Маршрут\n\nРежим: **Оживление**.\n\n**Масштаб:** один человек\n\n"
                             "**Мера успеха:** запуск одной командой\n\n**Бюджет:** 5 заходов\n\n## Журнал\n\n- 1.12 — приём\n")
        self.put("docs/revive/01-revision.md", "ревизия")
        self.put("docs/revive/02-decision.md", "решение")
        self.put("route/archive/stages-1-3.md", "## Разборы\n\n**Разбор, 1.12**\n1. оценка и факт\n")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, text):
        with open(os.path.join(self.p, name), "w") as handle:
            handle.write(text)

    def run_check(self):
        return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check.py"), self.p],
                              capture_output=True, text=True, timeout=60).stdout

    def line(self, out, name):
        return next(l for l in out.splitlines() if name in l)

    def test_revive_project(self):
        out = self.run_check()
        self.assertIn("Режим: Оживление", out)
        self.assertIn("[да ]", self.line(out, "Ревизия записана"))
        self.assertIn("[да ]", self.line(out, "Мера успеха"))
        self.assertIn("[ · ]", self.line(out, "Смета есть"))  # нет сметы — пометка, а не провал
        self.assertIn("[да ]", self.line(out, "Разборы"))  # разборы в архиве засчитаны
        self.assertIn("[да ]", self.line(out, "Размер 01-revision.md"))

    def test_revive_without_decision_fails(self):
        os.remove(os.path.join(self.p, "docs", "revive", "02-decision.md"))
        self.assertIn("[НЕТ]", self.line(self.run_check(), "Решение «оставить"))


if __name__ == "__main__":
    unittest.main()
