"""tools/measure_mutants.py: неизвестная ревизия — сообщение и код 2, а не Traceback из git archive."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class UnknownRev(unittest.TestCase):
    def setUp(self):
        # инструмент берёт репозиторий по своему пути: копия во временном репозитории не зависит от веток настоящего
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = tmp.name
        os.mkdir(os.path.join(self.repo, "tools"))
        self.tool = shutil.copy(os.path.join(ROOT, "tools", "measure_mutants.py"), os.path.join(self.repo, "tools"))
        subprocess.run(["git", "init", "-q", self.repo], check=True, capture_output=True)

    def check(self, rev):
        done = subprocess.run([sys.executable, "-B", self.tool, "x.py", "test_x.py", "--rev", rev, "--list"],
                              capture_output=True, text=True, encoding="utf-8", timeout=60,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertEqual(done.stderr, f"ревизии {rev} нет\n")
        self.assertNotIn("Traceback", done.stdout)

    def test_unknown_name(self):
        self.check("nope")

    def test_unknown_full_hash(self):
        self.check("0123456789" * 4)


if __name__ == "__main__":
    unittest.main()
