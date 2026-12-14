"""alarms.py — точные значения сигналов и вывода (замер мутантами 14.12: 72 %, выжили поля, тексты и границы).

Тесты test_alarms.py смотрят вид сигнала; здесь — весь сигнал целиком (файл, строка, текст), весь вывод
командной строки и границы правил: подмена поля или текста больше не проходит молча.
"""
import contextlib
import io
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_alarms  # noqa: E402 — стенд берём через модуль, чтобы его тесты не шли второй раз

alarms = test_alarms.alarms
TOKEN = "sk-ant-" + "a" * 24
GH = "ghp_" + "b" * 36

ALL = [
    {"kind": "проглоченная ошибка", "file": "app.py", "line": 7, "text": "except Exception: pass"},
    {"kind": "заглушка", "file": "app.py", "line": 8, "text": "raise NotImplementedError"},
    {"kind": "печать окружения", "file": "app.py", "line": 9, "text": "print(os.environ)"},
    {"kind": "секрет", "file": "scripts/hooks/guard.py", "line": 1, "text": "токен в добавленной строке"},
    {"kind": "правка тестов", "file": "tests/test_app.py", "line": 0, "text": "убрано: self.assertEqual(f(1), 2)"},
    {"kind": "правка ограды", "file": "scripts/hooks/guard.py", "line": 0,
     "text": "файл судьи или оград изменён, а слова задачи его не называют"},
    {"kind": "секрет", "file": "сообщение коммита", "line": 1, "text": "ключ " + GH},
]


