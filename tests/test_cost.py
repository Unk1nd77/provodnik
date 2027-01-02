"""Счётчик расхода cost.py: свои разговоры целиком, чужие — по ходам с путём проекта, без двойного счёта."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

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

    def test_home_shortcut_matches(self):
        home = os.path.expanduser("~")
        found = cost.pattern_for(os.path.join(home, "Downloads", "proj"))
        self.assertTrue(found.search('{"command": "ls ~/Downloads/proj/src"}'))
        self.assertTrue(found.search('"~/Downloads/proj"'))
        self.assertFalse(found.search("~/Downloads/proj-tests/x"))
        self.assertFalse(found.search("~/Downloads/proj.old"))


class UnknownOptionTest(unittest.TestCase):
    """`--jsno` молча давал текст вместо JSON с кодом 0. Записи подменены через HOME."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.project = os.path.join(base, "proj")
        os.makedirs(self.project)
        write(os.path.join(self.home, ".claude", "projects", cost.folder_name(self.project), "s.jsonl"), [
            prompt("2026-11-30T10:00:00Z"), answer("2026-11-30T10:00:01Z", "a1"),
            prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a2")])

    def run_cost(self, *options):
        env = {k: v for k, v in os.environ.items() if not k.startswith("LANGFUSE_")}
        env.update(HOME=self.home, PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, cost.__file__, self.project, *options],
                              env=env, capture_output=True, encoding="utf-8", timeout=60)

    def test_unknown_option_is_named_and_fails(self):
        for options, named in ((["--jsno"], "--jsno"), (["--json", "--jsno"], "--jsno"),
                               (["--since", "2026-12-01", "-j"], "-j")):
            with self.subTest(options=options):
                done = self.run_cost(*options)
                self.assertEqual(done.returncode, 1)
                self.assertIn(f"неизвестная опция: {named}; есть --since, --json", done.stderr)
                self.assertEqual(done.stdout, "")

    def test_unknown_option_stops_before_reading_records(self):
        with mock.patch.object(cost, "collect") as collect, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cost.main([self.project, "--jsno"]), 1)
        collect.assert_not_called()

    def test_known_options_work_as_before(self):
        for options, answers in ((["--json"], 2), (["--json", "--since", "2026-12-01"], 1),
                                 (["--since=2026-12-01", "--json"], 1)):
            with self.subTest(options=options):
                done = self.run_cost(*options)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(done.stdout)["total"]["answers"], answers)
        done = self.run_cost("--since", "2026-12-01")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("2026-12-01T10:00", done.stdout)


class ShowEndTimeTest(unittest.TestCase):
    def shown(self, last):
        item = {"id": "abcdef012345", "own": True, "folder": "f", "first": "2026-12-01T10:20:30Z",
                "last": last, "main": cost.zero(), "subs": cost.zero(), "subagents": 0}
        report = {"project": "p", "since": None, "sessions": [item], "priced": True, "unpriced": []}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cost.show(report)
        return next(line for line in out.getvalue().splitlines() if line.startswith("- abcdef01"))

    def test_unknown_end_prints_question_mark(self):
        self.assertIn("2026-12-01T10:20 … ?  ", self.shown(None))
        self.assertIn("2026-12-01T10:20 … ?  ", self.shown(""))

    def test_known_end_prints_hours_and_minutes(self):
        self.assertIn("2026-12-01T10:20 … 11:45  ", self.shown("2026-12-01T11:45:59Z"))


