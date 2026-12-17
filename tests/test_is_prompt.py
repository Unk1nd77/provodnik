"""trace.is_prompt — единственное место условия «строка — запрос человека»; trace.parse и cost.turns_of берут его оттуда."""
import os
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
        self.assertIs(trace.is_prompt({"type": "user"}, "привет"), True)
        self.assertIs(trace.is_prompt({"type": "user"}, [{"type": "text", "text": "привет"}]), True)

    def test_not_a_prompt(self):
        self.assertIs(trace.is_prompt({"type": "assistant"}, "привет"), False)
        self.assertIs(trace.is_prompt({"type": "user", "isMeta": True}, "текст скилла"), False)
        self.assertIs(trace.is_prompt({"type": "user"}, [{"type": "tool_result", "content": "x"}]), False)
        self.assertIs(trace.is_prompt({"type": "user"}, None), False)

    def test_condition_written_once(self):
        found = []
        for folder, _, names in os.walk(SCRIPTS):
            for name in names:
                if name.endswith(".py"):
                    with open(os.path.join(folder, name), encoding="utf-8") as handle:
                        found += [name for line in handle if 'not row.get("isMeta")' in line]
        self.assertEqual(found, ["trace.py"])


if __name__ == "__main__":
    unittest.main()
