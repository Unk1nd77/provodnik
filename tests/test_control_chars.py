"""Вход хука с сырыми управляющими символами внутри строк (перевод строки, табуляция).

Строгий разбор JSON отвергает такой вход («Invalid control character»), и хук не принимает
настоящее решение. Хуки обязаны читать его так же, как обычный.
"""
import json
import os
import unittest

from test_hooks import GATE, GUARD, Hooks
from test_turn_hooks import START, STOP, TRACE, Stand


def with_raw_controls(event):
    """JSON, где экранированные \\n и \\t в строках заменены настоящими символами."""
    return json.dumps(event).replace("\\n", "\n").replace("\\t", "\t")


class ControlCharsHooks(Hooks):
    def test_guard_still_denies_test_edit_with_raw_newline(self):
        path = os.path.join(self.p, "tests", "test_a.py")
        raw = with_raw_controls({"tool_name": "Edit", "cwd": self.p, "tool_input": {
            "file_path": path, "old_string": "        self.assertEqual(1 + 1, 2)\n", "new_string": "        pass\n"}})
        self.assertNotIn("\\n", raw)
        decision, reason = self.run_hook(GUARD, None, None, raw=raw)
        self.assertEqual(decision, "deny")
        self.assertNotIn("Invalid control", reason)

    def test_guard_allows_harmless_command_with_raw_tab(self):
        raw = with_raw_controls({"tool_name": "Bash", "cwd": self.p, "tool_input": {"command": "echo\ta"}})
        self.assertNotIn("\\t", raw)
        self.assertEqual(self.run_hook(GUARD, None, None, raw=raw)[0], "allow")

    def test_gate_still_denies_new_package_with_raw_tab(self):
        raw = with_raw_controls({"tool_name": "Bash", "cwd": self.p, "tool_input": {
            "command": "pip\tinstall\trequests"}})
        self.assertNotIn("\\t", raw)
        decision, reason = self.run_hook(GATE, None, None, raw=raw)
        self.assertEqual(decision, "deny")
        self.assertNotIn("Invalid control", reason)


class ControlCharsTurnHooks(Stand):
    def test_turn_hooks_do_not_fail_on_raw_control_chars(self):
        raw = with_raw_controls({"cwd": self.p, "hook_event_name": "SessionStart", "note": "a\tb\nc"})
        self.assertNotIn("\\n", raw)
        for hook in (START, STOP, TRACE):
            with self.subTest(hook=os.path.basename(hook)):
                self.run_hook(hook, raw=raw)  # код возврата 0 проверяет run_hook

    def test_session_start_reads_cwd_from_such_input(self):
        with open(os.path.join(self.p, "ROUTE.md"), "w") as handle:
            handle.write("# Маршрут\n")
        good = self.run_hook(START, {"cwd": self.p, "hook_event_name": "SessionStart"})
        raw = with_raw_controls({"cwd": self.p, "hook_event_name": "SessionStart", "note": "a\nb"})
        self.assertEqual(self.run_hook(START, raw=raw), good)
        self.assertTrue(good.strip(), "без контекста сравнение ничего не доказывает")


if __name__ == "__main__":
    unittest.main()
