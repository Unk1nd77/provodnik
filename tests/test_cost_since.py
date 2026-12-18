"""cost.py --since: принимаются только значения, которые фильтр сравнивает верно; смещение переводится."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cost  # noqa: E402
from test_cost import TABLE, answer, prompt, write  # noqa: E402

TS = "2026-12-01T08:00:00.000Z"


class SinceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.project = os.path.join(base, "proj")
        os.makedirs(self.project)
        self.store = os.path.join(base, "store")
        own = os.path.join(self.store, cost.folder_name(self.project))
        write(os.path.join(own, "s.jsonl"), [prompt(TS), answer(TS, "a1")])

    def tearDown(self):
        self.tmp.cleanup()

    def count(self, since):
        report = cost.collect(self.project, since, TABLE, projects=self.store)
        return cost.totals(report)[2]["answers"]

    def test_filter_on_millisecond_stamp(self):
        for since, expected in (("2026-12-01 10:00", 0), ("2026-12-01T10:00:00+03:00", 1),
                                ("2026-12-01T10:00:00+0300", 1), ("2026-12-01T08:00:00Z", 1),
                                ("2026-12-01T05:00:00-03:00", 1), ("2026-12-01T08:00:01Z", 0),
                                ("2026-12-01", 1), ("2026-12-01T10:00:00", 0), ("2026-12-01T08:00", 1)):
            with self.subTest(since=since):
                self.assertEqual(self.count(since), expected)

    def test_offset_is_converted_not_dropped(self):
        self.assertEqual(cost.normalize_since("2026-12-01T10:00:00+03:00"), "2026-12-01T07:00:00")
        self.assertEqual(cost.normalize_since("2026-12-01T00:30:00+03:00"), "2026-11-30T21:30:00")
        self.assertEqual(cost._epoch("2026-12-01T10:00:00+03:00"), cost._epoch("2026-12-01T07:00:00Z"))

    def test_junk_is_rejected(self):
        for bad in ("вчера", "12.12", "", "2026-13-01", "2026-12-01T25:00", "2026-12-01+03:00", "2026-12-01T10:00:00.5Z",
                    "0001-01-01T00:00+01:00", "9999-12-31T23:00-02:00", "2026-12-01T10:00+99:99",
                    "2026-12-01T10:00+03:60", "2026-12-01T10:00+24:00"):
            with self.subTest(since=bad):
                with self.assertRaises(ValueError):
                    cost.normalize_since(bad)

    def test_cli_junk_gives_help_and_code_1(self):
        for bad in ("вчера", "12.12", "0001-01-01T00:00+01:00", "2026-12-01T10:00+99:99"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                code = cost.main([self.project, "--since", bad])
            self.assertEqual(code, 1)
            self.assertIn("Запуск:", out.getvalue())

    def run_main(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = cost.main(list(args))
        return code, out.getvalue()

    def test_cli_empty_since_gives_help_and_code_1(self):
        for args in (["--since", ""], ["--since="]):
            with self.subTest(args=args):
                code, text = self.run_main(self.project, *args)
                self.assertEqual(code, 1)
                self.assertIn("Запуск:", text)

    def test_cli_equals_form_reads_like_separate_form(self):
        for bad in ("вчера", "12.12"):
            code, text = self.run_main(self.project, "--since=" + bad)
            self.assertEqual(code, 1)
            self.assertIn("Запуск:", text)
        real = cost.collect  # main зовёт collect без папки записей — подставляем подменённую
        with unittest.mock.patch.object(
                cost, "collect", lambda project, since=None: real(project, since, TABLE, projects=self.store)):
            for since, expected in (("2026-12-01T10:00:00+03:00", 1), ("2026-12-01 10:00", 0)):
                with self.subTest(since=since):
                    pair = self.run_main(self.project, "--since", since, "--json")
                    eq = self.run_main(self.project, "--since=" + since, "--json")
                    self.assertEqual(eq[0], 0)
                    self.assertEqual(eq[1], pair[1])
                    self.assertEqual(json.loads(eq[1])["total"]["answers"], expected)


if __name__ == "__main__":
    unittest.main()
