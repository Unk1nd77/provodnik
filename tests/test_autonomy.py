"""Калибровка автономии: переход класса на выборочный контроль и откат по находке."""
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import autonomy  # noqa: E402


def clean(n, cls=None, audit="чисто", verdict="принять", **kw):
    r = {"n": n, "date": f"2026-12-{1 + n // 1000:02d}T{n // 60 % 24:02d}:{n % 60:02d}",
         "verdict": verdict, "audit": audit}
    if cls:
        r["class"] = cls
    if audit == "чисто":
        r["audit_text"] = "Проверил scripts/a.py и tests/test_a.py, тесты проходят. ИТОГ: чисто"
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
        self.assertRegex(out.getvalue(), r"Ц1, класс «правка скрипта»: принято подряд без находок \d+ из 59 по записи, \d+ из 59 по аудитам с разбором — осталось \d+")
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


def night(i, **kw):
    r = {"id": f"2026-12-20-{i}", "date": f"2026-12-20T{i:02d}:00", "verdict": "принять",
         "branch": f"night/2026-12-20-{i}"}
    if kw.get("audit") == "чисто":
        r["audit_text"] = "Проверил tools/night.py, находок нет."
    r.update(kw)
    return r


class SourcesTest(unittest.TestCase):
    """Ц1 по двум источникам: задачи В1 (v1-results.jsonl) и ночи (night.jsonl)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.v1 = os.path.join(self.tmp.name, "v1.jsonl")
        self.night = os.path.join(self.tmp.name, "night.jsonl")
        for name, value in (("RESULTS", self.v1), ("NIGHT", self.night)):
            patcher = unittest.mock.patch.object(autonomy, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def save(self, path, rows):
        with open(path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))

    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(autonomy.main(list(args)), 0)
        return out.getvalue()

    def test_night_finding_resets_the_count_of_v1_tasks(self):
        self.save(self.v1, [clean(i) for i in range(59)])  # декабрь, 1-е число
        self.save(self.night, [night(1, audit="чисто"), night(2, audit="брак"), night(3, audit="чисто")])
        st = autonomy.state(autonomy.load(autonomy.sources()))
        self.assertEqual((st["streak"], st["mode"]), (1, autonomy.FULL))
        self.assertEqual(st["last_finding"]["ref"], "ночь 2026-12-20-2")
        self.assertIn("Последняя находка: ночь 2026-12-20-2", self.run_cli("state"))

    def test_v1_finding_counts_when_nights_are_present(self):
        self.save(self.night, [night(1, audit="чисто")])
        self.save(self.v1, [clean(1), clean(25000, audit="брак")])  # задача после ночи по дате (26-е)
        st = autonomy.state(autonomy.load(autonomy.sources()))
        self.assertEqual((st["streak"], st["last_finding"]["ref"]), (0, "задача 25000"))

    def test_night_without_audit_and_stopped_nights_do_not_move_the_count(self):
        self.save(self.v1, [clean(i) for i in range(3)])
        self.save(self.night, [night(1), night(2, verdict="сигнал"), night(3, verdict="потолок")])
        st = autonomy.state(autonomy.load(autonomy.sources()))
        self.assertEqual((st["streak"], st["unaudited"]), (3, 1))

    def test_missing_night_file_is_fine(self):
        self.save(self.v1, [clean(1)])
        self.assertEqual(autonomy.sources(), [self.v1])
        self.assertIn("1 из 59", self.run_cli("streak"))

    def test_report_line_per_class_with_what_returned_to_full(self):
        self.save(self.v1, [clean(i, cls="а") for i in range(59)] + [clean(1, cls="б"), clean(2, cls="б", audit="брак")])
        self.save(self.night, [night(1, **{"class": "в"})])
        lines = self.run_cli("report").splitlines()
        self.assertEqual(len(lines), 3)
        self.assertIn("«а»: подряд без находок 59 из 59 по записи, 59 из 59 по аудитам с разбором, контроль выборочный; находок не было", lines[0])
        self.assertIn("«б»: подряд без находок 0 из 59 по записи, 0 из 59 по аудитам с разбором, контроль полный; на полный вернула находка: задача 2", lines[1])
        self.assertIn("«в»: подряд без находок 0 из 59 по записи, 0 из 59 по аудитам с разбором, контроль полный; находок не было", lines[2])

    def test_report_without_records(self):
        self.assertEqual(self.run_cli("report").strip(), "Автономия: записей нет.")


class ReviewTest(unittest.TestCase):
    """«Чисто» без разбора (В1: ответ хуку и строка «ИТОГ») в серию Ц1 не идёт."""
    THIN = "ROUTE.md я не исправлял: вы просили не править файлы.\nИТОГ: чисто\n"

    def test_reviewed_needs_a_checked_code_file_outside_the_verdict(self):
        self.assertTrue(autonomy.reviewed("Проверил `scripts/cost.py:81` — граница включительна.\nИТОГ: чисто"))
        self.assertFalse(autonomy.reviewed(self.THIN))
        self.assertFalse(autonomy.reviewed("ИТОГ: чисто scripts/a.py"))
        self.assertFalse(autonomy.reviewed(""))

    def test_thin_clean_does_not_count_but_record_count_shows_it(self):
        records = [clean(i) for i in range(59)] + [clean(59 + i, audit_text=self.THIN) for i in range(5)]
        st = autonomy.state(records)
        self.assertEqual((st["streak"], st["recorded"], st["thin"], st["mode"]), (59, 64, 5, autonomy.SAMPLE))
        records = [clean(i, audit_text=self.THIN) for i in range(59)]
        st = autonomy.state(records)
        self.assertEqual((st["streak"], st["recorded"], st["mode"]), (0, 59, autonomy.FULL))
        out = autonomy.say(st)
        self.assertIn("59 из 59 по записи, 0 из 59 по аудитам с разбором", out)
        self.assertIn("«Чисто» без разбора: 59", out)

    def test_audit_text_from_field_file_and_v1_folder(self):
        with tempfile.TemporaryDirectory() as d:
            own = os.path.join(d, "a.md")
            with open(own, "w", encoding="utf-8") as f:
                f.write("Проверил tools/x.py.\nИТОГ: чисто\n")
            with open(os.path.join(d, "audit-t07.md"), "w", encoding="utf-8") as f:
                f.write(self.THIN)
            with unittest.mock.patch.object(autonomy, "AUDITS", d):
                self.assertEqual(autonomy.audit_text({"audit_text": "x"}), "x")
                self.assertIn("tools/x.py", autonomy.audit_text({"audit_file": own, "n": 7}))
                self.assertEqual(autonomy.audit_text({"n": 7}), self.THIN)
                self.assertEqual(autonomy.audit_text({"n": 8}), "")
                self.assertEqual(autonomy.audit_text({"id": "ночь", "audit_file": os.path.join(d, "нет.md")}), "")
                records = [{"n": 7, "date": "2026-12-01", "verdict": "принять", "audit": "чисто"},
                           {"n": 9, "date": "2026-12-02", "verdict": "принять", "audit": "чисто", "audit_file": own}]
                st = autonomy.state(records)
                self.assertEqual((st["streak"], st["recorded"], st["thin"]), (1, 2, 1))

    def test_thin_finding_still_resets(self):
        records = [clean(i) for i in range(10)] + [clean(10, audit="брак", audit_text="ИТОГ: брак")]
        self.assertEqual(autonomy.state(records)["streak"], 0)

    def test_v1_data_two_numbers(self):
        st = autonomy.state(autonomy.load([autonomy.RESULTS]))
        self.assertLess(st["streak"], st["recorded"])
        self.assertGreater(st["thin"], 0)


if __name__ == "__main__":
    unittest.main()
