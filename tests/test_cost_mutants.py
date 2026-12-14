"""scripts/cost.py — счётчик расхода: границы, тексты и разбор, на которых выживали мутанты (замер 14.12, 47 %).

Записи разговоров — во временной папке (projects=…); main — с подменённым collect, без настоящего ~/.claude.
Приспособление записей — из tests/test_cost.py.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import cost  # noqa: E402
from test_cost import TABLE, answer, prompt, write  # noqa: E402


def printed(func, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = func(*args)
    return code, out.getvalue()


def acc(answers=0, usd=0.0, **tokens):
    row = cost.zero()
    row["answers"], row["usd"] = answers, usd
    row["tokens"].update(tokens)
    return row


def item(ident, own, main, subs=None, first="2026-12-01T10:00:00Z", last="2026-12-01T11:30:00Z", folder="f", n=0):
    return {"id": ident, "own": own, "main": main, "subs": subs or cost.zero(), "subagents": n,
            "first": first, "last": last, "folder": folder}


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.project = os.path.join(self.base, "proj")
        os.makedirs(self.project)
        self.store = os.path.join(self.base, "store")
        self.own = os.path.join(self.store, cost.folder_name(self.project))
        self.other = os.path.join(self.store, cost.folder_name(os.path.join(self.base, "elsewhere")))

    def report(self, since=None, table=TABLE):
        return cost.collect(self.project, since, table, projects=self.store)


class PatternTest(unittest.TestCase):
    def test_folder_name(self):
        self.assertEqual(cost.folder_name("/Users/d/a_b.c-д"), "-Users-d-a-b-c--")

    def test_pattern_boundaries(self):
        found = cost.pattern_for("/srv/proj")
        for text, hit in (("/srv/proj", True), ("/srv/proj/a.py", True), ("x=/srv/proj ", True),
                          ("/srv/proj-tests", False), ("/srv/proj.bak", False), ("/srv/proj_2", False),
                          ("/srv/projX", False), ("/srv/pro", False)):
            with self.subTest(text=text):
                self.assertEqual(bool(found.search(text)), hit)

    def test_home_form(self):
        home = os.path.expanduser("~")
        found = cost.pattern_for(os.path.join(home, "w", "p"))
        self.assertTrue(found.search("~/w/p/a.py"))
        self.assertFalse(cost.pattern_for("/elsewhere/p").search("~/other/p"))
        self.assertTrue(cost.pattern_for("~/w/p").search(os.path.join(home, "w", "p")))

    def test_touches_input(self):
        found = cost.pattern_for("/srv/proj")
        self.assertTrue(cost.touches_input({"file_path": "/srv/proj/a"}, found))
        self.assertTrue(cost.touches_input("cd /srv/proj", found))
        self.assertFalse(cost.touches_input("", found))
        self.assertFalse(cost.touches_input(None, found))
        self.assertFalse(cost.touches_input({"file_path": "/srv/other"}, found))
        self.assertTrue(cost.touches_input({"путь": "/srv/proj"}, cost.pattern_for("/srv/proj")))


class AccountingTest(unittest.TestCase):
    def test_zero_and_merge(self):
        self.assertEqual(cost.zero(), {"tokens": {"input": 0, "output": 0, "input_cache_creation": 0,
                                                  "input_cache_read": 0}, "usd": 0.0, "answers": 0})
        both = cost.merge(acc(1, 0.5, input=3, output=4), acc(2, 0.25, input=10, input_cache_read=7))
        self.assertEqual(both, {"tokens": {"input": 13, "output": 4, "input_cache_creation": 0, "input_cache_read": 7},
                                "usd": 0.75, "answers": 3})

    def test_add_answer_prices_and_unpriced(self):
        row, unpriced = cost.zero(), set()
        usage = {"input": 1000, "output": 100}
        cost.add_answer(row, {"model": "m", "usage": usage}, TABLE, unpriced)
        self.assertEqual((row["answers"], row["tokens"]["input"], row["tokens"]["output"]), (1, 1000, 100))
        self.assertAlmostEqual(row["usd"], 1000 * 1e-6 + 100 * 1e-5)
        for model in ("другая", "<synthetic>", None, ""):
            cost.add_answer(row, {"model": model, "usage": {}}, TABLE, unpriced)
        self.assertEqual(unpriced, {"другая"})
        self.assertEqual(row["answers"], 5)
        self.assertAlmostEqual(row["usd"], 1000 * 1e-6 + 100 * 1e-5, msg="без цены доллары не растут")

    def test_totals_split_own_and_other(self):
        report = {"sessions": [item("a", True, acc(1, 1.0), acc(1, 0.5)), item("b", False, acc(2, 0.25)),
                               item("c", True, acc(1, 2.0))]}
        own, other, both = cost.totals(report)
        self.assertEqual((own["answers"], own["usd"]), (3, 3.5))
        self.assertEqual((other["answers"], other["usd"]), (2, 0.25))
        self.assertEqual((both["answers"], both["usd"]), (5, 3.75))

    def test_tally_turns_since_seen_and_span(self):
        turns = [{"answers": [{"id": "a", "ts": "2026-12-01T09:00:00Z", "model": "m", "usage": {}},
                              {"id": "b", "ts": "2026-12-01T10:00:00Z", "model": "m", "usage": {}}], "hit": False},
                 {"answers": [{"id": "c", "ts": "2026-12-01T11:00:00Z", "model": "m", "usage": {}},
                              {"id": "b", "ts": "2026-12-01T12:00:00Z", "model": "m", "usage": {}}], "hit": True}]
        seen = {"x"}
        row, first, last = cost.tally_turns(turns, "2026-12-01T10:00:00Z", TABLE, set(), lambda t: True, seen)
        self.assertEqual((row["answers"], first, last), (2, "2026-12-01T10:00:00Z", "2026-12-01T11:00:00Z"))
        self.assertEqual(seen, {"x", "b", "c"})
        row, first, last = cost.tally_turns(turns, None, TABLE, set(), lambda t: t["hit"], set())
        self.assertEqual((row["answers"], first, last), (2, "2026-12-01T11:00:00Z", "2026-12-01T12:00:00Z"))
        row, first, last = cost.tally_turns(turns, "2027", TABLE, set(), lambda t: True, set())
        self.assertEqual((row["answers"], first, last), (0, None, None))


class EpochTest(unittest.TestCase):
    def test_epoch(self):
        self.assertEqual(cost._epoch("1970-01-01T00:00:10Z"), 10.0)
        self.assertEqual(cost._epoch("1970-01-02"), 86400.0)
        self.assertEqual(cost._epoch("вчера"), 0)


class SessionTest(Store):
    def test_span_and_subagent_count(self):
        path = os.path.join(self.own, "s1.jsonl")
        write(path, [prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:05Z", "a1"),
                     answer("2026-12-01T10:30:00Z", "a2")])
        write(os.path.join(self.own, "s1", "subagents", "x.jsonl"),
              [prompt("2026-12-01T09:00:00Z"), answer("2026-12-01T09:00:01Z", "s1")])
        write(os.path.join(self.own, "s1", "subagents", "y.jsonl"),
              [prompt("2026-12-01T11:00:00Z"), answer("2026-12-01T11:00:01Z", "s2")])
        write(os.path.join(self.own, "s1", "subagents", "z.jsonl"), [prompt("2026-12-01T11:00:00Z")])
        row = cost.session(path, None, TABLE, set(), set())
        self.assertEqual((row["id"], row["own"], row["subagents"]), ("s1", True, 2))
        self.assertEqual((row["first"], row["last"]), ("2026-12-01T09:00:01Z", "2026-12-01T11:00:01Z"))
        self.assertEqual((row["main"]["answers"], row["subs"]["answers"]), (2, 2))

    def test_subagent_only_span(self):
        path = os.path.join(self.own, "s2.jsonl")
        write(path, [prompt("2026-12-01T10:00:00Z")])
        write(os.path.join(self.own, "s2", "subagents", "x.jsonl"),
              [prompt("2026-12-01T09:00:00Z"), answer("2026-12-01T09:00:01Z", "s1")])
        row = cost.session(path, None, TABLE, set(), set())
        self.assertEqual((row["first"], row["last"], row["subagents"]), ("2026-12-01T09:00:01Z", "2026-12-01T09:00:01Z", 1))

    def test_mentions(self):
        path = os.path.join(self.base, "a.jsonl")
        write(path, [{"x": "нет"}, {"x": self.project + "/f.py"}])
        self.assertTrue(cost.mentions(path, cost.pattern_for(self.project)))
        self.assertFalse(cost.mentions(path, cost.pattern_for("/srv/none")))
        self.assertFalse(cost.mentions(os.path.join(self.base, "нет.jsonl"), cost.pattern_for(self.project)))


class CollectTest(Store):
    def test_report_shape_and_order(self):
        write(os.path.join(self.other, "o.jsonl"),
              [prompt("2026-12-01T08:00:00Z"), answer("2026-12-01T08:00:01Z", "o1", {"file_path": self.project + "/a"})])
        write(os.path.join(self.own, "s.jsonl"), [prompt("2026-12-01T10:00:00Z"), answer("2026-12-01T10:00:01Z", "a1")])
        write(os.path.join(self.own, "empty.jsonl"), [prompt("2026-12-01T10:00:00Z")])
        write(os.path.join(self.other, "miss.jsonl"),
              [prompt("2026-12-01T08:00:00Z"), answer("2026-12-01T08:00:01Z", "m1", {"file_path": "/srv/x"})])
        report = cost.collect(self.project, None, TABLE, projects=self.store)
        self.assertEqual((report["project"], report["since"], report["unpriced"], report["priced"]),
                         (self.project, None, [], True))
        self.assertEqual([(s["id"], s["own"], s["folder"]) for s in report["sessions"]],
                         [("s", True, cost.folder_name(self.project)),
                          ("o", False, cost.folder_name(os.path.join(self.base, "elsewhere")))])
        self.assertFalse(cost.collect(self.project, None, {}, projects=self.store)["priced"])

    def test_old_foreign_files_skipped_by_mtime_own_never(self):
        foreign = os.path.join(self.other, "o.jsonl")
        write(foreign, [prompt("2026-12-01T08:00:00Z"),
                        answer("2030-01-01T00:00:00Z", "o1", {"file_path": self.project + "/a"})])
        own = os.path.join(self.own, "s.jsonl")
        write(own, [prompt("2030-01-01T00:00:00Z"), answer("2030-01-01T00:00:01Z", "a1")])
        os.utime(foreign, (1000, 1000))
        os.utime(own, (1000, 1000))
        report = cost.collect(self.project, "2029-01-01", TABLE, projects=self.store)
        self.assertEqual([s["id"] for s in report["sessions"]], ["s"])
        os.utime(foreign, (1e10, 1e10))
        report = cost.collect(self.project, "2029-01-01", TABLE, projects=self.store)
        self.assertEqual(sorted(s["id"] for s in report["sessions"]), ["o", "s"])

    def test_unpriced_models_sorted(self):
        write(os.path.join(self.own, "s.jsonl"), [prompt("2026-12-01T10:00:00Z"),
                                                  answer("2026-12-01T10:00:01Z", "a1", model="я"),
                                                  answer("2026-12-01T10:00:02Z", "a2", model="б")])
        self.assertEqual(cost.collect(self.project, None, TABLE, projects=self.store)["unpriced"], ["б", "я"])


class ShowTest(unittest.TestCase):
    def test_full_report_lines(self):
        report = {"project": "/p", "since": "2026-12-01", "priced": True, "unpriced": ["x", "y"], "sessions": [
            item("abcdef1234", True, acc(2, 1.5, input=1234567, output=10), acc(1, 0.25), n=1),
            item("zzzzzzzzzz", False, acc(1, 0.125, input_cache_read=5), first=None, folder="-Users-a")]}
        _, text = printed(cost.show, report)
        lines = text.splitlines()
        self.assertEqual(lines[0], "Проект: /p  (с 2026-12-01 UTC)")
        self.assertEqual(lines[1], "Разговоров с работой по проекту: 2 (своих 1, из других папок 1)")
        self.assertEqual(lines[3], "- abcdef12  2026-12-01T10:00 … 11:30  своя папка  ≈$1.75  субагентов: 1")
        self.assertEqual(lines[4], "- zzzzzzzz  ? … 11:30  из -Users-a, только ходы с проектом  ≈$0.12  субагентов: 0")
        self.assertEqual(lines[5:11], ["", "Итого по проекту:", "             ввод: 1 234 567",
                                       "            вывод: 10", "     запись в кэш: 0", "   чтение из кэша: 5"])
        self.assertEqual(lines[12], "По ценам API: ≈$1.88  (своя папка ≈$1.75, другие папки ≈$0.12)"
                                    " — на подписке это расход лимита, не деньги.")
        self.assertEqual(lines[13], "Расход из других папок — нижняя граница: ходы с относительными путями не видны.")
        self.assertEqual(lines[14], "Цена не посчитана для моделей: x, y — доллары занижены.")
        self.assertEqual(len(lines), 15)

    def test_quiet_report(self):
        report = {"project": "/p", "since": None, "priced": False, "unpriced": [],
                  "sessions": [item("a", True, acc(1, 0.0))]}
        _, text = printed(cost.show, report)
        self.assertTrue(text.startswith("Проект: /p\n"))
        self.assertNotIn("нижняя граница", text)
        self.assertNotIn("Цена не посчитана", text)
        self.assertTrue(text.endswith("Таблицы цен нет: доллары не посчитаны, только токены.\n"))

    def test_fmt(self):
        self.assertEqual((cost.fmt(0), cost.fmt(999), cost.fmt(1000), cost.fmt(1234567)),
                         ("0", "999", "1 000", "1 234 567"))


class MainTest(unittest.TestCase):
    """main без настоящих записей: collect подменён, проверяется разбор аргументов и вывод."""

    def run_main(self, *argv, sessions=()):
        seen = []

        def collect(project, since):
            seen.append((project, since))
            return {"project": "/p", "since": since, "sessions": list(sessions), "unpriced": [], "priced": True}
        with mock.patch.object(cost, "collect", collect):
            code, text = printed(cost.main, list(argv))
        return code, text, seen

    def test_help_and_usage(self):
        for argv in (("--help",), ("-h",), ("/p", "--help")):
            code, text, seen = self.run_main(*argv)
            self.assertEqual((code, text.strip(), seen), (0, cost.__doc__.strip(), []))
        for argv in ((), ("--json",), ("/p", "--since"), ("/p", "--since", "--json")):
            with self.subTest(argv=argv):
                code, text, seen = self.run_main(*argv)
                self.assertEqual((code, text.strip(), seen), (1, cost.__doc__.strip(), []))

    def test_since_is_taken_out_of_args(self):
        code, _, seen = self.run_main("--since", "2026-12-01", "/p", "/q")
        self.assertEqual((code, seen), (0, [("/p", "2026-12-01")]))
        _, _, seen = self.run_main("/p")
        self.assertEqual(seen, [("/p", None)])

    def test_nothing_found(self):
        code, text, _ = self.run_main("/p")
        self.assertEqual((code, text), (0, f"Работы с проектом /p в записях разговоров не найдено ({cost.PROJECTS}).\n"))

    def test_json_has_totals(self):
        code, text, _ = self.run_main("/p", "--json", sessions=[item("a", True, acc(1, 1.0)), item("b", False, acc(2, 0.5))])
        data = json.loads(text)
        self.assertEqual(code, 0)
        self.assertEqual((data["total"]["answers"], data["own_total"]["usd"], data["other_total"]["answers"]), (3, 1.0, 2))
        self.assertIn('\n "project": "/p"', text)

    def test_report_is_shown(self):
        code, text, _ = self.run_main("/p", sessions=[item("a", True, acc(1, 1.0))])
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("Проект: /p\n"))


if __name__ == "__main__":
    unittest.main()
