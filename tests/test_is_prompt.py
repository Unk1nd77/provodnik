"""trace.is_prompt — единственное место, где решается «строка — запрос человека»; cost.py берёт его же."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
if "trace" in sys.modules and not os.path.abspath(getattr(sys.modules["trace"], "__file__", "")).startswith(SCRIPTS):
    del sys.modules["trace"]  # одноимённый модуль стандартной библиотеки
import trace  # noqa: E402


class IsPromptTest(unittest.TestCase):
    def test_human_text(self):
        self.assertTrue(trace.is_prompt({"type": "user"}, "сделай"))
        self.assertTrue(trace.is_prompt({"type": "user"}, [{"type": "text", "text": "сделай"}]))

    def test_not_prompt(self):
        self.assertFalse(trace.is_prompt({"type": "assistant"}, "x"))
        self.assertFalse(trace.is_prompt({"type": "user", "isMeta": True}, "текст скилла"))
        self.assertFalse(trace.is_prompt({"type": "user"}, [{"type": "tool_result", "tool_use_id": "1"}]))
        self.assertFalse(trace.is_prompt({"type": "user"}, None))

    def test_condition_written_once(self):
        found = []
        for folder, _, names in os.walk(SCRIPTS):
            for name in names:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        found += [name for line in handle if "isMeta" in line]
        self.assertEqual(found, ["trace.py"])  # grep isMeta по scripts/ — одна строка

    def test_peer_message_starts_turn_only_for_stop_hook(self):
        peer = {"type": "user", "isMeta": True, "turnOrigin": "peer"}
        self.assertFalse(trace.is_prompt(peer, "от другой сессии"))
        self.assertTrue(trace.is_prompt(peer, "от другой сессии", peer=True))
        self.assertFalse(trace.is_prompt({"type": "user", "isMeta": True}, "скилл", peer=True))

    def test_cost_file_matches_trace_parse(self):
        sys.path.insert(0, SCRIPTS)
        import cost
        path = os.path.join(ROOT, "tests", "data", "with_subagent.jsonl")
        report = cost.collect_file(path, table={})
        self.assertEqual(len(report["sessions"]), 1)
        self.assertEqual(report["sessions"][0]["subagents"], 1)
        self.assertEqual(cost.main(["--file", path, "--json"]), 0)
        self.assertEqual(cost.main(["--file", path + ".нет"]), 1)


if __name__ == "__main__":
    unittest.main()
