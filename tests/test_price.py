"""price.py — цель Ц2: факт расхода внутри названной до работы вилки на последних N задачах."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import price  # noqa: E402


def task(n, usd, low=None, high=None, named=None):
    row = {"n": n, "usd": usd, "date": f"2026-12-{n:02d}T10:00"}
    if low is not None:
        row["forecast"] = {"low": low, "high": high}
        if named:
            row["forecast"]["named"] = named
    return row


class CheckTest(unittest.TestCase):
    def test_inside_above_below_and_missing(self):
        rows = [task(1, 1.0, 0.5, 1.5), task(2, 2.0, 0.5, 1.5), task(3, 0.1, 0.5, 1.5), task(4, 1.0)]
        verdicts = [r[3] for r in price.check(rows)["rows"]]
        self.assertEqual(verdicts, ["внутри", "выше", "ниже", "вилку не называли"])
        self.assertEqual(price.check(rows)["inside"], 1)

    def test_fork_named_after_start_does_not_count(self):
        late = task(5, 1.0, 0.5, 1.5, named="2026-12-05T11:00")
        self.assertEqual(price.check([late])["rows"][0][3], "вилка названа после начала работы")
        early = task(5, 1.0, 0.5, 1.5, named="2026-12-05T09:00")
        self.assertEqual(price.check([early])["rows"][0][3], "внутри")

    def test_broken_fork_is_not_a_fork(self):
        rows = [task(1, 1.0, 2.0, 1.0), {"n": 2, "usd": 1.0, "forecast": {"low": "a", "high": 2}}]
        self.assertEqual({r[3] for r in price.check(rows)["rows"]}, {"вилка без чисел low ≤ high"})

    def test_bool_and_nan_are_not_fork_numbers(self):
        forks = ['"low": true, "high": 2', '"low": 0, "high": true', '"low": false, "high": 2',
                 '"low": NaN, "high": 2', '"low": 0, "high": NaN', '"low": NaN, "high": NaN']
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tasks.jsonl")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("".join(f'{{"usd": 1.0, "forecast": {{{f}}}}}\n' for f in forks))
            result = price.check(price.load(path))
        self.assertEqual([r[3] for r in result["rows"]], ["вилка без чисел low ≤ high"] * len(forks))
        self.assertEqual(price.check([task(1, 1.0, 0, 2)])["rows"][0][3], "внутри")

    def test_only_last_tasks_by_date(self):
        rows = [task(n, 1.0, 0.5, 1.5) for n in range(1, 21)] + [task(25, 9.0, 0.5, 1.5), task(24, 9.0)]
        result = price.check(price.load_rows(rows), last=20)
        self.assertEqual((result["total"], result["inside"]), (20, 18))

    def test_spread_finds_narrowest_cover(self):
        rows = [task(n, usd) for n, usd in enumerate([5.0, 1.0, 1.1, 1.2, 0.9, 9.0], 1)]
        low, high, _ = price.spread(rows, last=6, need=4)
        self.assertEqual((low, high), (0.9, 1.2))
        self.assertIsNone(price.spread(rows, last=6, need=7))


class CommandTest(unittest.TestCase):
    def run_price(self, rows, *args):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tasks.jsonl")
            with open(path, "w") as handle:
                handle.write("".join(json.dumps(r) + "\n" for r in rows))
            return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "price.py"), "check", path, *args],
                                  capture_output=True, text=True)

    def test_goal_reached_exit_zero(self):
        rows = [task(n, 1.0, 0.5, 1.5) for n in range(1, 17)] + [task(n, 3.0, 0.5, 1.5) for n in range(17, 21)]
        out = self.run_price(rows)
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("Ц2: 16 из последних 20", out.stdout)

    def test_fewer_tasks_than_window_is_not_reached(self):
        out = self.run_price([task(n, 1.0, 0.5, 1.5) for n in range(1, 17)])
        self.assertEqual(out.returncode, 1, out.stdout)

    def test_bad_input_exit_two(self):
        out = self.run_price([task(1, 1.0)], "--last", "0")
        self.assertEqual(out.returncode, 2)
        self.assertIn("--last ждёт число", out.stdout)

    def test_line_that_is_not_an_object_exit_two(self):
        out = self.run_price([task(1, 1.0), [1]])
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertIn("tasks.jsonl:2: не объект", out.stdout)
        self.assertNotIn("Traceback", out.stdout + out.stderr)

    def test_v1_results_have_no_named_fork(self):
        """Ц2 на 20 задачах В1: вилку никто не называл — 0 из 20 (docs/runs/c2-price.md)."""
        rows = price.load(os.path.join(ROOT, "tests", "data", "v1-results-2026-12-14.jsonl"))  # заморожено: В1 перегоняют
        result = price.check(rows)
        self.assertEqual((result["total"], result["inside"]), (16, 0))  # 4 подложенные задачи В1 не в счёт
        self.assertEqual({r[3] for r in result["rows"]}, {"вилку не называли"})


class MainOutputTest(unittest.TestCase):
    """main в процессе: точный вывод и коды выхода (замер мутантами 14.12 — разбор опций и печать не покрыты)."""

    def run_main(self, rows, *args):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "tasks.jsonl")
            with open(path, "w") as handle:
                handle.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows) + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = price.main([args[0], path, *args[1:]])
        return code, out.getvalue()

    def test_check_prints_each_row_and_the_total(self):
        rows = [dict(task(1, 1.0, 0.5, 1.5), words="первая"), {"n": 7, "usd": None, "date": "2026-12-02"},
                dict(task(3, 2.0), task="третья")]
        code, out = self.run_main(rows, "check", "--last", "3", "--need", "1")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], "   $1.00      $0.50–$1.50  внутри                           первая")
        self.assertEqual(lines[1], "       —                —  нет факта расхода                7")
        self.assertEqual(lines[2], "   $2.00                —  вилку не называли                третья")
        self.assertEqual(lines[-1], "Ц2: 1 из последних 3 внутри вилки (нужно ≥ 1 из 3) — достигнута.")
        self.assertEqual(lines[-2], "")

    def test_check_not_reached_text(self):
        code, out = self.run_main([task(1, 1.0, 0.5, 1.5)], "check", "--last", "1", "--need", "1")
        self.assertEqual(code, 0)
        code, out = self.run_main([task(1, 5.0, 0.5, 1.5)], "check", "--last", "1", "--need", "1")
        self.assertEqual(code, 1)
        self.assertTrue(out.rstrip().endswith("— не достигнута."), out)
        self.assertIn("выше", out)

    def test_name_falls_back_to_task_then_number(self):
        self.assertEqual(price.check([{"n": 4, "usd": 1, "task": "т"}])["rows"][0][0], "т")
        self.assertEqual(price.check([{"n": 4, "usd": 1}])["rows"][0][0], "4")
        self.assertEqual(price.check([{"usd": 1}])["rows"][0][0], "?")
        self.assertEqual(price.check([{"usd": 1, "words": "w", "task": "т"}])["rows"][0][0], "w")

    def test_rows_without_date_go_first(self):
        rows = price.load_rows([{"n": 1, "date": "2026-12-02"}, {"n": 2}, {"n": 3, "date": "2026-12-01"}])
        self.assertEqual([r["n"] for r in rows], [2, 3, 1])

    def test_spread_command_both_ways(self):
        rows = [task(n, usd) for n, usd in enumerate([1.0, 2.0, 3.0], 1)]
        code, out = self.run_main(rows, "spread", "--last", "3", "--need", "2")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "по 3 последним задачам 2 уложились бы в $1.00–$2.00; медиана $2.00. "
                                      "Это прошлое, а не вилка: вилку называют до работы.")
        code, out = self.run_main(rows, "spread", "--need", "4")
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), "фактов меньше 4 — вилку не из чего подсказать")

    def test_help_and_bad_calls(self):
        import contextlib
        import io
        for argv, code in ((["--help"], 0), (["-h"], 0), ([], 2), (["check"], 2), (["other", "x"], 2)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(price.main(argv), code, argv)
            self.assertIn("price.py check", out.getvalue())
        code, out = self.run_main([], "check", "--need", "x")
        self.assertEqual((code, out.strip()), (2, "Не сделано: --need ждёт число больше нуля"))
        code, out = self.run_main([], "check", "--last")
        self.assertEqual(code, 2)
        with self.assertRaises(ValueError):
            price.options(["--last", "0"])
        self.assertEqual(price.options(["a", "--last", "5"]), ({"last": 5, "need": 16}, ["a"]))

    def test_need_over_last_is_bad_input(self):
        rows = [task(n, 1.0, 0.5, 1.5) for n in range(1, 21)]
        for command in ("check", "spread"):
            code, out = self.run_main(rows, command, "--need", "30")
            self.assertEqual((code, out.strip()), (2, "Не сделано: --need не больше --last"), command)
            code, out = self.run_main(rows, command, "--last", "20", "--need", "20")
            self.assertEqual(code, 0, out)

    def test_load_names_bad_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w") as handle:
                handle.write('{"n": 1}\n\nnot json\n')
            with self.assertRaisesRegex(ValueError, r"t\.jsonl:3: не JSON"):
                price.load(path)

    def test_fork_edges(self):
        self.assertEqual(price.fork({"forecast": {"low": 0, "high": 0}})[0], (0.0, 0.0))
        self.assertEqual(price.fork({"forecast": {"low": -1, "high": 2}})[1], "вилка без чисел low ≤ high")
        self.assertEqual(price.fork({"forecast": {"low": 1, "high": 1}, "date": "2026-12-01T10:00",
                                     "named": "x"})[0], (1.0, 1.0))
        same = {"forecast": {"low": 1, "high": 2, "named": "2026-12-01T10:00"}, "date": "2026-12-01T10:00"}
        self.assertEqual(price.fork(same)[0], (1.0, 2.0))
        self.assertEqual(price.check([task(1, 1.5, 0.5, 1.5)])["rows"][0][3], "внутри")
        self.assertEqual(price.check([task(1, 0.5, 0.5, 1.5)])["rows"][0][3], "внутри")


class RoundsTest(unittest.TestCase):
    """Вилка и круги приёмки (ночи 14-8 и 14-9: $1.21 и $1.34 за три круга при верхе $0.99)."""

    def test_rounds_of_list_number_and_nothing(self):
        self.assertEqual(price.rounds_of({"rounds": [{}, {}, {}]}), 3)
        self.assertEqual(price.rounds_of({"rounds": 2}), 2)
        self.assertIsNone(price.rounds_of({"rounds": []}))
        self.assertIsNone(price.rounds_of({"rounds": 0}))
        self.assertIsNone(price.rounds_of({"rounds": "3"}))
        self.assertIsNone(price.rounds_of({}))

    def test_by_rounds_groups_last_facts(self):
        rows = [{"usd": 9, "rounds": 1}, {"usd": 0.7, "rounds": [{}]}, {"usd": 0.5, "rounds": [{}]},
                {"usd": 1.3, "rounds": [{}, {}, {}]}, {"usd": None, "rounds": 1}, {"usd": 0.6}]
        self.assertEqual(price.by_rounds(rows, last=5), {1: [0.5, 0.7], 3: [1.3], None: [0.6]})

    def test_line_says_when_returns_break_the_fork(self):
        rows = [{"usd": 0.5 + i / 100, "rounds": 1} for i in range(3)] + [{"usd": 1.3, "rounds": 3}]
        self.assertEqual(price.rounds_line(rows, 4, 3),
                         "по кругам: 1 круг — 3: $0.50–$0.52; 3 круга — 1: $1.30–$1.30. Больше одного круга — 1 "
                         "из 4; вилка на 3 из 4 держится, только если таких не больше 1.")
        rows.append({"usd": 1.0, "rounds": 2})
        self.assertTrue(price.rounds_line(rows, 5, 4).endswith("не больше 1 — сейчас больше: дробить задачи, а не "
                                                               "раздувать вилку."), price.rounds_line(rows, 5, 4))
        self.assertIn("5 кругов — 1", price.rounds_line([{"usd": 1, "rounds": 5}], 1, 1))
        self.assertEqual(price.rounds_line([{"usd": 1}], 1, 1), "")

    def test_probes_and_planted_are_not_tasks_anywhere(self):
        fork = {"low": 0.5, "high": 1.0}
        rows = [{"id": "a", "usd": 0.7, "forecast": fork}, {"id": "2026-12-13-cap-test", "usd": 0.1, "forecast": fork},
                {"id": "b", "usd": 0.2, "planted": True, "forecast": fork}, {"id": "x-test", "usd": 3},
                {"id": "c", "usd": 0.8, "forecast": fork, "planted": False}]
        self.assertEqual([r["id"] for r in price.real(rows)], ["a", "c"])
        result = price.check(rows, last=20, need=2)
        self.assertEqual((result["total"], result["inside"]), (2, 2))
        self.assertEqual(price.spread(rows, last=20, need=2)[:2], (0.7, 0.8))
        self.assertFalse(price.is_probe({"id": "test-1"}))
        self.assertTrue(price.is_probe({"id": "2026-12-13-plant-test"}))

    def test_observe_uses_the_same_rule(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import observe
        for row in ({"id": "n-test"}, {"id": "n", "planted": True}, {"id": "n"}, {}):
            self.assertEqual(observe.is_probe(row), price.is_probe(row), row)

    def test_planted_tasks_do_not_shape_the_fork(self):
        rows = [{"usd": u, "rounds": 1} for u in (0.6, 0.7, 0.8)] + [{"usd": 0.1, "rounds": 1, "planted": True}]
        self.assertEqual(price.spread(rows, last=4, need=3)[:2], (0.6, 0.8))
        self.assertEqual(price.by_rounds(rows, last=4), {1: [0.6, 0.7, 0.8]})
        self.assertEqual(len(price.real(rows + [{"usd": 1, "planted": False}])), 4)

    def test_spread_prints_rounds_and_the_fork_is_not_widened(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.jsonl")
            with open(path, "w") as handle:
                for n, (usd, rounds) in enumerate([(0.5, 1), (0.6, 1), (0.7, 1), (1.4, 3)], 1):
                    handle.write(json.dumps({"n": n, "usd": usd, "rounds": [{}] * rounds}) + "\n")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(price.main(["spread", path, "--last", "4", "--need", "3"]), 0)
        lines = out.getvalue().splitlines()
        self.assertTrue(lines[0].startswith("по 4 последним задачам 3 уложились бы в $0.50–$0.70;"), lines[0])
        self.assertTrue(lines[1].startswith("по кругам: 1 круг — 3: $0.50–$0.70; 3 круга — 1"), lines[1])


if __name__ == "__main__":
    unittest.main()
