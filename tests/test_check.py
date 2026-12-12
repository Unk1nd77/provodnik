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


# ---------- дописано: остальные проверки check.py (правило 3: сработать, граница, не сработать) ----------

import json  # noqa: E402
import re  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
ROUTE = "# М\n\nРежим: **{mode}**.\n\n**Масштаб:** один\n\n**Бюджет:** 5\n\n## Журнал\n\n- 1.12\n"


class CheckMoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.p = os.path.join(base, "proj")
        os.makedirs(self.home)
        os.makedirs(self.p)
        self.put("ROUTE.md", ROUTE.format(mode="Задача"))

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, text):
        path = os.path.join(self.p, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)

    def run_check(self, *extra):
        return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "check.py"), self.p, *extra],
                              capture_output=True, text=True, timeout=60, env=dict(os.environ, HOME=self.home))

    def mark(self, name, out=None):
        out = self.run_check().stdout if out is None else out
        found = [l for l in out.splitlines() if name in l]
        return found[0][3:6] if found else None

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def test_not_a_project(self):
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.assertEqual(self.run_check().returncode, 1)

    def test_product_checks_only_in_product_mode(self):
        self.put("docs/product/02-scope.md", "| Вход | подсмотрено у X | 2 | да |\n")
        out = self.run_check().stdout
        self.assertIsNone(self.mark("Откуда", out))
        self.put("ROUTE.md", ROUTE.format(mode="Продукт"))
        out = self.run_check().stdout
        self.assertEqual(self.mark("Откуда", out), "НЕТ")
        self.assertEqual(self.mark("Подсмотренное не взято", out), "НЕТ")
        self.assertIn("взято подсмотренного: 1", out)
        self.put("docs/product/02-scope.md", "| Возможность | Откуда | Заходов | В первую |\n"
                                             "| Вход | подсмотрено у X | 2 | нет |\n| Выход | своё | 1 | да |\n")
        out = self.run_check().stdout
        self.assertEqual((self.mark("Откуда", out), self.mark("Подсмотренное не взято", out)), ("да ", "да "))

    def test_estimate_must_fit_the_budget(self):
        self.put("ROUTE.md", ROUTE.format(mode="Продукт"))
        for total, mark in (("Итого: 3–5 из 5 заходов", "да "), ("Итого: 3-6 из 5", "НЕТ"),
                            ("итого ≈ 2,5–5,5 из 5", "НЕТ"), ("Всего: 3–9 из 5", None)):
            with self.subTest(total=total):
                self.put("docs/product/06-milestones.md", "## Вехи\n\n" + total + "\n")
                self.assertEqual(self.mark("Оценка сборки помещается в бюджет"), mark)

    def test_light_design_has_smaller_document_limit(self):
        self.put("docs/product/01-concept.md", "x" * 7000)
        self.put("docs/product/costs.md", "x" * 20000)
        self.assertEqual(self.mark("Размер 01-concept.md"), "да ")
        self.assertIsNone(self.mark("Размер costs.md"))
        self.put("ROUTE.md", ROUTE.format(mode="Задача") + "лёгкое проектирование\n")
        self.assertEqual(self.mark("Размер 01-concept.md"), "НЕТ")
        self.put("ROUTE.md", ROUTE.format(mode="Задача") + "x" * 600 + "\nлёгкое проектирование\n")
        self.assertEqual(self.mark("Размер 01-concept.md"), "да ")  # слово далеко от начала — не режим

    def test_estimate_of_costs(self):
        self.assertEqual(self.mark("Смета есть"), "НЕТ")
        self.put("ROUTE.md", ROUTE.format(mode="Задача") + "\n## Смета\n\nсервер 5$ в месяц\n")
        out = self.run_check().stdout
        self.assertEqual(self.mark("Смета есть", out), "да ")
        self.assertEqual(self.mark("с арифметикой", out), "НЕТ")
        self.assertEqual(self.mark("рост ×10 и ×100", out), "НЕТ")
        self.assertEqual(self.mark("факт разработки в токенах", out), "НЕТ")
        self.put("docs/product/costs.md", "запросы: 3 × ≈2 = 6; рост ×10 и ×100; разработка — 2 млн Токенов\n")
        out = self.run_check().stdout
        self.assertEqual([self.mark(n, out) for n in ("с арифметикой", "рост ×10 и ×100", "в токенах")],
                         ["да ", "да ", "да "])

    def test_facts_need_sources(self):
        self.put("ROUTE.md", ROUTE.format(mode="Задача") + "\n## Факты\n\n- цена из прайса\n")
        self.assertEqual(self.mark("Раздел «Факты»"), "НЕТ")
        self.put("ROUTE.md", ROUTE.format(mode="Задача") + "\n## Факты\n\n- цена: https://example.org/p\n")
        self.assertEqual(self.mark("Раздел «Факты»"), "да ")

    def test_git_state(self):
        self.git("init", "-q", "-b", "main")
        self.put(".gitignore", ".env\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "Начало")
        out = self.run_check().stdout
        self.assertEqual([self.mark(n, out) for n in ("Коммиты без черновиков", "Рабочая папка чистая", ".gitignore есть")],
                         ["да ", "да ", "да "])
        self.put("new.txt", "x")
        self.assertEqual(self.mark("Рабочая папка чистая"), "НЕТ")
        self.git("add", "-A")
        self.git("commit", "-qm", "WIP вход")
        out = self.run_check().stdout
        self.assertEqual(self.mark("Коммиты без черновиков", out), "НЕТ")
        self.assertIn("всего 2, плохих 1: «WIP вход»", out)

    def test_record_whose_message_is_not_an_object_does_not_break_check(self):
        """Правило 8: новый тип записи с «message» строкой и строка-список не роняют проверялку."""
        import shutil
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.p))
        os.makedirs(folder)
        shutil.copy(os.path.join(DATA, "with_subagent.jsonl"), os.path.join(folder, "s.jsonl"))
        before = self.run_check().stdout
        with open(os.path.join(folder, "s.jsonl"), "a") as handle:
            handle.write(json.dumps({"type": "assistant", "message": "строка"}) + "\n[1, 2]\n")
        result = self.run_check()
        self.assertNotIn("Traceback", result.stderr, result.stderr[-300:])
        token_line = [l for l in before.splitlines() if "Расход: вывод, токенов" in l]
        self.assertEqual([l for l in result.stdout.splitlines() if "Расход: вывод, токенов" in l], token_line)

    def test_transcript_output_tokens_and_agents_from_a_real_record(self):
        """Правило 7: настоящая обезличенная запись; ожидаемое — прямой счёт по usage в файле."""
        import shutil
        folder = os.path.join(self.home, ".claude", "projects", re.sub(r"[^A-Za-z0-9]", "-", self.p))
        os.makedirs(folder)
        shutil.copy(os.path.join(DATA, "with_subagent.jsonl"), os.path.join(folder, "s.jsonl"))
        shutil.copytree(os.path.join(DATA, "with_subagent"), os.path.join(folder, "s"))

        def counted(path):
            seen, agents = {}, 0
            with open(path) as handle:
                for row in map(json.loads, handle):
                    if row.get("type") == "assistant":
                        seen.setdefault(row["message"]["id"], row["message"]["usage"]["output_tokens"])
                        agents += sum(1 for b in row["message"]["content"]
                                      if b.get("type") == "tool_use" and b.get("name") in ("Agent", "Task"))
            return sum(seen.values()), agents
        main, agents = counted(os.path.join(DATA, "with_subagent.jsonl"))
        sub, _ = counted(os.path.join(DATA, "with_subagent", "subagents", "agent-a9d2ba53c9bb5f5ca.jsonl"))
        out = self.run_check().stdout
        line = next(l for l in out.splitlines() if "Расход: вывод, токенов" in l)
        self.assertIn(f"{main + sub:,}".replace(",", " ") + f" (агенты {sub:,})".replace(",", " "), line)
        self.assertIn(f"Агентов запущено — {agents} (", out)
        self.assertEqual(agents, 1)
        self.assertEqual(self.mark("Строка счётчика «Объём:»", out), "НЕТ")
        os.makedirs(os.path.join(self.p, "route", "reports"))  # подробности хода — в отчёте, в чат — абзац
        with open(os.path.join(self.p, "route", "reports", "2026-12-13-шаг-1.md"), "w") as handle:
            handle.write("Чем сделано: тесты.\nОбъём: 1 заход.\n")
        out = self.run_check().stdout
        self.assertEqual(self.mark("Строка счётчика «Объём:»", out), "да ")
        self.assertEqual(self.mark("Строка «Чем сделано»", out), "да ")

    def test_save_appends_a_machine_readable_row(self):
        os.makedirs(os.path.join(self.home, ".claude", "ecc-local"))
        result = self.run_check("--save")
        with open(os.path.join(self.home, ".claude", "ecc-local", "provodnik-scores.jsonl")) as handle:
            row = json.loads(handle.read().splitlines()[-1])
        passed = int(re.search(r"Пройдено (\d+) из", result.stdout).group(1))
        self.assertEqual((row["project"], row["passed"]), (self.p, passed))
        self.assertIn("Смета есть", row["failed"])

    def test_save_works_on_a_fresh_machine(self):
        """Папки ~/.claude/ecc-local ещё нет — --save падал с FileNotFoundError после печати отчёта."""
        result = self.run_check("--save")
        self.assertEqual(result.returncode, 0, result.stderr[-300:])
        self.assertTrue(os.path.exists(os.path.join(self.home, ".claude", "ecc-local", "provodnik-scores.jsonl")))

