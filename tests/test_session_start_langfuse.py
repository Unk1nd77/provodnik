"""Хук начала сессии говорит, что трассы не доходят до Langfuse, если так записано в журнале отправки.

HOME подменён: журнал отправки лежит во временной папке, сеть не трогается.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = os.path.join(ROOT, "scripts", "hooks", "session_start.py")


class LangfuseLossTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = os.path.realpath(self.tmp.name)
        self.state = os.path.join(self.home, ".claude", "provodnik")
        os.makedirs(self.state)

    def start(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}
        env["HOME"] = self.home
        out = subprocess.run([sys.executable, START], input=json.dumps({"cwd": self.home}), env=env,
                             capture_output=True, text=True, timeout=60, check=True).stdout
        return json.loads(out)["hookSpecificOutput"]["additionalContext"]

    def log(self, text):
        with open(os.path.join(self.state, "trace-send.log"), "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_message_when_log_says_traces_were_lost(self):
        self.log("s1: {} | записей отправлено 3, не дошло 4783\ns1: 4783 записей не дошло до Langfuse\n")
        self.assertIn("не доходят до Langfuse: 4783 записей, последняя отправка 20", self.start())

    def test_no_message_when_log_is_clean(self):
        self.log("s1: {} | записей отправлено 3, не дошло 0\n")
        self.assertNotIn("Langfuse", self.start())

    def test_no_message_without_log(self):
        self.assertNotIn("Langfuse", self.start())


if __name__ == "__main__":
    unittest.main()
