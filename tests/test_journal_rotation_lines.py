"""Журнал сбоев хуков: переезд в hook-errors.log.1 проверяется на журнале из целых строк,
и хук начала сессии (journal.recent) после переезда видит сбои из .1."""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
import journal  # noqa: E402

MB = 1024 * 1024


class JournalRotationLinesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "hook-errors.log")

    def fill(self, size, mode="wb"):
        """Дописать в журнал ровно size байт из целых строк (по 100 байт, последняя короче)."""
        rest = size % 100
        data = (b"x" * 99 + b"\n") * (size // 100) + (b"x" * (rest - 1) + b"\n" if rest else b"")
        with open(self.log, mode) as handle:
            handle.write(data)

    def test_new_file_has_one_line_and_old_moved(self):
        self.fill(MB + 1)
        with mock.patch.object(journal, "PATH", self.log):
            journal.write("h", "сбой")
        with open(self.log, encoding="utf-8") as handle:
            lines = handle.read().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertIn("h: сбой", lines[0])
        self.assertEqual(os.path.getsize(self.log + ".1"), MB + 1)

    def test_exactly_limit_gets_appended(self):
        self.fill(MB)
        with mock.patch.object(journal, "PATH", self.log):
            journal.write("h", "сбой")
        self.assertFalse(os.path.exists(self.log + ".1"))
        with open(self.log, encoding="utf-8") as handle:
            self.assertEqual(len(handle.read().splitlines()), MB // 100 + 2)   # целые строки + короткая последняя + новая

    def test_recent_sees_failures_after_rotation(self):
        with mock.patch.object(journal, "PATH", self.log):
            for i in range(20):
                journal.write("h", f"до переезда {i}")
            self.fill(MB, "ab")                  # журнал перевалил за 1 МБ
            journal.write("h", "после")          # переезд: прежние строки ушли в .1
            self.assertTrue(os.path.exists(self.log + ".1"))
            count, last = journal.recent()
        self.assertEqual(count, 21)
        self.assertIn("h: после", last)


if __name__ == "__main__":
    unittest.main()
