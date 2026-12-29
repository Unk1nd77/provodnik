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

    def test_missing_folder_is_named_and_refused(self):
        nowhere = os.path.join(self.project, "nowhere")
        for args in (("lint", nowhere), ("match", nowhere), ("check", nowhere), ("take", nowhere, "py")):
            code, out = self.run_main(*args)
            self.assertEqual(code, 1, args)
            self.assertIn(f"папки нет: {nowhere}", out, args)
        self.assertFalse(os.path.exists(nowhere))

    def test_lint_of_empty_folder_is_not_an_error(self):
        empty = os.path.join(self.project, "empty")
        os.makedirs(empty)
        code, out = self.run_main("lint", empty)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Книга пуста: {empty}", out)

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
        for ext in (".py", ".ts", ".js", ".rs", ".go", ".rb", ".kt", ".tsx", ".yml"):
            with self.subTest(ext):
                self.put("src/bot" + ext, "import anthropic\n")
                self.assertIn("api", craft.needed(self.project))
                os.remove(os.path.join(self.project, "src", "bot" + ext))
        self.put("src/notes.txt", "import anthropic\n")  # проза не код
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


class GapTest(unittest.TestCase):
    """Пробел книги: код технологии, под которую записи нет, — ворота и check говорят об этом, а не молчат."""

    setUp, tearDown = CraftTest.setUp, CraftTest.tearDown  # тот же стенд, без повтора тестов CraftTest
    entry, put, run_main, check = CraftTest.entry, CraftTest.put, CraftTest.run_main, CraftTest.check

    def gap(self, rel):
        return craft.gap_for_file(self.project, rel)

    def deviation(self, text):
        write(os.path.join(self.project, "route", "craft-deviations.md"), text)

    def test_code_without_any_entry_is_a_gap(self):
        self.assertEqual(self.gap("src/main.rs"), "rust")
        self.assertEqual(self.gap("web/app.tsx"), "typescript")

    def test_deviation_line_may_name_several_technologies(self):
        self.deviation("- gleam / wisp, `mist`: книги нет — по карточке 002 — слово пользователя\n")
        self.assertEqual({"gleam", "wisp", "mist"} - craft.noted(self.project), set())
        self.assertIsNone(self.gap("src/app.gleam"))

    def test_niche_languages_are_a_gap_not_silence(self):
        """Опыт 13.12: Gleam и Zig ворота не видели — пробел книги не звучал."""
        for rel, tech in (("src/app.gleam", "gleam"), ("src/main.zig", "zig"), ("lib/a.ex", "elixir"),
                          ("fw/main.c", "c"), ("app/lib/main.dart", "dart")):
            with self.subTest(rel):
                self.assertEqual(self.gap(rel), tech)

    def test_ci_folder_and_path_masks_are_seen(self):
        self.entry("gha", API.replace("id: api", "id: gha").replace(
            "deps=pypi:anthropic,npm:@anthropic-ai/sdk; code=import anthropic|from anthropic", "files=.github/workflows/*.yml"))
        self.put(".github/workflows/ci.yml", "on: push\n")
        self.put(".hidden/x.yml", "on: push\n")
        self.assertIn(".github/workflows/ci.yml", list(craft.project_files(self.project)))
        self.assertNotIn(".hidden/x.yml", list(craft.project_files(self.project)))
        self.assertIn("gha", craft.needed(self.project))

    def test_covered_technology_and_non_code_are_not_a_gap(self):
        for rel in ("src/app.py", "README.md", "data.json", "main.rsx", "Makefile"):
            with self.subTest(rel):
                self.assertIsNone(self.gap(rel))

    def test_entry_for_the_extension_closes_the_gap(self):
        self.entry("rs", "---\nid: rs\nприменяется: ext=.rs\n---\n## Коротко\nтак\n")
        self.assertIsNone(self.gap("src/main.rs"))

    def test_code_pattern_entry_does_not_cover_a_language(self):
        self.assertEqual(self.gap("bot.ts"), "typescript")  # запись api — про библиотеку, не про язык

    def test_deviation_line_opens_the_gap(self):
        for line in ("rust: книги нет — по doc.rust-lang.org — слово владельца\n",
                     "- `rust`: книги нет — так решили\n", "* Rust: делаем по образцу\n"):
            with self.subTest(line):
                self.deviation(line)
                self.assertIsNone(self.gap("src/main.rs"))

    def test_other_or_inline_mention_does_not_open_the_gap(self):
        for line in ("go: книги нет\n", "python: пишем как rust\n", "rust:\n", "rustc: x\n"):
            with self.subTest(line):
                self.deviation(line)
                self.assertEqual(self.gap("src/main.rs"), "rust")

    def test_check_names_the_empty_book(self):
        self.put("src/main.rs", "fn main() {}\n")
        self.put("src/lib.rs")
        code, out = self.check()
        self.assertEqual(code, 1, out)
        self.assertIn("книга пуста для rust", out)
        self.assertIn("и ещё 1", out)

    def test_check_passes_after_deviation_but_still_shows_it(self):
        self.put("src/main.rs")
        self.deviation("rust: книги нет — делаем по официальной книге — слово владельца\n")
        code, out = self.check()
        self.assertEqual(code, 0, out)
        self.assertIn("rust: книги нет, отступление записано", out)

    def test_check_ignores_skipped_folders(self):
        self.put("node_modules/x/index.js")
        self.put("target/debug/build.rs")
        self.assertEqual(self.check()[0], 0)

    def test_match_shows_the_gap(self):
        self.put("cmd/main.go")
        code, out = self.run_main("match", self.project)
        self.assertEqual(code, 0)
        self.assertIn("ПРОБЕЛ — go", out)