class LeanParseTest(unittest.TestCase):
    """cost.turns_of не держит выводы инструментов, но обязан считать ровно то же, что прежний счёт
    по trace.parse. Свидетель — trace.parse на золотых записях, а не ожидания, списанные с нового кода."""
    DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    PATTERNS = (None, "/stub/project", "/stub/file-1", "/nowhere/else")

    def records(self):
        found = []
        for name in ("small.jsonl", "with_subagent.jsonl", "continued.jsonl"):
            path = os.path.join(self.DATA, name)
            found.append(path)
            found.extend(sub for _, sub in cost.tracing.subagents(path))
        return found

    def old_session(self, path, found):
        """Счёт до правки: trace.parse и путь в json входа каждого вызова."""
        def touches(turn):
            return any(found.search(json.dumps(tool["input"], ensure_ascii=False)) for tool in turn["tools"])
        keep = (lambda turn: True) if found is None else touches
        table, unpriced, seen = cost.tracing.prices(cost.tracing.config()), set(), set()
        main = cost.tally_turns(cost.tracing.parse(path), None, table, unpriced, keep, seen)
        subs = [cost.tally_turns(cost.tracing.parse(sub), None, table, unpriced, keep, seen)
                for _, sub in cost.tracing.subagents(path) if found is None or cost.mentions(sub, found)]
        return main, subs

    def test_turns_match_trace_parse(self):
        for path in self.records():
            old, new = cost.tracing.parse(path), cost.turns_of(path)
            with self.subTest(path=os.path.basename(path)):
                self.assertEqual(len(old), len(new))
                for a, b in zip(old, new):
                    self.assertEqual([(x["id"], x["ts"], x["model"], x["usage"]) for x in a["answers"]],
                                     [(x["id"], x["ts"], x["model"], x["usage"]) for x in b["answers"]])

    def test_hit_matches_old_touches(self):
        hits = 0
        for path in self.records():
            for raw in self.PATTERNS[1:]:
                found = cost.pattern_for(raw)
                old = [any(found.search(json.dumps(t["input"], ensure_ascii=False)) for t in turn["tools"])
                       for turn in cost.tracing.parse(path)]
                new = [turn["hit"] for turn in cost.turns_of(path, found)]
                hits += sum(new)
                with self.subTest(path=os.path.basename(path), pattern=raw):
                    self.assertEqual(old, new)
        self.assertGreater(hits, 0)  # иначе сверка ничего не сверила

    def test_sums_are_the_same_as_before(self):
        table = cost.tracing.prices(cost.tracing.config())
        for path in (os.path.join(self.DATA, n) for n in ("small.jsonl", "with_subagent.jsonl", "continued.jsonl")):
            for raw in self.PATTERNS:
                found = None if raw is None else cost.pattern_for(raw)
                (main, _, _), subs = self.old_session(path, found)
                item = cost.session(path, None, table, set(), set(), found)
                with self.subTest(path=os.path.basename(path), pattern=raw):
                    self.assertEqual(item["main"]["tokens"], main["tokens"])
                    self.assertEqual(item["main"]["answers"], main["answers"])
                    self.assertAlmostEqual(item["main"]["usd"], main["usd"], places=9)
                    old_subs = cost.zero()
                    for acc, _, _ in subs:
                        old_subs = cost.merge(old_subs, acc)
                    self.assertEqual(item["subs"]["tokens"], old_subs["tokens"])
                    self.assertAlmostEqual(item["subs"]["usd"], old_subs["usd"], places=9)

    def test_tool_outputs_are_not_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "s.jsonl")
            rows = [
                {"type": "user", "timestamp": "2026-12-01T10:00:00Z", "message": {"role": "user", "content": "го"}},
                {"type": "assistant", "timestamp": "2026-12-01T10:00:01Z", "message": {
                    "id": "m1", "model": "claude-opus-5-5", "usage": {"input_tokens": 3, "output_tokens": 4},
                    "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/p/a"}}]}},
                {"type": "user", "timestamp": "2026-12-01T10:00:02Z", "message": {"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": "t1", "content": "ВЫВОД" * 1000}]}},
            ]
            with open(path, "w") as handle:
                handle.write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n")
            turns = cost.turns_of(path, cost.pattern_for("/p"))
            self.assertEqual(len(turns), 1)
            self.assertTrue(turns[0]["hit"])
            self.assertEqual(turns[0]["answers"][0]["usage"]["output"], 4)
            self.assertNotIn("ВЫВОД", json.dumps(turns, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
