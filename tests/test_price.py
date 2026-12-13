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

    def test_v1_results_have_no_named_fork(self):
        """Ц2 на 20 задачах В1: вилку никто не называл — 0 из 20 (docs/runs/c2-price.md)."""
        rows = price.load(os.path.join(ROOT, "docs", "runs", "v1-results.jsonl"))
        result = price.check(rows)
        self.assertEqual((result["total"], result["inside"]), (20, 0))
        self.assertEqual({r[3] for r in result["rows"]}, {"вилку не называли"})


if __name__ == "__main__":
    unittest.main()
