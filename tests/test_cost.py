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

    def test_home_shortcut_matches(self):
        home = os.path.expanduser("~")
        found = cost.pattern_for(os.path.join(home, "Downloads", "proj"))
        self.assertTrue(found.search('{"command": "ls ~/Downloads/proj/src"}'))
        self.assertTrue(found.search('"~/Downloads/proj"'))
        self.assertFalse(found.search("~/Downloads/proj-tests/x"))
        self.assertFalse(found.search("~/Downloads/proj.old"))


if __name__ == "__main__":
    unittest.main()
