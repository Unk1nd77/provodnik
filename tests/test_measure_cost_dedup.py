"""tools/measure_cost_dedup.py: запуск отдельным процессом."""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "measure_cost_dedup.py")


class NoProjectTest(unittest.TestCase):
    def test_flags_without_project_print_help_and_exit_1(self):
        for flag in ("--json", "--old"):
            with self.subTest(flag=flag):
                run = subprocess.run([sys.executable, TOOL, flag], capture_output=True, text=True,
                                     encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                                     timeout=60)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertNotIn("Traceback", run.stdout + run.stderr)
                self.assertIn("measure_cost_dedup.py <папка проекта>", run.stdout)


if __name__ == "__main__":
    unittest.main()
