"""Журнал решений оград (scripts/hooks/fences.py): отказ, вопрос, подсказка и пропуск ворот и сторожа — строкой;
«какие правила не сработали ни разу»."""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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
        env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}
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

    def test_stop_hook_return_is_recorded(self):
        transcript = os.path.join(self.home, "t.jsonl")
        with open(transcript, "w") as handle:
            handle.write(json.dumps({"type": "user", "message": {"role": "user", "content": "сделай"}}) + "\n")
            handle.write(json.dumps({"type": "assistant", "message": {"id": "m1", "role": "assistant",
                                                                     "content": [{"type": "text", "text": "я" * 300}]}})
                         + "\n")
        env = {k: v for k, v in os.environ.items() if k not in ("PROVODNIK_ROLE", "PROVODNIK_BRIEF")}
        env["HOME"] = self.home
        out = subprocess.run([sys.executable, os.path.join(HOOKS, "stop_check.py")], capture_output=True, text=True,
                             input=json.dumps({"transcript_path": transcript, "cwd": self.home}), env=env, timeout=20)
        self.assertIn("block", out.stdout)
        self.assertEqual([(r["hook"], r["decision"], r["rule"]) for r in self.journal()], [("stop", "block", "краткость")])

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
            code = ""
            for name in fences.SOURCES[hook]:
                with open(os.path.join(HOOKS, name), encoding="utf-8") as handle:
                    code += fences.re.sub(r'"\s*\n\s*f?"', "", handle.read())
            with self.subTest(rid):
                in_code = sign.replace(r"\d+", r"(?:\d+|\{[^}]*\})").replace(r"\S+", r"(?:\S+|\{[^}]*\})")
                self.assertTrue(fences.re.search(in_code, code), f"{rid}: «{sign}» нет в {fences.SOURCES[hook]}")

    def test_stop_block_gives_a_row_per_law(self):
        reason = ("Проверка Проводника нашла нарушения его законов:\n- в ROUTE.md не назван масштаб (закон 1)\n"
                  "- код есть, а .gitignore нет (закон 8)\n- итог хода — 300 знаков при пределе 150. …\n"
                  "Исправь то, что можно")
        self.assertEqual(fences.parts("stop", "block", reason), ["масштаб", "нет-gitignore", "краткость"])
        self.assertEqual(fences.parts("stop", "block", "Краткость: итог хода — 151 знаков при пределе 150"),
                         ["краткость"])
        self.assertEqual(fences.decide(json.dumps({"decision": "block", "reason": "x"}))[0], "block")


class CommandTest(unittest.TestCase):
    def test_unused_command_reads_journal(self):
        with tempfile.TemporaryDirectory() as home:
            os.makedirs(os.path.join(home, ".claude", "provodnik"))
            with open(os.path.join(home, ".claude", "provodnik", "fences.jsonl"), "w") as handle:
                handle.write(json.dumps({"t": "2026-12-14T05:00:00", "rule": "docker", "decision": "ask"}) + "\n")
            out = subprocess.run([sys.executable, os.path.join(HOOKS, "fences.py"), "unused"], capture_output=True,
                                 text=True, env={**{k: v for k, v in os.environ.items()
                                                    if not k.startswith("PROVODNIK_")}, "HOME": home})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"{len(fences.RULES) - 1} из {len(fences.RULES)}", out.stdout)
        self.assertNotIn("docker ", out.stdout)


