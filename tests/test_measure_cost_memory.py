"""tools/measure_cost_memory.py на золотой записи: числа эталона, а не «больше нуля»."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "measure_cost_memory.py")
GOLD = os.path.join(ROOT, "tests", "data", "with_subagent.jsonl")
EXPECTED = {"ответов": 5, "токены": {"input": 12, "output": 8682, "input_cache_creation": 25098,
                                     "input_cache_read": 315214}, "usd": 0.246581}


def run(*args):
    # пустой HOME: ни настроек Langfuse, ни кэша цен, ни сети — цены берутся из снимка etalon/prices.json
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home)
        return subprocess.run([sys.executable, "-W", "error::ResourceWarning", TOOL, *args],
                              capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)


class MeasureCostMemory(unittest.TestCase):
    def test_both_ways_give_the_gold_numbers(self):
        for args, way in (((GOLD,), "cost.turns_of"), ((GOLD, "--old"), "trace.parse (до 215d8ab)")):
            res = run(*args)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stderr, "")
            lines = res.stdout.strip().splitlines()
            self.assertEqual(len(lines), 1)
            out = json.loads(lines[0])
            self.assertEqual(out["способ"], way)
            self.assertEqual({k: out[k] for k in EXPECTED}, EXPECTED)

    def test_old_without_path_prints_help_and_exits_1(self):
        res = run("--old")
        self.assertEqual(res.returncode, 1)
        self.assertIn("Запуск:", res.stdout)
        self.assertEqual(res.stderr, "")

    def test_missing_file_says_so_and_exits_2(self):
        for args in (("/нет/такой.jsonl",), ("--old", "/нет/такой.jsonl")):
            res = run(*args)
            self.assertEqual(res.returncode, 2)
            self.assertIn("/нет/такой.jsonl", res.stderr)
            self.assertNotIn("Traceback", res.stderr)

    def test_directory_is_refused_without_traceback(self):
        res = run(ROOT)
        self.assertEqual(res.returncode, 2)
        self.assertIn(ROOT, res.stderr)
        self.assertNotIn("Traceback", res.stderr)


if __name__ == "__main__":
    unittest.main()
