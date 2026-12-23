import os
import subprocess
import sys
import tempfile
import unittest

HOOKS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "hooks")
sys.path.insert(0, HOOKS)
import fences  # noqa: E402


class HookFilterTest(unittest.TestCase):
    def run_cli(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}
            return subprocess.run([sys.executable, os.path.join(HOOKS, "fences.py"), *args],
                                  capture_output=True, text=True, env={**env, "HOME": home})

    def test_stop_lists_only_stop_rules(self):
        out = self.run_cli("unused", "--hook", "stop")
        stop = [r for r, v in fences.RULES.items() if v[0] == "stop"]
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"{len(stop)} из {len(stop)} правил", out.stdout)
        self.assertIn("краткость", out.stdout)
        for rid, v in fences.RULES.items():
            if v[0] != "stop":
                self.assertNotIn(rid + " ", out.stdout)

    def test_each_hook_counts_its_own_rules(self):
        for hook in ("gate", "guard"):
            n = len([1 for v in fences.RULES.values() if v[0] == hook])
            self.assertIn(f"{n} из {n} правил", self.run_cli("unused", "--hook", hook).stdout)

    def test_unknown_hook_is_code_2(self):
        self.assertEqual(self.run_cli("unused", "--hook", "nope").returncode, 2)
        self.assertEqual(self.run_cli("unused", "--hook").returncode, 2)


if __name__ == "__main__":
    unittest.main()
