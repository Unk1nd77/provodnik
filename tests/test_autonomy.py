"""Калибровка автономии: переход класса на выборочный контроль и откат по находке."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import autonomy  # noqa: E402


def clean(n, cls=None, audit="чисто", verdict="принять", **kw):
    r = {"n": n, "date": f"2026-12-{1 + n // 1000:02d}T{n // 60 % 24:02d}:{n % 60:02d}",
         "verdict": verdict, "audit": audit}
    if cls:
        r["class"] = cls
    r.update(kw)
    return r


class StateTest(unittest.TestCase):
    def test_need_clean_in_a_row_switches_to_sampling(self):
        st = autonomy.state([clean(i) for i in range(58)])
        self.assertEqual((st["streak"], st["mode"]), (58, autonomy.FULL))
        st = autonomy.state([clean(i) for i in range(59)])
        self.assertEqual((st["streak"], st["mode"]), (59, autonomy.SAMPLE))

    def test_planted_finding_returns_class_to_full_control(self):
        records = [clean(i) for i in range(70)]
        self.assertEqual(autonomy.state(records)["mode"], autonomy.SAMPLE)
        records.append(clean(70, audit="брак"))
        st = autonomy.state(records)
        self.assertEqual((st["streak"], st["mode"], st["read_next"]), (0, autonomy.FULL, True))
        self.assertEqual(st["last_finding"]["n"], 70)

    def test_late_finding_record_counts_by_date_not_file_order(self):
        records = [clean(i) for i in range(1, 61)]
        late = clean(30, audit="брак", verdict=None)  # поздняя запись, но по дате в середине
        late["date"] += ":30"
        records.insert(0, late)
        st = autonomy.state(records)
        self.assertEqual(st["streak"], 30)
        self.assertEqual(st["mode"], autonomy.FULL)

    def test_one_in_every_is_read_in_sampling(self):
        reads = []
        for extra in range(20):
            st = autonomy.state([clean(i) for i in range(59 + extra)])
            reads.append(st["read_next"])
        self.assertEqual(sum(reads), 2)
        self.assertEqual([i for i, r in enumerate(reads) if r], [9, 19])

    def test_planted_returned_and_unaudited_do_not_move_the_count(self):
        records = [clean(i) for i in range(5)]
        records += [clean(10, audit=None, verdict="вернуть", planted=True),
                    clean(11, audit="брак", planted=True),
                    clean(12, audit=None, verdict="вернуть"),
                    clean(13, audit=None)]
        st = autonomy.state(records)
        self.assertEqual((st["streak"], st["findings"], st["unaudited"]), (5, 0, 1))

    def test_classes_are_counted_apart(self):
        records = [clean(i, cls="а") for i in range(59)] + [clean(100, cls="б", audit="брак")]
        self.assertEqual(autonomy.state(records, "а")["mode"], autonomy.SAMPLE)
        self.assertEqual(autonomy.state(records, "б")["mode"], autonomy.FULL)
        self.assertEqual(autonomy.state(records)["streak"], 0)

    def test_cli_on_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                for i in range(3):
                    f.write(json.dumps(clean(i), ensure_ascii=False) + "\n\n")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(autonomy.main(["state", path]), 0)
            self.assertIn("принято подряд без находок 3 из 59", out.getvalue())
            self.assertIn("полный", out.getvalue())
            out = io.StringIO()
            with redirect_stdout(out):
                autonomy.main(["state", "--need", "3", "--json", path])
            self.assertEqual(json.loads(out.getvalue())["mode"], autonomy.SAMPLE)

    def test_v1_data_is_readable(self):
        st = autonomy.state(autonomy.load([autonomy.RESULTS]))
        self.assertEqual(st["mode"], autonomy.FULL)
        self.assertGreater(st["findings"], 0)


class StreakTest(unittest.TestCase):
    def test_counts_every_class_and_what_is_left(self):
        records = ([clean(i, cls="а") for i in range(59)] + [clean(100, cls="б", audit="брак")]
                   + [clean(101 + i, cls="б") for i in range(4)] + [clean(200, cls="в", planted=True)])
        rows = {r["class"]: r for r in autonomy.streaks(records)}
        self.assertEqual(set(rows), {"а", "б"})
        self.assertEqual((rows["а"]["streak"], rows["а"]["left"], rows["а"]["done"]), (59, 0, True))
        self.assertEqual((rows["б"]["streak"], rows["б"]["left"], rows["б"]["done"]), (4, 55, False))

    def test_cli_on_v1_data(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(autonomy.main(["streak"]), 0)
        self.assertRegex(out.getvalue(), r"Ц1, класс «правка скрипта»: принято подряд без находок \d+ из 59 — осталось \d+")
        out = io.StringIO()
        with redirect_stdout(out):
            autonomy.main(["streak", "--json", "--need", "1"])
        self.assertTrue(json.loads(out.getvalue())[0]["done"])

    def test_empty_file_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            open(path, "w").close()
            out = io.StringIO()
            with redirect_stdout(out):
                autonomy.main(["streak", path])
            self.assertEqual(out.getvalue().strip(), "Ц1: записей нет.")


if __name__ == "__main__":
    unittest.main()
