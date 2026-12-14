"""alarms.py: --limit не числом и --base без значения — справка и код 2, без Traceback."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "alarms.py")


class AlarmsArgsTest(unittest.TestCase):
    def check(self, *args):
        with tempfile.TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, SCRIPT, tmp, *args], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        self.assertIn("alarms.py", result.stdout)

    def test_limit_not_a_number(self):
        self.check("--base", "HEAD", "--limit", "abc")

    def test_limit_without_value(self):
        self.check("--base", "HEAD", "--limit")

    def test_base_without_value(self):
        self.check("--base")


if __name__ == "__main__":
    unittest.main()
