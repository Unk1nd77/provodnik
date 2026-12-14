"""tools/measure_cost_memory.py на золотой записи with_subagent.jsonl."""
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "measure_cost_memory.py")
GOLD = os.path.join(ROOT, "tests", "data", "with_subagent.jsonl")


def run(*args):
    return subprocess.run([sys.executable, TOOL, *args], capture_output=True, text=True, encoding="utf-8")


class MeasureCostMemoryTest(unittest.TestCase):
    def one_line(self, *args):
        res = run(GOLD, *args)
        self.assertEqual(res.returncode, 0, res.stderr)
        lines = res.stdout.splitlines()
        self.assertEqual(len(lines), 1, res.stdout)
        return json.loads(lines[0])

    def test_new_and_old_agree(self):
        new, old = self.one_line(), self.one_line("--old")
        self.assertGreater(new["ответов"], 0)
        self.assertEqual(new["ответов"], old["ответов"])
        self.assertEqual(new["токены"], old["токены"])
        self.assertEqual(new["способ"], "cost.turns_of")
        self.assertIn("пик_RSS_МБ", new)

    def test_no_args_prints_help_and_fails(self):
        res = run()
        self.assertEqual(res.returncode, 1)
        self.assertIn("Запуск:", res.stdout)


if __name__ == "__main__":
    unittest.main()
