"""Книга крафта craft.py: какие записи нужны файлу и проекту, что снимает требование, что отмечает take.

На missing_for_file опираются ворота кода (hooks/gate.py): ошибка здесь — либо код без инструкции,
либо ворота, которые не дают писать код вовсе.
"""
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import craft  # noqa: E402

PY = """---
id: py
вид: основа
применяется: ext=.py; files=pyproject.toml,requirements*.txt
покрывает: pypi:pytest, pypi:ruff
проверено: {checked}
статус: черновик
источники: https://a.example https://b.example
проверки: {checks}
---
# Основа

## Коротко

- делай так

## Устройство

- подробно
"""

API = """---
id: api
вид: основа
применяется: deps=pypi:anthropic,npm:@anthropic-ai/sdk; code=import anthropic|from anthropic
проверено: 2026-12-01
---
## Коротко
ключи из окружения
"""


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


class CraftTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.book_dir = os.path.join(base, "craft")
        self.project = os.path.join(base, "proj")
        os.makedirs(self.project)
        write(os.path.join(self.project, "ROUTE.md"), "# Маршрут\n")
        self.entry("py", PY.format(checked=datetime.date.today().isoformat(), checks="true"))
        self.entry("api", API)
        self.old_book = craft.BOOK
        craft.BOOK = self.book_dir

    def tearDown(self):
        craft.BOOK = self.old_book
        self.tmp.cleanup()

    def entry(self, name, text):
        write(os.path.join(self.book_dir, name + ".md"), text)

    def put(self, rel, text=""):
        write(os.path.join(self.project, rel), text)

    def missing(self, rel, content=""):
        return [e["id"] for e in craft.missing_for_file(self.project, rel, content)]

    def run_main(self, *args):
        old = sys.argv
        sys.argv = ["craft.py", *args]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = craft.main()
        finally:
            sys.argv = old
        return code, out.getvalue()

    # ---------- какие записи нужны файлу (ворота) ----------

    def test_file_by_extension_needs_entry(self):
        self.assertEqual(self.missing("src/app.py"), ["py"])

    def test_similar_extension_is_not_matched(self):
        for rel in ("app.pyc", "app.pyi", "notes.py.md", "py"):
            self.assertEqual(self.missing(rel), [], rel)

    def test_file_by_name_pattern_in_subfolder(self):
        self.assertEqual(self.missing("sub/requirements-dev.txt"), ["py"])
        self.assertEqual(self.missing("deep/pyproject.toml"), ["py"])

    def test_name_pattern_is_whole_name(self):
        self.assertEqual(self.missing("requirements.txt.bak"), [])
        self.assertEqual(self.missing("old-pyproject.toml"), [])

    def test_code_pattern_each_alternative(self):
        self.assertEqual(self.missing("bot.ts", "import anthropic\n"), ["api"])
        self.assertEqual(self.missing("bot.ts", "x\nfrom anthropic import A\n"), ["api"])

    def test_file_pattern_with_slash_matches_path(self):
        self.entry("gha", "---\nid: gha\nприменяется: files=.github/workflows/*.yml,action.yml\n---\n")
        self.assertEqual(self.missing(".github/workflows/ci.yml"), ["gha"])
        self.assertEqual(self.missing("sub/action.yml"), ["gha"])
        self.assertEqual(self.missing("ci.yml"), [])
        self.assertEqual(self.missing("other/workflows/ci.yml"), [])

    def test_code_pattern_ignores_prose_files(self):
        for rel in ("README.md", "docs/notes.txt", "guide.rst", "NOTES.MD"):
            self.assertEqual(self.missing(rel, "import anthropic\n"), [], rel)
        self.assertEqual(self.missing("README.md", ""), [])

    def test_code_pattern_needs_content(self):
        self.assertEqual(self.missing("bot.ts", ""), [])
        self.assertEqual(self.missing("bot.ts", "import requests\n"), [])

    def test_entry_without_rule_never_applies(self):
        self.entry("empty", "---\nid: empty\n---\n## Коротко\nничего\n")
        self.assertEqual(self.missing("a.ts", "import anthropic"), ["api"])

    def test_short_section_reaches_gate(self):
        entry = craft.missing_for_file(self.project, "a.py", "")[0]
        self.assertEqual(entry["short"], "- делай так")
        self.assertNotIn("подробно", entry["short"])

    def test_code_pattern_may_contain_equals_and_comma(self):
        self.entry("keys", "---\nid: keys\nприменяется: code=api_key\\s*=\\s*\"|\\d{3,4}-secret\n---\n")
        self.assertEqual(self.missing("a.ts", 'api_key = "x"'), ["keys"])
        self.assertEqual(self.missing("a.ts", "use 1234-secret"), ["keys"])
        self.assertEqual(self.missing("a.ts", "api_key"), [])

    def test_id_comes_from_header_not_file_name(self):
        self.entry("file-name", "---\nid: real-id\nприменяется: ext=.rb\n---\n")
        self.assertEqual(self.missing("a.rb"), ["real-id"])

    # ---------- что снимает требование ----------

    def test_taken_entry_is_not_missing(self):
        write(os.path.join(self.project, "route", "craft.json"), json.dumps({"py": {"date": "2026-12-01"}}))
        self.assertEqual(self.missing("a.py", "import anthropic"), ["api"])

    def test_waiver_line_removes_requirement(self):
        for line in ("py: не применяем — скрипт на один раз",
                     "- `py`: Не применяем, человек сказал",
                     "  * py : не применяем"):
            write(os.path.join(self.project, "route", "craft-deviations.md"), "# Отступления\n" + line + "\n")
            self.assertEqual(self.missing("a.py"), [], line)

    def test_deviation_is_not_waiver(self):
        write(os.path.join(self.project, "route", "craft-deviations.md"),
              "py: делаем иначе — тесты в src — слово человека\n")
        self.assertEqual(self.missing("a.py"), ["py"])

    def test_waiver_of_other_entry_does_not_count(self):
        write(os.path.join(self.project, "route", "craft-deviations.md"),
              "py-extra: не применяем\napi: не применяем\nсм. py: не применяем\n")
        self.assertEqual(self.missing("a.py", "import anthropic"), ["py"])

    def test_broken_taken_file_means_nothing_taken(self):
        for text in ("{не json", '["py"]'):
            write(os.path.join(self.project, "route", "craft.json"), text)
            self.assertEqual(self.missing("a.py"), ["py"], text)

    # ---------- take ----------

    def test_take_marks_entry_and_keeps_others(self):
        write(os.path.join(self.project, "route", "craft.json"), json.dumps({"api": {"date": "2026-11-01"}}))
        code, out = self.run_main("take", self.project, "py")
        self.assertEqual(code, 0)
        self.assertIn("## Устройство", out)  # запись целиком, а не только «Коротко»
        data = craft.taken(self.project)
        self.assertEqual(set(data), {"py", "api"})
        self.assertEqual(data["py"]["date"], datetime.date.today().isoformat())
        self.assertEqual(data["py"]["checked"], datetime.date.today().isoformat())
        self.assertEqual(self.missing("a.py", "import anthropic"), [])

    def test_take_unknown_id_writes_nothing(self):
        code, out = self.run_main("take", self.project, "nope")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(os.path.join(self.project, "route", "craft.json")))

    def test_project_without_route_is_refused(self):
        os.remove(os.path.join(self.project, "ROUTE.md"))
        for command in ("take", "check", "match"):
            code, _ = self.run_main(command, self.project, "py")
            self.assertEqual(code, 1, command)
        self.assertFalse(os.path.exists(os.path.join(self.project, "route")))

    # ---------- что нужно проекту ----------

    def test_needed_by_dependency(self):
        self.put("pyproject.toml", '[project]\nname="x"\ndependencies=["anthropic>=1"]\n')
        self.assertEqual(sorted(craft.needed(self.project)), ["api", "py"])

    def test_needed_by_code_only_in_code_files(self):
        self.put("README.md", "import anthropic\n")
        self.assertEqual(craft.needed(self.project), [])
        self.put("bot.js", "// import anthropic\n")
        self.assertEqual(craft.needed(self.project), ["api"])

    def test_code_is_read_in_each_code_language(self):
        for ext in (".py", ".ts", ".js", ".rs", ".go"):
            with self.subTest(ext):
                self.put("src/bot" + ext, "import anthropic\n")
                self.assertIn("api", craft.needed(self.project))
                os.remove(os.path.join(self.project, "src", "bot" + ext))
        self.put("src/bot.rb", "import anthropic\n")
        self.assertNotIn("api", craft.needed(self.project))

    def test_skipped_folders_do_not_count(self):
        for folder in ("node_modules", ".venv", "route", ".hidden", "build"):
            self.put(f"{folder}/x.py")
        self.assertEqual(craft.needed(self.project), [])
        self.put("src/x.py")
        self.assertEqual(craft.needed(self.project), ["py"])

    def test_github_folder_is_scanned(self):
        self.entry("gha", "---\nid: gha\nприменяется: files=.github/workflows/*.yml\n---\n")
        self.put(".github/workflows/ci.yml", "on: push\n")
        self.put(".hidden/workflows/ci.yml", "on: push\n")
        self.assertEqual(craft.needed(self.project), ["gha"])

    # ---------- check ----------

    def check(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = craft.cmd_check(self.project)
        return code, out.getvalue()

    def test_check_fails_when_needed_entry_not_taken(self):
        self.put("a.py")
        code, out = self.check()
        self.assertEqual(code, 1, out)

    def test_check_passes_when_waived(self):
        self.put("a.py")
        write(os.path.join(self.project, "route", "craft-deviations.md"), "- py: не применяем — так решили\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("py: не применяем", out)  # отступление видно ревьюеру

    def test_check_runs_each_command_of_taken_entry(self):
        self.entry("py", PY.format(checked="2026-12-01", checks="true || test -f marker"))
        self.put("a.py")
        self.run_main("take", self.project, "py")
        code, out = self.check()
        self.assertEqual(code, 1, out)  # «||» разделяет команды, а не «или» оболочки
        self.put("marker")
        code, out = self.check()
        self.assertEqual(code, 0, out)

    def test_entry_without_checks_and_covers(self):
        self.entry("bare", "---\nid: bare\nприменяется: ext=.rb\n---\n")
        bare = craft.book()["bare"]
        self.assertEqual((bare["checks"], bare["covers"], bare["sources"]), ([], [], []))
        self.put("a.rb")
        self.run_main("take", self.project, "bare")
        self.assertEqual(self.check()[0], 0)

    def test_vanished_entry_does_not_hide_later_checks(self):
        self.entry("py", PY.format(checked="2026-12-01", checks="false"))
        write(os.path.join(self.project, "route", "craft.json"),
              json.dumps({"gone": {"date": "2026-11-01"}, "py": {"date": "2026-11-01"}}))
        code, out = self.check()
        self.assertEqual(code, 1, out)

    def test_check_runs_in_project_folder(self):
        self.entry("py", PY.format(checked="2026-12-01", checks="test -f ROUTE.md"))
        self.run_main("take", self.project, "py")
        self.assertEqual(self.check()[0], 0)

    # ---------- записи книги ----------

    def test_stale_after_90_days(self):
        today = datetime.date.today()
        self.assertFalse(craft.stale({"checked": (today - datetime.timedelta(days=90)).isoformat()}))
        self.assertTrue(craft.stale({"checked": (today - datetime.timedelta(days=91)).isoformat()}))
        self.assertTrue(craft.stale({"checked": "давно"}))

    def test_book_skips_readme_and_files_without_header(self):
        write(os.path.join(self.book_dir, "README.md"), PY.format(checked="2026-12-01", checks="true").replace("id: py", "id: readme"))
        write(os.path.join(self.book_dir, "loose.md"), "# без заголовка\next=.py\n")
        write(os.path.join(self.book_dir, "noid.md"), "---\nвид: рецепт\n---\n")
        self.assertEqual(sorted(craft.book()), ["api", "noid", "py"])


class RealBookTest(unittest.TestCase):
    """Настоящие записи книги: заголовок разбирается так, как его понимают ворота."""

    def setUp(self):
        self.old_book = craft.BOOK
        craft.BOOK = os.path.join(REPO, "craft")
        self.entries = craft.book()

    def tearDown(self):
        craft.BOOK = self.old_book

    def test_python_entry(self):
        entry = self.entries["python"]
        self.assertTrue(craft.applies_to_file(entry, "src/pkg/app.py"))
        self.assertTrue(craft.applies_to_file(entry, "requirements-dev.txt"))
        self.assertFalse(craft.applies_to_file(entry, "app.ts", "import os"))
        self.assertEqual(len(entry["checks"]), 3)
        self.assertTrue(entry["short"].startswith("- Проект и зависимости"))
        self.assertEqual(entry["covers"], ["pypi:pytest", "pypi:ruff"])

    def test_claude_api_entry(self):
        entry = self.entries["claude-api"]
        self.assertTrue(craft.applies_to_file(entry, "bot.ts", 'import x from "@anthropic-ai/sdk"'))
        self.assertTrue(craft.applies_to_file(entry, "a.go", 'url := "https://api.anthropic.com/v1"'))
        self.assertFalse(craft.applies_to_file(entry, "a.go", 'url := "https://apixanthropic.com"'))
        self.assertIn("pypi:anthropic", entry["rule"]["deps"])


if __name__ == "__main__":
    unittest.main()
