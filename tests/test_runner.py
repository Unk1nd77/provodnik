"""tools/runner.py — общее у ночей и замера В1 (В6 «вынести повторившееся»)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import runner  # noqa: E402


def done(code=0, out=""):
    return subprocess.CompletedProcess([], code, out, "")


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wt = self.tmp.name

    def test_route_with_and_without_budget(self):
        plain = runner.route("Ночная задача 1", "правка в Проводнике", "слова")
        self.assertIn("**Масштаб:** один человек, правка в Проводнике.\n\n**Хорошо, когда:** слова", plain)
        self.assertNotIn("Бюджет", plain)
        paid = runner.route("Задача В1-2", "правка", "слова", budget="$2 на строителя.")
        self.assertIn("правка.\n\n**Бюджет:** $2 на строителя.\n\n**Хорошо, когда:**", paid)
        self.assertIn(f"`{runner.TESTS}`", paid)

    def test_builder_prompt_names_scope_and_returned_work(self):
        text = runner.builder_prompt("/w", "слова", "сценарий 3 упал", change="правку в scripts/",
                                     keep_out="ROUTE.md, route/ и docs/runs/")
        self.assertIn("Сделай правку в scripts/ и тест на неё", text)
        self.assertIn("ROUTE.md, route/ и docs/runs/ не трогай", text)
        self.assertTrue(text.endswith("сценарий 3 упал\nИсправь и закоммить."))
        self.assertNotIn("Приёмка вернула", runner.builder_prompt("/w", "слова"))

    def test_accept_repeats_once_and_sums_spend(self):
        calls = []

        def run(args, cwd):
            calls.append(args)
            return done(1, "приёмщик не отделил часть. Стоило $0.20.") if len(calls) == 1 else done(0, "Стоило $0.30.")
        out, report, cost = runner.accept(ROOT, self.wt, run=run)
        self.assertEqual((len(calls), out.returncode, report, round(cost, 2)), (2, 0, None, 0.5))
        self.assertEqual(calls[0][-4:], ["accept", self.wt, "--step", "1"])

    def test_accept_reads_last_report(self):
        folder = os.path.join(self.wt, "route", "acceptance")
        os.makedirs(folder)
        for name, text in (("1.md", "старый"), ("2.md", "новый")):
            with open(os.path.join(folder, name), "w") as handle:
                handle.write(text)
        self.assertEqual(runner.accept(ROOT, self.wt, run=lambda a, c: done())[1], "новый")

    def test_accept_takes_second_report_of_the_same_minute(self):
        """Ревью 14.12: «-2.md» по строке раньше «.md» — бралась не последняя приёмка."""
        folder = os.path.join(self.wt, "route", "acceptance")
        os.makedirs(folder)
        for name, text in (("2026-12-14-0509.md", "раньше"), ("2026-12-14-0510.md", "первая"),
                           ("2026-12-14-0510-2.md", "вторая"), ("2026-12-14-0510-3.md", "третья")):
            with open(os.path.join(folder, name), "w") as handle:
                handle.write(text)
        self.assertEqual(runner.accept(ROOT, self.wt, run=lambda a, c: done())[1], "третья")
        self.assertLess(runner.report_order("2026-12-14-0510-9.md"), runner.report_order("2026-12-14-0510-10.md"))

    def test_alarms_unreadable_output_is_none(self):
        self.assertEqual(runner.alarms(ROOT, self.wt, "b", run=lambda a, c: done(0, "не json")), (None, "не json"))
        self.assertEqual(runner.alarms(ROOT, self.wt, "b", run=lambda a, c: done(0, ""))[0], [])

    def test_prepare_strict_stops_on_failed_worktree(self):
        wt = os.path.join(self.wt, "copy")
        with self.assertRaises(RuntimeError):
            runner.prepare(ROOT, wt, "b", "x", "r", "w", run=lambda a, c: subprocess.CompletedProcess([], 1, "", "нет"))
        os.makedirs(wt)  # не strict: копия уже есть или не создалась — файлы маршрута пишутся всё равно
        runner.prepare(ROOT, wt, "b", "x", "маршрут", "слова\n", run=lambda a, c: done(1), strict=False)
        with open(os.path.join(wt, "route", "words.md")) as handle:
            self.assertEqual(handle.read(), "слова\n")

    def test_money(self):
        self.assertEqual((runner.money("Стоило $1.25."), runner.money(None)), (1.25, 0.0))

    def test_runners_do_not_repeat_shared_code(self):
        """Вынесенное не пишется заново в night.py и v1.py: вызов holdout.py, разбор «Стоило $», текст строителя."""
        for name in ("night.py", "v1.py"):
            with open(os.path.join(ROOT, "tools", name)) as handle:
                text = handle.read()
            for piece in ('"holdout.py"', "Стоило \\$", "Ты строитель в репозитории", "| 1 | {words} |",
                          '"alarms.py"'):
                self.assertNotIn(piece, text, f"{name}: {piece}")


if __name__ == "__main__":
    unittest.main()