class LintTest(unittest.TestCase):
    """craft.py lint: кривая запись не должна попасть в main (шаг CI)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.realpath(self.tmp.name)
        self.today = datetime.date.today()

    def tearDown(self):
        self.tmp.cleanup()

    def text(self, checked=None, short="- делай так", **fields):
        head = {"id": "py", "вид": "основа", "применяется": "ext=.py", "проверено": checked or self.today.isoformat(),
                "статус": "черновик", "источники": "https://a.example/x https://b.example/y", "проверки": "true"}
        head.update(fields)
        lines = "".join(f"{k}: {v}\n" for k, v in head.items() if v is not None)
        return f"---\n{lines}---\n# Запись\n\n## Коротко\n\n{short}\n\n## Устройство\n\n- подробно\n"

    def lint(self, text, name="py.md"):
        path = os.path.join(self.dir, name)
        write(path, text)
        return craft.lint_entry(craft.parse(path))

    def run_lint(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = craft.cmd_lint(self.dir)
        return code, out.getvalue()

    def test_good_entry_is_clean(self):
        self.assertEqual(self.lint(self.text()), ([], []))

    def test_each_required_field(self):
        for key in craft.REQUIRED:
            with self.subTest(key):
                errors, _ = self.lint(self.text(**{key: None}))
                self.assertTrue(any(f"«{key}»" in e for e in errors), errors)

    def test_cover_field_is_optional(self):
        self.assertEqual(self.lint(self.text(покрывает=None))[0], [])

    def test_kind_is_base_or_recipe_only(self):
        self.assertEqual(self.lint(self.text(вид="рецепт"))[0], [])
        for kind in ("основы", "Рецепт", "приём"):
            with self.subTest(kind):
                self.assertEqual(len(self.lint(self.text(вид=kind))[0]), 1)

    def test_two_links_needed(self):
        one = self.lint(self.text(источники="https://a.example/x"))[0]
        words = self.lint(self.text(источники="документация память"))[0]
        self.assertEqual((len(one), len(words)), (1, 1), (one, words))
        self.assertEqual(self.lint(self.text(источники="http://a.example/x https://b.example"))[0], [])

    def test_rule_must_have_a_known_key(self):
        self.assertEqual(len(self.lint(self.text(применяется="всегда"))[0]), 1)
        self.assertEqual(self.lint(self.text(применяется="files=Dockerfile"))[0], [])

    def test_broken_code_pattern_is_an_error(self):
        errors = self.lint(self.text(применяется="code=import (anthropic"))[0]
        self.assertTrue(any("регулярное" in e for e in errors), errors)
        self.assertEqual(self.lint(self.text(применяется="code=import anthropic|from x"))[0], [])

    def test_date_format(self):
        for bad in ("04.12.2026", "20261204", "2026-13-01", "декабрь"):
            with self.subTest(bad):
                self.assertEqual(len(self.lint(self.text(checked=bad))[0]), 1)

    def test_date_age_boundary(self):
        day = datetime.timedelta(days=1)
        self.assertEqual(self.lint(self.text(checked=(self.today - 90 * day).isoformat())), ([], []))
        errors, warns = self.lint(self.text(checked=(self.today - 91 * day).isoformat()))
        self.assertEqual((errors, len(warns)), ([], 1))
        self.assertEqual(len(self.lint(self.text(checked=(self.today + day).isoformat()))[0]), 1)

    def test_short_section_size(self):
        self.assertEqual(self.lint(self.text(short="я" * 1200)), ([], []))  # предел 1200 — слово владельца 13.12
        errors, warns = self.lint(self.text(short="я" * 1250))
        self.assertEqual((errors, len(warns)), ([], 1))
        self.assertEqual(len(self.lint(self.text(short="я" * 1321))[0]), 1)

    def test_short_section_is_required(self):
        errors = self.lint(self.text().replace("## Коротко", "## Кратко"))[0]
        self.assertTrue(any("Коротко" in e for e in errors), errors)

    def test_whole_entry_size(self):
        base = len(self.text())
        self.assertEqual(self.lint(self.text() + "я" * (6000 - base)), ([], []))
        self.assertEqual(len(self.lint(self.text() + "я" * (6001 - base))[1]), 1)
        self.assertEqual(len(self.lint(self.text() + "я" * (6601 - base))[0]), 1)

    def test_size_counts_letters_not_bytes(self):
        self.assertEqual(self.lint(self.text(short="я" * 900))[1], [])  # 1800 байт, 900 знаков

    def test_command_fails_on_error_passes_on_warning(self):
        write(os.path.join(self.dir, "py.md"), self.text(short="я" * 1050))
        write(os.path.join(self.dir, "README.md"), "# не запись\n")
        self.assertEqual(self.run_lint()[0], 0)
        write(os.path.join(self.dir, "bad.md"), self.text(id="bad", вид="приём"))
        code, out = self.run_lint()
        self.assertEqual(code, 1, out)
        self.assertIn("bad.md", out)

    def test_file_without_header_is_an_error(self):
        write(os.path.join(self.dir, "loose.md"), "# без заголовка\next=.py\n")
        self.assertEqual(self.run_lint()[0], 1)

    def test_duplicate_id_is_an_error(self):
        write(os.path.join(self.dir, "a.md"), self.text())
        write(os.path.join(self.dir, "b.md"), self.text())
        code, out = self.run_lint()
        self.assertEqual(code, 1, out)
        self.assertIn("уже у a.md", out)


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