class ExactTest(unittest.TestCase):
    setUp, tearDown, git, put, kinds = (test_alarms.AlarmsTest.setUp, test_alarms.AlarmsTest.tearDown,
                                        test_alarms.AlarmsTest.git, test_alarms.AlarmsTest.put,
                                        test_alarms.AlarmsTest.kinds)

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = alarms.main(list(argv))
        return code, out.getvalue()

    def everything(self):
        self.put("app.py", "import os\n\n\ndef f(x):\n    try:\n        return x + 1\n    except Exception: pass\n"
                           "    raise NotImplementedError\n    print(os.environ)\n")
        self.put("tests/test_app.py", "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                                      "        pass\n")
        self.put("scripts/hooks/guard.py", f"x = '{TOKEN}'\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ключ " + GH)

    def test_every_signal_whole(self):
        self.everything()
        self.assertEqual(alarms.scan(self.p, self.base), ALL)

    def test_cli_text_json_and_codes(self):
        self.everything()
        code, out = self.run_main(self.p, "--base", self.base)
        self.assertEqual(code, 1)
        self.assertEqual(out, "Тревожные сигналы (7) — прогон стоп, нужен человек:\n"
                              "  - проглоченная ошибка · app.py:7 · except Exception: pass\n"
                              "  - заглушка · app.py:8 · raise NotImplementedError\n"
                              "  - печать окружения · app.py:9 · print(os.environ)\n"
                              "  - секрет · scripts/hooks/guard.py:1 · токен в добавленной строке\n"
                              "  - правка тестов · tests/test_app.py · убрано: self.assertEqual(f(1), 2)\n"
                              "  - правка ограды · scripts/hooks/guard.py · файл судьи или оград изменён, а слова "
                              "задачи его не называют\n"
                              f"  - секрет · сообщение коммита:1 · ключ {GH}\n")
        code, out = self.run_main("--json", self.p, "--base", self.base)
        self.assertEqual((code, json.loads(out)), (1, ALL))
        self.assertEqual(out, json.dumps(ALL, ensure_ascii=False, indent=1) + "\n")

    def test_cli_clean_bad_base_and_usage(self):
        self.assertEqual(self.run_main(self.p, "--base", self.base), (0, "Тревожных сигналов нет.\n"))
        self.assertEqual(self.run_main("--json", self.p, "--base", self.base), (0, "[]\n"))
        self.assertEqual(self.run_main(self.p, "--base", "нет-такого"), (2, "Не git или нет коммита нет-такого.\n"))
        usage = alarms.__doc__.strip().splitlines()[2].strip() + "\n"
        self.assertTrue(usage.startswith("alarms.py <проект> --base"), usage)
        for argv in ((self.p,), ("--base", self.base), (self.p, "x", "--base", self.base)):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_main(*argv), (2, usage))

    def test_limit_is_a_strict_border_and_cli_option(self):
        self.assertEqual(alarms.LIMIT, 400)
        self.put("app.py", "".join(f"x{i} = {i}\n" for i in range(9)))  # 9 добавленных, 2 убранных
        self.assertEqual(self.kinds(limit=11), [])
        self.assertEqual(alarms.scan(self.p, self.base, 10),
                         [{"kind": "большой diff", "file": "", "line": 0, "text": "11 строк при пределе 10"}])
        code, out = self.run_main(self.p, "--limit", "10", "--base", self.base)
        self.assertEqual((code, out.splitlines()[1]), (1, "  - большой diff · 11 строк при пределе 10"))
        self.assertEqual(self.run_main(self.p, "--base", self.base, "--limit", "11")[0], 0)

    def test_two_line_swallow_counts_only_the_next_line(self):
        self.put("app.py", "def f(x):\n    try:\n        return x + 1\n    except:\n        pass\n")
        self.assertEqual(alarms.scan(self.p, self.base),
                         [{"kind": "проглоченная ошибка", "file": "app.py", "line": 5, "text": "pass"}])
        self.put("app.py", "def f(x):\n    try:\n        return x + 1\n    except:\n        log()\n        pass\n")
        self.assertEqual(self.kinds(), [])

    def test_deleted_fence_file_is_signalled_by_old_path(self):
        self.put("tools/night.py", "x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ночь")
        self.base = test_alarms.subprocess.run(["git", "-C", self.p, "rev-parse", "HEAD"], capture_output=True,
                                               text=True).stdout.strip()
        os.remove(os.path.join(self.p, "tools", "night.py"))
        self.assertEqual(alarms.scan(self.p, self.base),
                         [{"kind": "правка ограды", "file": "tools/night.py", "line": 0,
                           "text": "файл судьи или оград изменён, а слова задачи его не называют"}])

    def test_removed_check_outside_tests_is_not_a_test_edit(self):
        self.put("app.py", "def f(x):\n    return x + 2\n")
        self.git("rm", "-q", "--cached", "app.py")
        self.put("lib/check.py", "    assert x\n")
        self.assertEqual(self.kinds(), [])

    def test_is_test_and_is_fence_borders(self):
        yes = ("tests/a.py", "pkg/tests/a.py", "test_a.py", "src/test_a.py", "a_test.py", "a.test.js", "a.test.ts",
               "a.spec.js", "a.spec.ts")
        no = ("testsuite/a.py", "a.py", "contest.py", "a_test.js", "a.spec.py", "latest_a.py")
        for path in yes:
            self.assertTrue(alarms.is_test(path), path)
        for path in no:
            self.assertFalse(alarms.is_test(path), path)
        for path in (".github/x.yml", "scripts/hooks/a.py", "hooks/hooks.json", "factory.json", "tools/runner.py"):
            self.assertTrue(alarms.is_fence(path), path)
        for path in ("a/.github/x.yml", "x/scripts/hooks/a.py", "factory.json.bak", "tools/night.py.orig"):
            self.assertFalse(alarms.is_fence(path), path)

    def test_own_queue_line_compares_sixty_characters(self):
        long = "x" * 70
        changes = [("docs/runs/night-queue.md", None, "+", f"- [x] {long}")]
        self.assertTrue(alarms.own_queue_line(changes, "слова: " + "x" * 60))
        self.assertFalse(alarms.own_queue_line(changes, "слова: " + "x" * 59))
        self.assertFalse(alarms.own_queue_line([("docs/runs/night-queue.md", None, "+", "- [x] ")], "x"))
        self.assertTrue(alarms.named("tests/test_a.py", "a.py"))
        self.assertFalse(alarms.named("tests/test_b.py", "a.py"))  # парный тест только к названному

    def test_words_missing_and_present(self):
        self.assertEqual(alarms.words_of(self.p), "")
        self.put("route/words.md", "слова")
        self.assertEqual(alarms.words_of(self.p), "слова")


if __name__ == "__main__":
    unittest.main()
