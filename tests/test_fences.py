"""Журнал решений оград (scripts/hooks/fences.py): отказ, вопрос, подсказка и пропуск ворот и сторожа — строкой;
«какие правила не сработали ни разу»."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, "scripts", "hooks")
sys.path.insert(0, HOOKS)
import fences  # noqa: E402


class HookJournalTest(unittest.TestCase):
    """Настоящие хуки отдельным процессом со своим HOME: ответ хука не меняется, решение записано."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.p = os.path.join(base, "proj")
        os.makedirs(self.home)
        os.makedirs(os.path.join(self.p, "route"))
        with open(os.path.join(self.p, "ROUTE.md"), "w") as handle:
            handle.write("# Маршрут\n")

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, name, tool, data):
        env = {k: v for k, v in os.environ.items() if k != "PROVODNIK_ROLE"}
        env["HOME"] = self.home
        event = {"tool_name": tool, "tool_input": data, "cwd": self.p, "hook_event_name": "PreToolUse"}
        out = subprocess.run([sys.executable, os.path.join(HOOKS, name)], input=json.dumps(event),
                             capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout

    def journal(self):
        with open(os.path.join(self.home, ".claude", "provodnik", "fences.jsonl")) as handle:
            return [json.loads(line) for line in handle]

    def test_deny_and_pass_are_recorded_and_answer_is_unchanged(self):
        out = self.hook("gate.py", "Bash", {"command": "rm route/decisions/001-x.md"})
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.hook("gate.py", "Bash", {"command": "ls"})
        rows = self.journal()
        self.assertEqual([(r["hook"], r["decision"], r["rule"]) for r in rows],
                         [("gate", "deny", "подписанное-не-удалять"), ("gate", "pass", "—")])
        self.assertEqual((rows[0]["tool"], rows[0]["where"], rows[0]["cwd"]), ("Bash", "rm route/decisions/001-x.md", self.p))

    def test_guard_decisions_are_recorded(self):
        self.hook("guard.py", "Bash", {"command": "echo x > route/gates.json"})
        self.assertEqual(self.journal()[-1]["rule"], "gates-только-steps")


class RulesTest(unittest.TestCase):
    def test_reason_maps_to_rule_by_hook(self):
        self.assertEqual(fences.rule_of("gate", "Ворота Проводника: a.py — код до маршрута. …"), "маршрут-до-кода")
        self.assertEqual(fences.rule_of("guard", "Сторож Проводника: приёмщик проект не правит"), "приёмщик-не-правит")
        self.assertEqual(fences.rule_of("guard", "Ворота Проводника: код до маршрута"), "прочее")  # чужой хук

    def test_note_is_a_decision(self):
        out = json.dumps({"hookSpecificOutput": {"additionalContext": "Проводник: a.gleam — … Без строки отступления хук конца хода "
                                                                      "вернёт шаг."}})
        self.assertEqual(fences.decide(out)[0], "note")
        self.assertEqual(fences.decide("")[0], "pass")

    def test_unused_lists_rules_without_deny_ask_or_note(self):
        rows = [{"rule": "docker", "decision": "ask"}, {"rule": "чужой-код", "decision": "pass"}]
        idle = fences.unused(rows)
        self.assertNotIn("docker", idle)
        self.assertIn("чужой-код", idle)
        self.assertEqual(len(idle), len(fences.RULES) - 1)

    def test_every_rule_sign_is_in_its_hook(self):
        """Примета правила — текст из кода своего хука: переписали отказ — правило не теряет счёт молча."""
        for rid, (hook, sign, _) in fences.RULES.items():
            with open(os.path.join(HOOKS, hook + ".py"), encoding="utf-8") as handle:
                code = handle.read().replace('"\n', "").replace('            "', "")
            with self.subTest(rid):
                self.assertTrue(fences.re.search(sign, code), f"{rid}: «{sign}» нет в {hook}.py")


class CommandTest(unittest.TestCase):
    def test_unused_command_reads_journal(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, ".claude", "provodnik"))
            with open(os.path.join(home, ".claude", "provodnik", "fences.jsonl"), "w") as handle:
                handle.write(json.dumps({"t": "2026-12-14T05:00:00", "rule": "docker", "decision": "ask"}) + "\n")
            out = subprocess.run([sys.executable, os.path.join(HOOKS, "fences.py"), "unused"], capture_output=True,
                                 text=True, env=dict(os.environ, HOME=home))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"{len(fences.RULES) - 1} из {len(fences.RULES)}", out.stdout)
        self.assertNotIn("docker ", out.stdout)


if __name__ == "__main__":
    unittest.main()
