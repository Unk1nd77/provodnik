"""--help и -h у craft.py, decisions.py, defects.py, etalon.py, fresh.py: справка и код 0 (аудит 13.12.2026, находка 5).
До правки все пять выходили с кодом 1; без аргументов по-прежнему код 1."""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
NAMES = ("craft.py", "decisions.py", "defects.py", "etalon.py", "fresh.py")


class HelpRestTest(unittest.TestCase):
    def run_script(self, name, *args):
        with tempfile.TemporaryDirectory() as home:  # справка не должна читать ничего у человека
            env = dict(os.environ, HOME=home)
            return subprocess.run([sys.executable, os.path.join(SCRIPTS, name), *args],
                                  capture_output=True, text=True, env=env, timeout=60)

    def doc_head(self, name):
        with open(os.path.join(SCRIPTS, name)) as handle:
            source = handle.read()
        return source.split('"""', 2)[1].strip().splitlines()[0]

    def test_help_prints_usage_and_exits_zero(self):
        for name in NAMES:
            for flag in ("--help", "-h"):
                with self.subTest(script=name, flag=flag):
                    out = self.run_script(name, flag)
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                    self.assertIn(self.doc_head(name), out.stdout)

    def test_help_after_other_arguments_still_helps(self):
        for name in NAMES:
            with self.subTest(script=name):
                out = self.run_script(name, "list", "/nowhere", "-h")
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertIn(self.doc_head(name), out.stdout)

    def test_no_arguments_is_still_an_error(self):
        for name in NAMES:
            with self.subTest(script=name):
                self.assertEqual(self.run_script(name).returncode, 1)


if __name__ == "__main__":
    unittest.main()
