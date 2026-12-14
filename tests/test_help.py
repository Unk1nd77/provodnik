"""--help и -h у скриптов с разбором аргументов вручную: справка и код 0 (аудит 13.12.2026, находка 2).
До правки steps.py отвечал «у опции --help нет значения», check.py и cost.py печатали справку с кодом 1,
а `-h` принимали за папку проекта."""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")


class HelpTest(unittest.TestCase):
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
        for name in ("steps.py", "check.py", "cost.py"):
            for flag in ("--help", "-h"):
                with self.subTest(script=name, flag=flag):
                    out = self.run_script(name, flag)
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                    self.assertIn(self.doc_head(name), out.stdout)
                    self.assertNotIn("Не сделано", out.stdout)

    def test_help_after_other_arguments_still_helps(self):
        for name, args in (("steps.py", ("pass", "--help")), ("check.py", ("/nowhere", "-h")),
                           ("cost.py", ("/nowhere", "--help"))):
            with self.subTest(script=name):
                out = self.run_script(name, *args)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertIn(self.doc_head(name), out.stdout)

    def test_no_arguments_is_still_an_error(self):
        for name in ("steps.py", "check.py", "cost.py"):
            with self.subTest(script=name):
                self.assertEqual(self.run_script(name).returncode, 1)


class HelpManualParsingTest(unittest.TestCase):
    """Те же правила для holdout, radar, registry, sign, trace; alarms раньше отвечал на справку кодом 2."""
    run_script = HelpTest.run_script
    doc_head = HelpTest.doc_head
    NAMES = ("holdout.py", "radar.py", "registry.py", "sign.py", "trace.py", "alarms.py")

    def test_help_exits_zero(self):
        for name in self.NAMES:
            for flag in ("--help", "-h"):
                with self.subTest(script=name, flag=flag):
                    out = self.run_script(name, flag)
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                    self.assertIn(self.doc_head(name), out.stdout)
                    self.assertNotIn("Не сделано", out.stdout)

    def test_help_after_other_arguments(self):
        for name in self.NAMES:
            with self.subTest(script=name):
                out = self.run_script(name, "/nowhere", "-h")
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertIn(self.doc_head(name), out.stdout)

    def test_no_arguments_keeps_old_code(self):
        expected = {"holdout.py": 1, "radar.py": 1, "registry.py": 1, "sign.py": 1, "trace.py": 1, "alarms.py": 2}
        for name, code in expected.items():
            with self.subTest(script=name):
                out = self.run_script(name)
                self.assertEqual(out.returncode, code, out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
