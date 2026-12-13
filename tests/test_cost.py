"""Счётчик расхода cost.py: свои разговоры целиком, чужие — по ходам с путём проекта, без двойного счёта."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import cost  # noqa: E402

TABLE = {"m": {"input": 1e-6, "output": 1e-5, "input_cache_read": 1e-7, "input_cache_creation": 1e-6}}


def prompt(ts, text="сделай"):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": text}}


def answer(ts, ident, tool_input=None, out=100, model="m"):
    content = [{"type": "text", "text": "ок"}]
    if tool_input is not None:
        content.append({"type": "tool_use", "id": "t" + ident, "name": "Edit", "input": tool_input})
    return {"type": "assistant", "timestamp": ts, "message": {
        "id": ident, "model": model, "content": content,
        "usage": {"input_tokens": 10, "output_tokens": out,
                  "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}}}


def write(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


class CostTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.project = os.path.join(base, "proj")
        os.makedirs(self.project)
        self.store = os.path.join(base, "store")
        self.own = os.path.join(self.store, cost.folder_name(self.project))
        self.other = os.path.join(self.store, cost.folder_name(os.path.join(base, "elsewhere")))

    def tearDown(self):
        self.tmp.cleanup()

    def report(self, since=None, table=TABLE):
        return cost.collect(self.project, since, table, projects=self.store)

    def test_own_folder_counts_everything_with_subagents(self):
        write(os.path.join(self.own, "s1.jsonl"), [prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a1")])
        write(os.path.join(self.own, "s1", "subagents", "x.jsonl"),
              [prompt("2026-12-01T10:00:02Z"), answer("2026-12-01T10:00:03Z", "sub1")])
        own, other, both = cost.totals(self.report())
        self.assertEqual(both["answers"], 2)
        self.assertEqual(other["answers"], 0)
        self.assertEqual(both["tokens"]["output"], 200)

    def test_other_folder_counts_only_turns_touching_project(self):
        write(os.path.join(self.other, "s2.jsonl"), [
            prompt("2026-12-01T11:00:00Z"),
            answer("2026-12-01T11:00:01Z", "b1", {"file_path": self.project + "/a.py"}),
            answer("2026-12-01T11:00:02Z", "b2"),  # тот же ход — считается
            prompt("2026-12-01T11:05:00Z", "другое"),
            answer("2026-12-01T11:05:01Z", "b3", {"file_path": "/somewhere/else.py"}),
        ])
        own, other, both = cost.totals(self.report())
        self.assertEqual(other["answers"], 2)
        self.assertEqual(own["answers"], 0)

    def test_similar_name_is_not_the_project(self):
        write(os.path.join(self.other, "s3.jsonl"), [
            prompt("2026-12-01T12:00:00Z"),
            answer("2026-12-01T12:00:01Z", "c1", {"file_path": self.project + "-tests/a.py"}),
        ])
        self.assertEqual(self.report()["sessions"], [])

    def test_copied_messages_are_counted_once(self):
        rows = [prompt("2026-12-01T13:00:00Z"), answer("2026-12-01T13:00:01Z", "d1")]
        write(os.path.join(self.own, "s4.jsonl"), rows)
        write(os.path.join(self.own, "s5.jsonl"), rows + [answer("2026-12-01T13:00:02Z", "d2")])
        self.assertEqual(cost.totals(self.report())[2]["answers"], 2)

    def test_since_and_dollars(self):
        write(os.path.join(self.own, "s6.jsonl"), [
            prompt("2026-12-01T09:00:00Z"), answer("2026-12-01T09:00:01Z", "e1"),
            prompt("2026-12-02T09:00:00Z"), answer("2026-12-02T09:00:01Z", "e2", out=1000),
        ])
        both = cost.totals(self.report(since="2026-12-02T00:00:00Z"))[2]
        self.assertEqual(both["answers"], 1)
        self.assertAlmostEqual(both["usd"], 10 * 1e-6 + 1000 * 1e-5)

    def test_hour_cache_write_costs_double_input(self):
        row = answer("2026-12-01T07:00:01Z", "g1", out=0)
        row["message"]["usage"].update({"input_tokens": 0, "cache_creation_input_tokens": 1000,
                                        "cache_creation": {"ephemeral_1h_input_tokens": 600,
                                                           "ephemeral_5m_input_tokens": 400}})
        write(os.path.join(self.own, "s8.jsonl"), [prompt("2026-12-01T07:00:00Z"), row])
        both = cost.totals(self.report())[2]
        self.assertAlmostEqual(both["usd"], 400 * 1e-6 + 600 * 2 * 1e-6)

    def test_unknown_model_is_reported_not_priced(self):
        write(os.path.join(self.own, "s7.jsonl"), [prompt("2026-12-01T08:00:00Z"),
                                                   answer("2026-12-01T08:00:01Z", "f1", model="new-model")])
        report = self.report()
        self.assertEqual(report["unpriced"], ["new-model"])
        self.assertEqual(cost.totals(report)[2]["usd"], 0)

    def test_other_folder_subagents_count_only_turns_touching_project(self):
        """Регрессия 14faf36: субагент чужого разговора засчитывался целиком при одном упоминании."""
        write(os.path.join(self.other, "s9.jsonl"), [
            prompt("2026-12-01T14:00:00Z"),
            answer("2026-12-01T14:00:01Z", "h1", {"file_path": self.project + "/a.py"})])
        write(os.path.join(self.other, "s9", "subagents", "touching.jsonl"), [
            prompt("2026-12-01T14:00:02Z"),
            answer("2026-12-01T14:00:03Z", "h2", {"file_path": self.project + "/b.py"}),
            prompt("2026-12-01T14:01:00Z", "другое"),
            answer("2026-12-01T14:01:01Z", "h3", {"file_path": "/somewhere/else.py"})])
        write(os.path.join(self.other, "s9", "subagents", "unrelated.jsonl"), [
            prompt("2026-12-01T14:02:00Z"), answer("2026-12-01T14:02:01Z", "h4")])
        item = self.report()["sessions"][0]
        self.assertEqual((item["main"]["answers"], item["subs"]["answers"], item["subagents"]), (1, 1, 1))

    def test_since_cuts_inside_a_turn(self):
        write(os.path.join(self.own, "s10.jsonl"), [
            prompt("2026-12-01T23:59:00Z"),
            answer("2026-12-01T23:59:30Z", "i1"),
            answer("2026-12-02T00:00:30Z", "i2"),  # тот же ход, но уже после границы
        ])
        self.assertEqual(cost.totals(self.report(since="2026-12-02T00:00:00Z"))[2]["answers"], 1)

    def test_since_includes_the_boundary(self):
        write(os.path.join(self.own, "s11.jsonl"), [prompt("2026-12-02T00:00:00Z"), answer("2026-12-02T00:00:00Z", "j1")])
        self.assertEqual(cost.totals(self.report(since="2026-12-02T00:00:00Z"))[2]["answers"], 1)

    def test_foreign_turn_before_ours_does_not_stop_the_count(self):
        write(os.path.join(self.other, "s12.jsonl"), [
            prompt("2026-12-01T15:00:00Z", "другое"),
            answer("2026-12-01T15:00:01Z", "k1", {"file_path": "/somewhere/else.py"}),
            prompt("2026-12-01T15:05:00Z"),
            answer("2026-12-01T15:05:01Z", "k2", {"file_path": self.project + "/a.py"})])
        self.assertEqual(cost.totals(self.report())[1]["answers"], 1)

    def test_cyrillic_project_path_is_found(self):
        self.project = os.path.join(os.path.dirname(self.project), "проект")
        os.makedirs(self.project)
        write(os.path.join(self.other, "s13.jsonl"), [
            prompt("2026-12-01T16:00:00Z"),
            answer("2026-12-01T16:00:01Z", "l1", {"file_path": self.project + "/a.py"})])
        self.assertEqual(cost.totals(self.report())[1]["answers"], 1)

    def big_log(self):
        """Свой разговор с субагентом и чужой, у всех вызовов — выводы инструментов, в т.ч. с путём проекта."""
        def result(ts, ident, text):
            return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t" + ident, "content": text}]}}
        out = "вывод " * 2000 + self.project + "/x.py"
        write(os.path.join(self.own, "s14.jsonl"), [
            prompt("2026-12-01T17:00:00Z"), answer("2026-12-01T17:00:01Z", "m1", {"command": "ls"}),
            result("2026-12-01T17:00:05Z", "m1", out), answer("2026-12-01T17:00:06Z", "m2")])
        write(os.path.join(self.own, "s14", "subagents", "x.jsonl"), [
            prompt("2026-12-01T17:01:00Z"), answer("2026-12-01T17:01:01Z", "m3", {"command": "ls"}),
            result("2026-12-01T17:01:02Z", "m3", out)])
        write(os.path.join(self.other, "s15.jsonl"), [
            prompt("2026-12-01T18:00:00Z"),
            answer("2026-12-01T18:00:01Z", "n1", {"file_path": self.project + "/a.py"}),
            result("2026-12-01T18:00:02Z", "n1", out),
            prompt("2026-12-01T18:05:00Z", "другое"),
            answer("2026-12-01T18:05:01Z", "n2", {"command": "ls"}), result("2026-12-01T18:05:02Z", "n2", out)])

    def test_tool_outputs_are_not_kept(self):
        """Выводы инструментов — почти весь объём записи; для счёта они не нужны и в памяти не держатся."""
        self.big_log()
        turns = cost.turns_of(os.path.join(self.own, "s14.jsonl"))
        tools = [t for turn in turns for t in turn["tools"]]
        self.assertTrue(tools)
        self.assertEqual([t["output"] for t in tools], [None] * len(tools))

    def test_count_without_outputs_equals_full_parse(self):
        self.big_log()
        lean = self.report()
        old = cost.turns_of
        cost.turns_of = cost.tracing.parse  # прежний разбор: с выводами инструментов
        try:
            full = self.report()
        finally:
            cost.turns_of = old
        self.assertEqual(lean, full)
        self.assertEqual(cost.totals(lean)[2]["answers"], 4)

    def test_home_shortcut_matches(self):
        home = os.path.expanduser("~")
        found = cost.pattern_for(os.path.join(home, "Downloads", "proj"))
        self.assertTrue(found.search('{"command": "ls ~/Downloads/proj/src"}'))
        self.assertTrue(found.search('"~/Downloads/proj"'))
        self.assertFalse(found.search("~/Downloads/proj-tests/x"))
        self.assertFalse(found.search("~/Downloads/proj.old"))


if __name__ == "__main__":
    unittest.main()