class JournalUnitTest(unittest.TestCase):
    """Запись, ротация, чтение, счёт и команды журнала (замер мутантами 14.12: эта часть не была покрыта)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.saved = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.addCleanup(self.restore)

    def restore(self):
        if self.saved is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.saved
        self.tmp.cleanup()

    def rows(self, name=None):
        with open(name or fences.path(), encoding="utf-8") as handle:
            return [json.loads(line) for line in handle]

    def test_rules_have_ids_hooks_and_descriptions(self):
        self.assertEqual(len(fences.RULES), 53)
        for rid, (hook, sign, what) in fences.RULES.items():
            with self.subTest(rid):
                self.assertTrue(rid and what and sign)
                self.assertIn(hook, fences.SOURCES)

    def test_decide_forms(self):
        deny = json.dumps({"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "r"}})
        ask = json.dumps({"hookSpecificOutput": {"permissionDecision": "ask"}})
        allow = json.dumps({"hookSpecificOutput": {"permissionDecision": "allow"}})
        note = json.dumps({"hookSpecificOutput": {"additionalContext": "n"}})
        self.assertEqual(fences.decide(deny), ("deny", "r"))
        self.assertEqual(fences.decide(ask), ("ask", ""))
        self.assertEqual(fences.decide(allow), ("pass", ""))
        self.assertEqual(fences.decide("шум\n[1]\n" + note + "\n" + deny), ("deny", "r"))
        self.assertEqual(fences.decide(note + "\n" + allow), ("note", "n"))
        self.assertEqual(fences.decide(json.dumps({"decision": "block"})), ("block", ""))
        self.assertEqual(fences.decide(json.dumps({"decision": "approve"})), ("pass", ""))

    def test_where_picks_the_first_known_field(self):
        self.assertEqual(fences.where({"tool_input": {"file_path": "a", "command": "b"}}), "a")
        self.assertEqual(fences.where({"tool_input": {"notebook_path": "n"}}), "n")
        self.assertEqual(fences.where({"tool_input": {"command": "c" * 200}}), "c" * 160)
        self.assertEqual(fences.where({"tool_input": {"subagent_type": "scout"}}), "scout")
        self.assertEqual(fences.where({"tool_input": {"path": "p", "pattern": "x"}}), "p")
        self.assertEqual(fences.where({"tool_input": {"pattern": "x"}}), "x")
        self.assertEqual(fences.where({"tool_input": "строка"}), "")
        self.assertEqual(fences.where({}), "")

    def test_parts_of_each_decision(self):
        self.assertEqual(fences.parts("gate", "pass", "x"), ["—"])
        self.assertEqual(fences.parts("gate", "deny", "a.py — код до маршрута"), ["маршрут-до-кода"])
        self.assertEqual(fences.parts("stop", "block", "неизвестное"), ["прочее"])
        self.assertEqual(fences.parts("stop", "block", "x\n- не назван масштаб\n- не назван масштаб\n- неведомое"),
                         ["масштаб"])

    def test_record_writes_one_line_per_rule_and_rotates(self):
        event = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "/p", "session_id": "s-1"}
        fences.record("gate", event, "", now="2026-12-14T05:00:00")
        [row] = self.rows()
        self.assertEqual(row, {"t": "2026-12-14T05:00:00", "hook": "gate", "decision": "pass", "rule": "—",
                               "tool": "Bash", "where": "ls", "cwd": "/p", "root": fences.ROOT, "session": "s-1"})
        fences.record("guard", {}, json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                                       "permissionDecisionReason": "сторож упал"}}))
        self.assertEqual([(r["rule"], r["tool"], r["cwd"]) for r in self.rows()][-1], ("сторож-упал", "", ""))
        with open(fences.path(), "a") as handle:
            handle.write("x" * (fences.LIMIT + 1) + "\n")
        fences.record("gate", event, "", now="2026-12-14T06:00:00")
        self.assertEqual([r["t"] for r in self.rows()], ["2026-12-14T06:00:00"])
        self.assertTrue(os.path.exists(fences.path() + ".1"))

    def test_record_never_raises(self):
        os.makedirs(os.path.dirname(fences.path()))
        os.makedirs(fences.path())  # журнал — папка: запись падает, хук — нет
        fences.record("gate", {}, "")

    def test_load_reads_both_files_and_filters_by_days(self):
        os.makedirs(os.path.dirname(fences.path()))
        with open(fences.path() + ".1", "w") as handle:
            handle.write(json.dumps({"t": "2026-12-01T00:00:00", "rule": "старое"}) + "\n\n")
        with open(fences.path(), "w") as handle:
            handle.write(json.dumps({"t": "2026-12-14T00:00:00", "rule": "новое"}) + "\n")
        self.assertEqual([r["rule"] for r in fences.load()], ["старое", "новое"])
        now = datetime.datetime(2026, 12, 14, 12, 0, 0)
        self.assertEqual([r["rule"] for r in fences.load(days=3, now=now)], ["новое"])
        self.assertEqual([r["rule"] for r in fences.load(days=13, now=now)], ["новое"])
        self.assertEqual([r["rule"] for r in fences.load(days=14, now=now)], ["старое", "новое"])
        with open(fences.path(), "a") as handle:
            handle.write("не json\n")
        self.assertEqual([r["rule"] for r in fences.load()], ["старое", "новое"])

    def test_broken_line_is_skipped_and_counted(self):
        good = json.dumps({"t": "2026-12-18T09:00:00", "rule": "docker", "decision": "ask"}).encode() + b"\n"
        cases = {"обрыв записи": b'{"t":"2026-12-18T10:0', "не объект": b"[1]",
                 "обрыв посреди буквы": '{"rule":"м'.encode()[:-1], "время не строка": b'{"t":5,"rule":"docker"}',
                 "правило списком": b'{"t":"2026-12-18T10:00:00","rule":[1],"decision":"ask"}',
                 "решение не строка": b'{"t":"2026-12-18T10:00:00","rule":"docker","decision":null}'}
        os.makedirs(os.path.dirname(fences.path()))
        for case, broken in cases.items():
            with self.subTest(case):
                with open(fences.path(), "wb") as handle:
                    handle.write(good + broken + b"\n")
                code, out = self.run_main("stats")
                self.assertEqual(code, 0)
                self.assertIn("Решений за всё время журнала: 1.", out)
                self.assertEqual(out.splitlines()[-1], "пропущено битых строк: 1")
                self.assertNotIn("Traceback", out)
                code, out = self.run_main("unused")
                self.assertEqual(code, 0)
                self.assertIn("(решений в журнале: 1)", out)
                self.assertEqual(out.splitlines()[-1], "пропущено битых строк: 1")
                self.assertEqual(len(fences.load(days=10 ** 4)), 1)
        with open(fences.path() + ".1", "wb") as handle:  # битая строка не обрывает чтение: целые после неё в счёте
            handle.write(b"[1]\n" + good)
        with open(fences.path(), "wb") as handle:
            handle.write(b'{"t":"2026-12-18T10:0\n' + good + b"[" * 200000 + b"\n" + good)
        with mock.patch("json.loads", side_effect=lambda text: (_ for _ in ()).throw(RecursionError())
                        if text.startswith("[[") else json.JSONDecoder().decode(text)):
            code, out = self.run_main("stats")
        self.assertEqual((code, out.splitlines()[-1]), (0, "пропущено битых строк: 3"))
        self.assertIn("Решений за всё время журнала: 3.", out)
        os.remove(fences.path() + ".1")
        with open(fences.path(), "wb") as handle:
            handle.write(good)
        for command in ("stats", "unused"):
            self.assertNotIn("пропущено", self.run_main(command)[1])

    def test_stats_escapes_control_characters_and_surrogates_from_the_journal(self):
        os.makedirs(os.path.dirname(fences.path()))
        rows = [{"t": "2026-12-18T09:00:00", "rule": "\x1b[2Jx\n   999  deny  docker", "decision": "ask"},
                {"t": "2026-12-18T09:00:01", "rule": "\ud800", "decision": "a\x07"},
                {"t": "2026-12-18T09:00:02", "rule": "докер", "decision": "ask"}]
        with open(fences.path(), "w", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(row) + "\n" for row in rows))
        code, out = self.run_main("stats")
        self.assertEqual(code, 0)
        out.encode("utf-8")  # суррогат в выводе уронил бы настоящую печать
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)
        self.assertNotIn("\n   999  deny  docker", out)
        self.assertIn("\\x1b[2Jx\\n   999  deny  docker", out)
        self.assertIn("\\ud800", out)
        self.assertIn("     1  ask   докер", out)
        self.assertIn("Решений за всё время журнала: 3.", out)

    def test_counts_and_unused(self):
        rows = [{"rule": "docker", "decision": "ask"}, {"rule": "docker", "decision": "ask"}, {"decision": "pass"},
                {"rule": "масштаб", "decision": "block"}, {"rule": "чужой-код"}]
        self.assertEqual(fences.counts(rows), {("docker", "ask"): 2, ("—", "pass"): 1, ("масштаб", "block"): 1,
                                               ("чужой-код", "?"): 1})
        idle = fences.unused(rows)
        self.assertNotIn("масштаб", idle)
        self.assertIn("чужой-код", idle)
        self.assertEqual(idle, [r for r in fences.RULES if r not in ("docker", "масштаб")])

    def run_main(self, *argv):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = fences.main(list(argv))
        return code, out.getvalue()

    def test_main_stats_unused_and_options(self):
        fences.record("guard", {}, json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                                       "permissionDecisionReason": "Docker-контейнеры"}}))
        fences.record("gate", {}, "")
        fences.record("gate", {}, "")
        code, out = self.run_main("stats")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[:2], ["     2  pass  —", "     1  ask   docker"])
        self.assertEqual(out.splitlines()[-1], f"Решений за всё время журнала: 3. Журнал: {fences.path()}")
        code, out = self.run_main("unused", "--days", "2")
        lines = out.splitlines()
        self.assertEqual(lines[0], f"{'чужой-код':24} gate   правка зависимости или кода вне проекта без строки в patches.md")
        self.assertTrue(lines[-1].startswith(f"Ни разу не сработали за 2 дн.: {len(fences.RULES) - 1} из "
                                             f"{len(fences.RULES)} правил (решений в журнале: 3). Это кандидаты"), lines[-1])
        self.assertEqual(lines[-2], "")
        for argv in (("unused", "--days"), ("unused", "--days", "0"), ("stats", "--days", "x")):
            self.assertEqual(self.run_main(*argv), (2, "--days ждёт число дней больше нуля\n"), argv)
        for argv, code in ((("--help",), 0), (("-h",), 0), ((), 2), (("other",), 2)):
            got, out = self.run_main(*argv)
            self.assertEqual(got, code, argv)
            self.assertIn("fences.py unused", out)

    def test_run_passes_answer_through_and_records(self):
        import contextlib
        import io
        event = {"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "/p"}
        saved = sys.stdin
        self.addCleanup(setattr, sys, "stdin", saved)

        def answer():
            self.assertEqual(json.loads(sys.stdin.read())["tool_name"], "Bash")  # тело читает то же событие
            print(json.dumps({"hookSpecificOutput": {"permissionDecision": "deny",
                                                     "permissionDecisionReason": "Docker-контейнеры"}}))
            sys.exit(0)

        for body, raises in ((answer, SystemExit), (lambda: print("тихо"), None), (lambda: 1 / 0, ZeroDivisionError)):
            sys.stdin = io.StringIO(json.dumps(event))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                if raises:
                    with self.assertRaises(raises):
                        fences.run("guard", body)
                else:
                    fences.run("guard", body)
            self.assertEqual(bool(out.getvalue()), raises is not ZeroDivisionError)
        self.assertEqual([(r["decision"], r["rule"]) for r in self.rows()], [("deny", "docker"), ("pass", "—")])
        def half():
            print("начал")
            raise RuntimeError("упал")
        sys.stdin = io.StringIO(json.dumps(event))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(RuntimeError):
            fences.run("guard", half)
        self.assertEqual(out.getvalue(), "начал\n")  # сказанное до сбоя не теряется
        sys.stdin = io.StringIO("не json")
        with contextlib.redirect_stdout(io.StringIO()):
            fences.run("gate", lambda: None)
        self.assertEqual(self.rows()[-1]["tool"], "")


if __name__ == "__main__":
    unittest.main()
