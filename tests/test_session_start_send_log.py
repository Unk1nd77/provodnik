"""Хук начала сессии говорит, что трассы не доходят до Langfuse (журнал отправки trace-send.log)."""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = os.path.join(ROOT, "scripts", "hooks", "session_start.py")
LOST = "трассы не доходят до Langfuse"
UNREAD = "журнал отправки не прочитан: "


class SendLogTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home")
        self.project = os.path.join(tmp.name, "proj")
        self.log = os.path.join(self.home, ".claude", "provodnik", "trace-send.log")
        os.makedirs(os.path.dirname(self.log))
        os.makedirs(self.project)

    def write(self, text):
        with open(self.log, "w", encoding="utf-8") as handle:
            handle.write(text)

    def context(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}
        env["HOME"] = self.home
        done = subprocess.run([sys.executable, START], input=json.dumps({"cwd": self.project}), env=env,
                              capture_output=True, text=True, timeout=60, check=True)
        return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]

    def test_lost_records_are_reported_in_one_line(self):
        self.write("proj-aaaa: 3 записей не дошло до Langfuse\n"
                   "proj-aaaa: {} | записей отправлено 0, не дошло 3; оценок принято 0, не принято 0\n"
                   "proj-bbbb: 4 записей не дошло до Langfuse\n")
        sent = datetime.datetime(2026, 12, 29, 23, 5).timestamp()
        os.utime(self.log, (sent, sent))
        found = [line for line in self.context().splitlines() if LOST in line]
        self.assertEqual(found, [LOST + ": 7 записей, последняя отправка 29.12.2026 23:05"])

    def test_delivered_log_is_silent(self):
        self.write("proj-aaaa: {} | записей отправлено 5, не дошло 0; оценок принято 1, не принято 0\n")
        text = self.context()
        self.assertNotIn(LOST, text)
        self.assertNotIn(UNREAD, text)

    def test_no_log_is_silent(self):
        text = self.context()
        self.assertNotIn(LOST, text)
        self.assertNotIn(UNREAD, text)

    def test_unreadable_log_names_the_reason(self):
        os.mkdir(self.log)  # каталог вместо файла не читается и под root, в отличие от chmod 000
        found = [line for line in self.context().splitlines() if line.startswith(UNREAD)]
        self.assertEqual(len(found), 1)
        self.assertIn("Is a directory", found[0])

    def test_broken_bytes_name_the_reason(self):
        with open(self.log, "wb") as handle:
            handle.write(b"\xff\xfe")
        found = [line for line in self.context().splitlines() if line.startswith(UNREAD)]
        self.assertEqual(len(found), 1)
        self.assertIn("'utf-8' codec", found[0])


if __name__ == "__main__":
    unittest.main()
