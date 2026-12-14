"""Скрипты замеров tools/measure_*.py: цифра из коммита повторяется кодом, а не на слово."""
import ast
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import measure_cost_dedup  # noqa: E402
import measure_mutants  # noqa: E402
from test_cost import TABLE, answer, prompt, write  # noqa: E402

LIB = '''"""Строка документации не мутируется."""


def grade(n, flags):
    """И эта тоже."""
    for f in flags:
        if not f:
            continue
        print(f)
    if n >= 10 and n != 99:
        return True
    return False
'''

GOOD_TEST = '''import unittest
from lib import grade


class T(unittest.TestCase):
    def test_edges(self):
        self.assertTrue(grade(10, []))
        self.assertFalse(grade(9, []))
        self.assertFalse(grade(99, []))
'''


class MutantsTest(unittest.TestCase):
    def test_sites_cover_every_kind_and_skip_docstrings(self):
        kinds = sorted(k for _, k, _ in measure_mutants.sites(ast.parse(LIB)))
        self.assertEqual(kinds, ["andor", "call", "cmp0", "cmp0", "const", "const", "const", "const", "continue",
                                 "not", "return", "return"])

    def test_each_mutant_parses_and_differs(self):
        tree = ast.parse(LIB)
        for site in measure_mutants.sites(tree):
            with self.subTest(site):
                text = measure_mutants.mutant(LIB, site)
                ast.parse(text)
                self.assertNotEqual(ast.dump(ast.parse(text)), ast.dump(tree))

    def test_measure_counts_killed_in_a_copy_of_the_saved_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            os.makedirs(repo)
            for name, text in (("lib.py", LIB), ("test_lib.py", GOOD_TEST)):
                with open(os.path.join(repo, name), "w") as handle:
                    handle.write(text)
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                   "-c", "core.hooksPath=/dev/null", "-C", repo]
            subprocess.run(git + ["init", "-q"], check=True)
            subprocess.run(git + ["add", "."], check=True)
            subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
            with open(os.path.join(repo, "lib.py"), "a") as handle:
                handle.write("raise SystemExit\n")  # несохранённое не должно попасть в замер
            result = measure_mutants.measure("lib.py", ["test_lib.py"], jobs=2, timeout=60, root=repo)
        self.assertEqual(result["мутантов"], 12)
        survived = sorted(kind for _, kind in result["выжили"])
        # цикл по флагам тест не трогает, а «return False → None» assertFalse не отличает
        self.assertEqual(survived, ["call", "continue", "not", "return"])
        self.assertEqual(result["убито"], 8)
        self.assertTrue(result["досчитан"])

    def test_budget_stops_early_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = os.path.join(tmp, "repo")
            os.makedirs(repo)
            for name, text in (("lib.py", LIB), ("test_lib.py", GOOD_TEST)):
                with open(os.path.join(repo, name), "w") as handle:
                    handle.write(text)
            git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                   "-c", "core.hooksPath=/dev/null", "-C", repo]
            subprocess.run(git + ["init", "-q"], check=True)
            subprocess.run(git + ["add", "."], check=True)
            subprocess.run(git + ["commit", "-q", "-m", "x"], check=True)
            result = measure_mutants.measure("lib.py", ["test_lib.py"], jobs=1, timeout=60, root=repo, budget=0)
        self.assertEqual((result["мутантов"], result["проверено"], result["досчитан"]), (12, 0, False))


class StaleBytecodeTest(unittest.TestCase):
    def test_same_size_same_second_mutant_is_not_run_from_old_bytecode(self):
        """Мутант того же размера в ту же секунду: без -B тесты исполнили бы .pyc прежнего текста и прошли."""
        old_env = os.environ.pop("PYTHONDONTWRITEBYTECODE", None)  # в CI переменной нет — проверяем как там
        try:
            with tempfile.TemporaryDirectory() as copy:
                lib, test = os.path.join(copy, "lib.py"), os.path.join(copy, "test_lib.py")
                with open(test, "w") as handle:
                    handle.write("import unittest\nfrom lib import X\n\n\nclass T(unittest.TestCase):\n"
                                 "    def test_x(self):\n        self.assertEqual(X, 1)\n")
                with open(lib, "w") as handle:
                    handle.write("X = 1\n")
                os.utime(lib, (1_700_000_000, 1_700_000_000))
                self.assertTrue(measure_mutants.run_tests(copy, ["test_lib"], 60))
                with open(lib, "w") as handle:
                    handle.write("X = 2\n")
                os.utime(lib, (1_700_000_000, 1_700_000_000))
                self.assertFalse(measure_mutants.run_tests(copy, ["test_lib"], 60))
        finally:
            if old_env is not None:
                os.environ["PYTHONDONTWRITEBYTECODE"] = old_env


class CostDedupTest(unittest.TestCase):
    def test_copies_counted_twice_until_cutoff(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = os.path.realpath(tmp)
            project = os.path.join(base, "proj")
            os.makedirs(project)
            store = os.path.join(base, "store")
            own = os.path.join(store, measure_cost_dedup.cost.folder_name(project))
            first = [prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a1", out=2000)]
            write(os.path.join(own, "s1.jsonl"), first)
            write(os.path.join(own, "s2.jsonl"), first + [prompt("2026-12-02T10:00:00Z"),
                                                          answer("2026-12-02T10:00:01Z", "a2", out=2000)])
            full = measure_cost_dedup.measure(project, None, TABLE, store)
            cut = measure_cost_dedup.measure(project, "2026-12-01T23:59:59Z", TABLE, store)
        self.assertEqual((full["с_копиями"]["ответов"], full["без_копий"]["ответов"]), (3, 2))
        self.assertEqual((cut["с_копиями"]["ответов"], cut["без_копий"]["ответов"]), (2, 1))
        self.assertEqual((full["с_копиями"]["usd"], full["без_копий"]["usd"]), (0.06, 0.04))
        self.assertEqual(measure_cost_dedup.cost.tally_turns.__module__, "cost")  # подмена снята

    def test_help_exit_codes(self):
        for module in (measure_cost_dedup, measure_mutants):
            with self.subTest(module.__name__), redirect_stdout(io.StringIO()):
                self.assertEqual(module.main(["--help"]), 0)
                self.assertEqual(module.main([]), 1)


if __name__ == "__main__":
    unittest.main()
