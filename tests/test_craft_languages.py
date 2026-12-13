"""Записи-основы книги крафта по языкам: заголовок по правилам craft/README.md."""
import os
import re
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import craft  # noqa: E402

LANGUAGES = ["python", "typescript", "javascript-node", "go", "rust", "java", "kotlin",
             "swift", "csharp-dotnet", "php", "ruby", "cpp"]
SECTIONS = ["## Коротко", "## Устройство", "## Запрещено", "## Частые ошибки", "## Готово, когда"]


class LanguageEntriesTest(unittest.TestCase):
    def setUp(self):
        self.old_book = craft.BOOK
        craft.BOOK = os.path.join(REPO, "craft")
        self.entries = craft.book()

    def tearDown(self):
        craft.BOOK = self.old_book

    def test_each_entry_follows_the_format(self):
        for rid in LANGUAGES:
            with self.subTest(rid):
                entry = self.entries[rid]
                self.assertEqual(entry["kind"], "основа")
                self.assertTrue(entry["status"].startswith(("черновик", "проверено в прогоне")))
                self.assertGreaterEqual(len(entry["sources"]), 2)
                self.assertTrue(all(s.startswith("https://") for s in entry["sources"]))
                self.assertTrue(entry["checks"])
                self.assertTrue(entry["rule"]["ext"] or entry["rule"]["files"])
                self.assertLessEqual(len(entry["text"]), 6000)
                self.assertTrue(0 < len(entry["short"]) <= craft.SHORT_LIMIT * 1.1)  # предел — слово владельца 13.12
                for section in SECTIONS:
                    self.assertIn(section, entry["text"])

    def test_run_mark_points_to_a_real_report(self):
        """«проверено в прогоне» без отчёта о прогоне — отметка без прогона: такой статус тест не пускает."""
        for rid, entry in self.entries.items():
            if not entry["status"].startswith("проверено в прогоне"):
                continue
            with self.subTest(rid):
                reports = re.findall(r"docs/runs/[\w./-]+[\w/]", entry["status"])
                self.assertTrue(reports, f"{rid}: в статусе нет ссылки на docs/runs/…")
                for rel in reports:
                    self.assertTrue(os.path.exists(os.path.join(REPO, rel)), f"{rid}: нет файла {rel}")

    def test_entry_is_found_by_its_files(self):
        cases = {"typescript": "src/app.ts", "javascript-node": "package.json", "go": "go.mod",
                 "rust": "Cargo.toml", "java": "src/main/java/App.java", "kotlin": "src/main/kotlin/App.kt",
                 "swift": "Package.swift", "csharp-dotnet": "src/Api/Api.csproj", "php": "composer.json",
                 "ruby": "Gemfile", "cpp": "CMakeLists.txt", "python": "pyproject.toml"}
        for rid, rel in cases.items():
            with self.subTest(rid):
                self.assertTrue(craft.applies_to_file(self.entries[rid], rel))

    def test_languages_do_not_claim_each_other(self):
        self.assertFalse(craft.applies_to_file(self.entries["java"], "App.kt"))
        self.assertFalse(craft.applies_to_file(self.entries["kotlin"], "App.java"))
        self.assertFalse(craft.applies_to_file(self.entries["javascript-node"], "app.ts"))
        self.assertFalse(craft.applies_to_file(self.entries["typescript"], "app.js"))
        self.assertFalse(craft.applies_to_file(self.entries["cpp"], "main.c"))


if __name__ == "__main__":
    unittest.main()
