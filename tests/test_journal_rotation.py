"""Журнал сбоев хуков (scripts/hooks/journal.py): больше 1 МБ переезжает в hook-errors.log.1."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
import journal  # noqa: E402

MB = 1024 * 1024


class JournalRotationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "hook-errors.log")

    def fill(self, size):
        with open(self.log, "wb") as handle:
            handle.write(b"x" * size)

    def test_over_limit_moves_to_dot_one(self):
        self.fill(MB + 1)
        with mock.patch.object(journal, "PATH", self.log):
            journal.write("h", "сбой")
        with open(self.log, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("h: сбой", lines[0])
        self.assertEqual(os.path.getsize(self.log + ".1"), MB + 1)

    def test_exactly_limit_stays(self):
        self.fill(MB)
        with mock.patch.object(journal, "PATH", self.log):
            journal.write("h", "сбой")
        self.assertFalse(os.path.exists(self.log + ".1"))
        self.assertGreater(os.path.getsize(self.log), MB)


if __name__ == "__main__":
    unittest.main()
