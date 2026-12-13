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

    def test_logging_environment_is_a_signal_but_plain_logging_is_not(self):
        for line in ('logging.info("ключ %s", os.environ["API_KEY"])',
                     'logger.debug(f"токен {os.getenv(\'TOKEN\')}")',
                     'log.error("env: %s", os.environ)'):
            with self.subTest(line=line):
                self.put("app.py", line + "\n")
                self.assertEqual(self.kinds(), ["печать окружения"])
                self.git("checkout", "--", ".")
                self.git("clean", "-fdq")
        self.put("app.py", 'import logging\nKEY = os.environ.get("API_KEY")\nlogging.info("ключ есть: %s", bool(KEY))\n')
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


if __name__ == "__main__":
    unittest.main()
