"""Пары к правилам оград: отказ и похожее законное действие, которое проходит (восьмая очередь 14.12).

Ночью 48 из 53 правил ни разу не сработали — живьём их никто не проверял. Сверка набора (docs/runs/fences-
2026-12-14.md, раздел «Пары»): у этих правил не было теста на законный пропуск рядом с отказом или теста,
доводящего до отказа через проверку конца хода. Остальные пары — в test_hooks.py и test_rules.py.
"""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_hooks  # noqa: E402 — базовые классы берём через модуль: иначе их тесты прогнались бы второй раз
import test_rules  # noqa: E402

import holdout  # noqa: E402 — test_rules положил scripts в путь
import rules  # noqa: E402


class GuardPairs(test_hooks.Hooks):
    hook = test_hooks.GUARD

    def test_private_data_ask_and_ordinary_home_files_pass(self):
        """личные-данные: история оболочки и связка ключей — вопрос; соседние файлы дома и справка security — нет."""
        for command in ("cat ~/.zsh_history", "security find-generic-password -s x", "ls ~/Library/Cookies/"):
            with self.subTest(ask=command):
                self.assertEqual(self.bash(command), "ask")
        for command in ("cat ~/.zshrc", "ls ~/Library/Caches", "security help", "grep history README.md"):
            with self.subTest(allow=command):
                self.assertEqual(self.bash(command), "allow")

    def test_docker_ask_and_reading_containers_pass(self):
        """docker: остановка и смена контейнеров — вопрос; чтение состояния и сборка — нет."""
        for command in ("docker stop web", "docker compose down", "docker-compose rm -f"):
            with self.subTest(ask=command):
                self.assertEqual(self.bash(command), "ask")
        for command in ("docker ps", "docker logs web", "docker compose ps", "docker build -t x ."):
            with self.subTest(allow=command):
                self.assertEqual(self.bash(command), "allow")

    def test_acceptor_reads_and_runs_but_does_not_write(self):
        """приёмщик-не-правит: запись в проект — отказ; чтение, запуск и запись вне проекта — проходят."""
        code = os.path.join(self.p, "app.py")
        self.assertEqual(self.decide("Write", {"file_path": code, "content": "x"}, role="приёмщик"), "deny")
        self.assertEqual(self.decide("Read", {"file_path": code}, role="приёмщик"), "allow")
        self.assertEqual(self.bash("python3 -m unittest discover -s tests", role="приёмщик"), "allow")
        outside = os.path.join(self.home, "notes", "a.md")
        self.assertEqual(self.decide("Write", {"file_path": outside, "content": "x"}, role="приёмщик"), "allow")


class GatePairs(test_hooks.Hooks):
    hook = test_hooks.GATE

    def test_hand_card_denied_and_reading_or_other_route_files_pass(self):
        """карточка-рукой: Write/heredoc в route/decisions — отказ; чтение карточки и запись рядом — нет."""
        card = os.path.join(self.p, "route", "decisions", "001-zig.md")
        self.assertEqual(self.decide("Write", {"file_path": card, "content": "# Решение\n"}), "deny")
        self.assertEqual(self.decide("Read", {"file_path": card}), "allow")
        self.assertEqual(self.bash("cat route/decisions/001-zig.md"), "allow")
        for rel in ("route/decisions-notes.md", "route/reviews-plan.md", "docs/decisions/001.md"):
            with self.subTest(allow=rel):
                self.assertEqual(self.decide("Write", {"file_path": os.path.join(self.p, rel), "content": "x"}),
                                 "allow")


class RouteHeadPairs(test_rules.Project):
    """масштаб и бюджет: нет строки — нарушение; строка в любом принятом виде — нет."""

    def found(self):
        return " ".join(rules.quick_checks(self.p))

    def test_scale_and_budget(self):
        self.route(head="")
        found = self.found()
        self.assertIn("не назван масштаб", found)
        self.assertIn("не записан бюджет", found)
        for head in ("**Масштаб:** один человек\n\n**Бюджет:** 5 заходов\n\n",
                     "**Масштаб**: команда из трёх\n\n**Бюджет первой версии:** $20\n\n"):
            with self.subTest(head=head):
                self.route(head=head)
                found = self.found()
                self.assertNotIn("не назван масштаб", found)
                self.assertNotIn("не записан бюджет", found)


class CraftPairs(test_rules.Project):
    """Проверки конца хода для кода: каждое нарушение — и похожее законное состояние без него."""

    def setUp(self):  # стенд CraftChecksTest (маршрут и код на zig) — без повтора его тестов
        super().setUp()
        self.route()
        self.put("src/main.zig", "x\n")

    def found(self):
        return " ".join(rules.craft_checks(self.p))

    def test_costs_gitignore_scenarios_pass_when_present(self):
        hold = os.path.join(self.base, "holdout")
        with mock.patch.object(holdout, "HOLDOUT", hold):
            found = self.found()
            self.assertIn("а сметы нет", found)
            self.assertIn("а .gitignore нет", found)
            self.assertIn("а скрытых сценариев нет", found)
            self.route(body="## Смета\n\n$5\n")
            self.put(".gitignore", ".env\n")
            path = holdout.scenarios_path(self.p)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write("## Сценарий 1: войти\n")
            found = self.found()
        for gone in ("а сметы нет", "а .gitignore нет", "а скрытых сценариев нет"):
            self.assertNotIn(gone, found)
        self.route(body="Режим: Оживление\n")  # оживление — без сметы
        self.assertNotIn("а сметы нет", self.found())
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.put("docs/product/costs.md", "$5\n")
        self.route()
        self.assertNotIn("а сметы нет", self.found())

    def test_report_without_before_code_line(self):
        """отчёт-без-до-кода: отчёт шага без строки «До кода» — нарушение; со строкой — этого нарушения нет."""
        self.put("route/reports/2026-12-13-шаг-1.md", "Сделано: вход.\n")
        self.assertIn("в отчёте шага нет строки «До кода»", self.found())
        self.put("route/reports/2026-12-13-шаг-1.md", "До кода: книга zig пуста; библиотека — пусто; эталон — нет.\n")
        self.assertNotIn("в отчёте шага нет строки «До кода»", self.found())

    def test_hand_card_is_broken_signed_by_word_is_not(self):
        """негодные-карточки через craft_checks: свежая карточка рукой — нарушение; «по слову пользователя» — нет."""
        self.put("route/decisions/001-zig.md", "# Решение: zig\n\nВердикт: брать\n")
        self.assertIn("негодные карточки решений", self.found())
        os.remove(os.path.join(self.p, "route", "decisions", "001-zig.md"))
        self.assertNotIn("негодные карточки решений", self.found())


if __name__ == "__main__":
    unittest.main()
