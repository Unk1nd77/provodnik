import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "measure_page.py")


class MissingPath(unittest.TestCase):
    def test_missing_path_exits_2_without_traceback(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = os.path.join(tmp, "нет-такого")
            run = subprocess.run([sys.executable, TOOL, missing], capture_output=True, text=True)
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stderr, f"файла нет: {missing}\n")
        self.assertEqual(run.stdout, "")


if __name__ == "__main__":
    unittest.main()
