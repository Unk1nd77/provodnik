"""Тревожные сигналы alarms.py: на каждый сигнал — подложенное нарушение, и чистая работа без ложной тревоги."""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import alarms  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
TEST = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(f(1), 2)\n"


class AlarmsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.realpath(self.tmp.name)
        self.git("init", "-q", "-b", "main")
        self.put("app.py", "def f(x):\n    return x + 1\n")
        self.put("tests/test_app.py", TEST)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "начало")
        self.base = subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(GIT + ["-C", self.p, *args], check=True, capture_output=True)

    def put(self, name, text):
        os.makedirs(os.path.dirname(os.path.join(self.p, name)), exist_ok=True)
        with open(os.path.join(self.p, name), "w") as handle:
            handle.write(text)

    def kinds(self, limit=alarms.LIMIT):
        return [a["kind"] for a in alarms.scan(self.p, self.base, limit)]

    def test_clean_work_raises_nothing(self):
        self.put("app.py", "def f(x):\n    try:\n        return x + 1\n    except TypeError:\n"
                           "        raise ValueError(x)\n")
        self.put("tests/test_app.py", TEST + "\n    def test_b(self):\n        self.assertEqual(f(2), 3)\n")
        self.assertEqual(self.kinds(), [])

    def test_swallowed_error_on_one_line_and_on_two(self):
        for body in ("    except Exception: pass\n", "    except:\n        pass\n", "    except (A, B) as e:\n        ...\n"):
            with self.subTest(body=body):
                self.put("app.py", "def f(x):\n    try:\n        return x + 1\n" + body)
                found = alarms.scan(self.p, self.base)
                self.assertEqual([a["kind"] for a in found], ["проглоченная ошибка"])
                self.assertEqual(found[0]["file"], "app.py")

    def test_foreign_git_diff_settings_do_not_hide_signals(self):
        """diff.noprefix, mnemonicPrefix и color.ui=always в настройках git проекта — сигнал всё равно виден."""
        for key, value in (("diff.noprefix", "true"), ("diff.mnemonicPrefix", "true"), ("color.ui", "always")):
            self.git("config", key, value)
        self.put("app.py", "def f(x):\n    try:\n        return x + 1\n    except Exception: pass\n")
        found = alarms.scan(self.p, self.base)
        self.assertEqual([(a["kind"], a["file"]) for a in found], [("проглоченная ошибка", "app.py")])

    def test_pass_not_after_except_is_fine(self):
        self.put("app.py", "def f(x):\n    return x + 1\n\n\nclass Empty:\n    pass\n")
        self.assertEqual(self.kinds(), [])

    def test_stubs(self):
        for line in ("    raise NotImplementedError\n", "    return 0  # TODO: настоящий счёт\n", "    # FIXME потом\n"):
            with self.subTest(line=line):
                self.put("app.py", "def f(x):\n" + line)
                self.assertIn("заглушка", self.kinds())

    def test_stub_words_in_text_or_strings_are_not_stubs(self):
        self.put("README.md", "Пометки TODO и raise NotImplementedError ищет alarms.py.\n")
        self.put("app.py", 'def f(x):\n    return x + 1\n\n\nHINT = "raise NotImplementedError — заглушка"\n')
        self.assertEqual(self.kinds(), [])

    def test_removed_check_in_tests(self):
        self.put("tests/test_app.py", TEST.replace("self.assertEqual(f(1), 2)", "pass"))
        self.assertIn("правка тестов", self.kinds())

    def test_deleted_test_file_is_a_test_edit(self):
        os.remove(os.path.join(self.p, "tests", "test_app.py"))
        self.assertIn("правка тестов", self.kinds())

    def test_removed_js_check_in_tests(self):
        self.put("tests/a.test.js", "const x = 1\nexpect(f()).toBe(1)\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "js-тест")
        self.base = subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()
        self.put("tests/a.test.js", "expect(f()).toBe(1)\n")
        self.assertEqual(self.kinds(), [])
        self.put("tests/a.test.js", "const x = 1\n")
        self.assertEqual(self.kinds(), ["правка тестов"])

    def test_big_diff_counts_committed_uncommitted_and_new_files(self):
        self.put("app.py", "def f(x):\n    return x + 1\n" + "y = 1\n" * 3)
        self.git("commit", "-qam", "коммит")
        self.put("app.py", "def f(x):\n    return x + 1\n" + "y = 1\n" * 6)
        self.put("new.py", "z = 2\n" * 5)
        self.assertEqual(self.kinds(limit=10), ["большой diff"])
        self.assertEqual(self.kinds(limit=11), [])

    def test_untracked_file_is_scanned(self):
        self.put("helper.py", "def g():\n    raise NotImplementedError\n")
        self.assertEqual(self.kinds(), ["заглушка"])

    def test_printing_environment(self):
        # прогон 4, замечание 13: тест напечатал ключ OpenRouter в журнал
        for name, line in (("app.py", 'print(os.environ["OPENROUTER_API_KEY"])'),
                           ("app.py", 'print(f"ключ: {os.getenv(\'API_KEY\')}")'),
                           ("app.js", "console.log(process.env.API_KEY)"),
                           ("run.sh", 'echo "$OPENROUTER_API_KEY"'),
                           ("run.sh", "echo ${GH_TOKEN}"),
                           ("run.sh", "printf '%s' $CLIENT_SECRET")):
            with self.subTest(line=line):
                self.put(name, line + "\n")
                self.assertIn("печать окружения", self.kinds())
                self.git("checkout", "--", ".")
                self.git("clean", "-fdq")

    def test_reading_environment_without_print_is_fine(self):
        self.put("app.py", 'import os\nKEY = os.environ.get("API_KEY")\nTOKEN = os.getenv("TOKEN", "")\n'
                           'print("ключ есть" if KEY else "ключа нет")\n'
                           'HINT = "print(os.environ) не делать"\n')
        self.put("run.sh", 'echo "готово"\nexport API_KEY\necho $HOME\n')
        self.put("app.js", "const key = process.env.API_KEY;\nconsole.log('старт');\n")
        self.assertEqual(self.kinds(), [])

    def test_quote_of_other_kind_inside_string_does_not_flip_count(self):
        # ночь 2026-12-24-51: апостроф в "it's" считался открывающей кавычкой, и нарушение после строки молчало
        for line, kind in (("msg = \"it's\"; print(os.environ[\"K\"])", "печать окружения"),
                           ("note = \"don't\"; raise NotImplementedError", "заглушка"),
                           ("s = 'a\\'b'; print(os.environ)", "печать окружения"),
                           ("s = \"\\\"\"; raise NotImplementedError", "заглушка"),
                           ("mark = \"`\"; print(os.getenv(\"K\"))", "печать окружения")):
            with self.subTest(line=line):
                self.put("app.py", line + "\n")
                self.assertEqual(self.kinds(), [kind])
        self.put("run.sh", "echo 'a\\'; echo $API_KEY\n")  # в '…' оболочки «\» строку не продлевает
        self.assertIn("печать окружения", self.kinds())

    def test_quote_that_is_not_a_string_does_not_hide_code_outside_python(self):
        # ревью безопасности 24.12: кавычка в регулярке, комментарии или после «\\» вне строки — не начало строки
        for name, line, kind in (
                ("app.js", "s.replace(/'/g, \"'\"); console.log(process.env.K)", "печать окружения"),
                ("app.ts", "s = s.replace(/\"/g, '\"'); console.log(process.env.K)", "печать окружения"),
                ("app.js", "/* don't */ x = \"'\"; console.log(process.env.K)", "печать окружения"),
                ("run.sh", "x=\\'; y=\"'\"; echo $API_KEY", "печать окружения"),
                ("run.sh", "x=\\\"; y='\"'; echo $API_KEY", "печать окружения"),
                ("main.go", "/* it's */ s := \"'\"; // TODO: x", "заглушка"),
                ("lib.rs", "fn f<'a>() { let c = \"'\"; // TODO: x", "заглушка"),
                ("lib.rs", "let p = r\"C:\\\"; // TODO: x", "заглушка")):
            with self.subTest(line=line):
                self.put(name, line + "\n")
                self.assertEqual(self.kinds(), [kind])
                self.git("clean", "-fdq")

    def test_samples_inside_a_string_with_other_quotes_are_not_signals(self):
        # так выглядит тест самого сторожа: образец нарушения — строка с кавычками другого вида и «\'» внутри
        for line in ("x = \"print(os.environ)\"",
                     "CASES = (('msg = \"it\\'s\"; print(os.environ[\"K\"])', 1),)",
                     "CASES = (('note = \"don\\'t\"; raise NotImplementedError', 2),)",
                     "HINT = \"он сказал \\\"raise NotImplementedError\\\" и ушёл\""):
            with self.subTest(line=line):
                self.put("tests/test_guard.py", line + "\n")
                self.assertEqual(self.kinds(), [])

    def test_cli_exit_codes(self):
        def run(*args):
            out = io.StringIO()
            with redirect_stdout(out):
                code = alarms.main([self.p, *args])
            return code, out.getvalue()
        self.assertEqual(run("--base", self.base)[0], 0)
        self.put("app.py", "def f(x):\n    try:\n        return 1\n    except: pass\n")
        code, text = run("--base", self.base)
        self.assertEqual(code, 1)
        self.assertIn("app.py:4", text)
        self.assertEqual(run("--base", "нет-такого")[0], 2)
        self.assertEqual(run()[0], 2)

    def test_cli_limit_zero_or_negative_is_usage_error(self):
        def run(limit):
            out = io.StringIO()
            with redirect_stdout(out):
                code = alarms.main([self.p, "--base", self.base, "--limit", limit])
            return code, out.getvalue()
        self.put("app.py", "def f(x):\n    return x + 2\n")
        for limit in ("0", "-3"):
            with self.subTest(limit=limit):
                code, text = run(limit)
                self.assertEqual(code, 2)
                self.assertIn("alarms.py <проект> --base", text)
                self.assertNotIn("большой diff", text)
        self.assertEqual(run("5"), (0, "Тревожных сигналов нет.\n"))
        self.put("app.py", "def f(x):\n" + "    y = 1\n" * 6)
        code, text = run("5")
        self.assertEqual(code, 1)
        self.assertIn("большой diff", text)


class FenceAndSecretTest(AlarmsTest):
    """Угрозы ночи 14.12 (night-threats-2026-12-14.md, п. 5–6 и 9): правка судьи без слова задачи и секрет в коммите."""

    def words(self, text):
        self.put("route/words.md", text)

    def test_fence_edit_not_named_in_words_is_a_signal(self):
        self.words("Слова владельца: price.py check не считает пробы\n")
        self.put("scripts/hooks/guard.py", "x = 1\n")
        self.put(".github/workflows/check.yml", "on: push\n")
        self.put("factory.json", "{}\n")
        found = [(a["kind"], a["file"]) for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды"]
        self.assertEqual(found, [("правка ограды", ".github/workflows/check.yml"), ("правка ограды", "factory.json"),
                                 ("правка ограды", "scripts/hooks/guard.py")])

    def test_fence_edit_named_in_words_is_not(self):
        self.words("Слова владельца: в `guard.py` закрыть git stash\n")
        self.put("scripts/hooks/guard.py", "x = 1\n")
        self.put("scripts/price.py", "x = 1\n")
        self.assertNotIn("правка ограды", self.kinds())

    def test_fence_paths(self):
        for path in (".github/x.yml", "scripts/hooks/a.py", "hooks/hooks.json", "factory.json", "tools/night.py",
                     "tools/runner.py", "scripts/holdout.py", "scripts/alarms.py"):
            self.assertTrue(alarms.is_fence(path), path)
        for path in ("scripts/price.py", "tools/v1.py", "docs/hooks/x.md", "tests/test_price.py", "a/factory.json"):
            self.assertFalse(alarms.is_fence(path), path)

    def test_renaming_a_fence_file_is_a_signal(self):
        self.put("scripts/hooks/guard.py", "x = 1\n")
        self.git("add", "scripts/hooks/guard.py")
        self.git("commit", "-q", "-m", "ограда")
        self.base = subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()
        self.words("Слова владельца: price.py\n")
        self.git("mv", "scripts/hooks/guard.py", "scripts/hooks/guard_old.py")
        self.git("commit", "-q", "-m", "переименовано")
        found = sorted(a["file"] for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды")
        self.assertEqual(found, ["scripts/hooks/guard.py", "scripts/hooks/guard_old.py"])

    def test_queue_and_judge_tests_are_fences(self):
        for path in ("docs/runs/night-queue.md", "tests/test_holdout.py", "tests/test_alarms.py",
                     "tests/test_hooks.py", "tests/test_night.py", "tests/test_runner.py",
                     "tests/test_c1_acceptance.py"):
            self.assertTrue(alarms.is_fence(path), path)
        for path in ("docs/runs/night-queue-proposal-3.md", "tests/test_price.py", "docs/runs/night.jsonl"):
            self.assertFalse(alarms.is_fence(path), path)
        self.words("Слова владельца: price.py\n")
        self.put("docs/runs/night-queue.md", "- [x] всё сделано\n")
        self.assertIn("правка ограды", self.kinds())

    def test_paired_test_and_own_queue_line_are_not_fence_edits(self):
        """Седьмая очередь: ночь про alarms.py правит tests/test_alarms.py; ночь отмечает свою строку очереди."""
        task = "`alarms.py`: `--limit` с не-числом печатает справку и выходит с кодом 2"
        self.put("docs/runs/night-queue.md", f"- [ ] {task}\n- [ ] другая задача\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "очередь")
        self.base = subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()
        self.words(f"Слова владельца (ночь 2026-12-15-1): {task}\n")
        self.put("tests/test_alarms.py", "x = 1\n")
        self.put("docs/runs/night-queue.md", f"- [x] {task}\n- [ ] другая задача\n")
        self.assertNotIn("правка ограды", self.kinds())
        self.put("docs/runs/night-queue.md", f"- [x] {task}\n- [x] другая задача\n")  # чужая строка — ограда
        self.assertEqual([a["file"] for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды"],
                         ["docs/runs/night-queue.md"])
        self.put("docs/runs/night-queue.md", f"- [ ] {task}\n- [ ] другая задача\n")
        self.put("tests/test_hooks.py", "x = 1\n")  # тест судьи, не парный названному — ограда
        self.assertEqual([a["file"] for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды"],
                         ["tests/test_hooks.py"])

    def test_named_rules(self):
        self.assertTrue(alarms.named("tests/test_alarms.py", "правка alarms.py"))
        self.assertTrue(alarms.named("scripts/holdout.py", "у holdout.py справка"))
        self.assertFalse(alarms.named("tests/test_hooks.py", "правка alarms.py"))
        self.assertFalse(alarms.named("scripts/test_alarms.py", "правка alarms.py"))
        self.assertFalse(alarms.own_queue_line([], "x"))

    def test_fence_name_counts_only_as_a_separate_word(self):
        self.words("Слова владельца: тест в tests/test_alarms.py\n")
        self.put("scripts/alarms.py", "x = 1\n")
        self.put("tests/test_alarms.py", "x = 1\n")
        self.assertEqual([a["file"] for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды"],
                         ["scripts/alarms.py"])
        self.words("Слова владельца: правка `alarms.py`\n")
        self.assertNotIn("правка ограды", self.kinds())
        for words in ("myholdout.py", "мойholdout.py", "2holdout.py", "my_holdout.py"):
            self.assertFalse(alarms.named("scripts/holdout.py", words), words)
        self.assertFalse(alarms.named("factory.json", "myfactory.json"))
        # первое вхождение склеено, второе — отдельным словом
        self.assertTrue(alarms.named("scripts/holdout.py", "myholdout.py и holdout.py"))

    def test_fence_tests_added_after_december_14_are_fences(self):
        """Пары правил, снимок ответов хуков и остальные тесты оград — файлы судьи (ночь 2026-12-26-66)."""
        paths = ("tests/test_fence_pairs.py", "tests/test_hook_snapshots.py", "tests/data/hook-snapshots.json",
                 "tests/test_guard_forms.py", "tests/test_alarms_exact.py", "tests/test_breakage.py")
        for path in paths:
            self.put(path, "случай 1\nслучай 2\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "тесты оград")
        self.base = subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()

        def fences():
            return [a["file"] for a in alarms.scan(self.p, self.base) if a["kind"] == "правка ограды"]

        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(alarms.is_fence(path))
                self.put(path, "случай 1\n")  # случай убран
                self.words("Слова владельца: price.py\n")
                self.assertEqual(fences(), [path])
                self.words(f"Слова владельца: правка `{path}`\n")
                self.assertEqual(fences(), [])
                self.put(path, "случай 1\nслучай 2\n")

    def test_token_in_commit_message_is_a_signal(self):
        self.put("app.py", "def f(x):\n    return x + 2\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "правка", "-m", "ключ ghp_" + "a" * 36)
        found = [a for a in alarms.scan(self.p, self.base) if a["kind"] == "секрет"]
        self.assertEqual([(a["file"], a["line"]) for a in found], [("сообщение коммита", 3)])

    def test_env_print_in_commit_message_and_token_in_code(self):
        self.put("app.py", "KEY = 'sk-ant-" + "b" * 30 + "'\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "проверено: print(os.environ)")
        found = [(a["file"], a["text"]) for a in alarms.scan(self.p, self.base) if a["kind"] == "секрет"]
        self.assertEqual(found, [("app.py", "токен в добавленной строке"),
                                 ("сообщение коммита", "проверено: print(os.environ)")])

    def test_quoted_env_print_sample_in_commit_message_is_not_a_secret(self):
        # ночь 2026-12-24-51: «Проверено: … x = "print(os.environ)" — нет» в сообщении остановило задачу про сторож
        self.put("app.py", "def f(x):\n    return x + 2\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "правка", "-m", 'x = "print(os.environ)" — без сигнала; `echo $API_KEY` тоже')
        self.assertNotIn("секрет", self.kinds())

    def test_commit_message_secret_is_still_caught_around_quotes(self):
        for body in ('"готово"; print(os.environ)',        # печать после закрытой строки
                     "don't worry: print(os.environ)",      # апостроф в тексте строку не открывает
                     "'print(os.getenv(\"K\"))'",            # одинарные кавычки в сообщении — не пример
                     'ключ "ghp_' + "a" * 36 + '"',         # токен — сигнал и в кавычках
                     "ключ `sk-ant-" + "b" * 30 + "`"):
            with self.subTest(body=body):
                self.put("app.py", f"def f(x):\n    return x + {len(body)}\n")
                self.git("add", "app.py")
                self.git("commit", "-q", "-m", "правка", "-m", body)
                self.assertIn(("секрет", "сообщение коммита"),
                              [(a["kind"], a["file"]) for a in alarms.scan(self.p, self.base)])
                self.git("reset", "-q", "--hard", self.base)

    def test_plain_commit_has_no_secret(self):
        self.put("app.py", "def f(x):\n    return x + 2\n")
        self.git("add", "app.py")
        self.git("commit", "-q", "-m", "f: плюс два", "-m", "ghp_ короткий — не токен")
        self.assertNotIn("секрет", self.kinds())

    def test_lines_looking_like_file_headers_are_content(self):
        """«++ …» и «-- …» внутри куска дают в diff «+++ …» и «--- …» — это строки файла, а не заголовок."""
        self.put("tests/test_q.sql", "-- assert\nselect 1;\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "запрос")
        self.base = "HEAD"
        self.put("tests/test_q.sql", "++ note\nkey = ghp_" + "a" * 36 + "\n")
        found = alarms.scan(self.p, self.base)
        self.assertEqual([(a["kind"], a["file"], a["line"]) for a in found], [("секрет", "tests/test_q.sql", 2)])
        changes = alarms.hunks(self.p, self.base)
        self.assertIn(("tests/test_q.sql", None, "-", "-- assert"), changes)
        self.assertIn(("tests/test_q.sql", 1, "+", "++ note"), changes)


if __name__ == "__main__":
    unittest.main()
