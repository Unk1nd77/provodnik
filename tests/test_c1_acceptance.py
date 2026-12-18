"""Тест приёмки В4 (ROADMAP) через настоящую строку ночи: подложенная находка возвращает класс на контроль.

Строку пишет сам tools/night.py (теневой аудит, 0a3ea8c и 20f05f4) на ветку своей ночи, читает
scripts/autonomy.py из своих источников по умолчанию: v1-results.jsonl и ночи с веток night/* (до слияния
строка ночи есть только на её ветке). Ночь — на подменах из tests/test_night.py (строитель, приёмка
и аудитор без модели), поэтому и формат строки, и ветка — те, что ночь пишет на самом деле.
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import autonomy  # noqa: E402
import test_night  # noqa: E402

REVIEW = "Проверил scripts/a.py:3 и tests/test_a.py — находок нет.\nИТОГ: чисто"


class NightFindingTest(unittest.TestCase):
    def setUp(self):
        # ночь на подменах test_night: экземпляр его теста как приспособление, без его тестов в этом файле
        self.night = test_night.NightTest("test_returned_night_is_not_audited")
        self.night.setUp()
        self.addCleanup(self.night.doCleanups)
        self.addCleanup(self.night.tearDown)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.v1 = os.path.join(self.tmp.name, "v1-results.jsonl")
        with open(self.v1, "w", encoding="utf-8") as f:
            for n in range(1, 60):  # класс на выборочном контроле: 59 принятых подряд, у каждого аудит с разбором
                f.write(json.dumps({"n": n, "date": f"2026-12-01T{n // 60:02d}:{n % 60:02d}", "verdict": "принять",
                                    "audit": "чисто", "audit_text": REVIEW}, ensure_ascii=False) + "\n")
        for name, value in (("RESULTS", self.v1), ("ROOT", self.night.repo)):
            patcher = mock.patch.object(autonomy, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_night(self, answer, day, audit_gate=True):
        self.night.windows, self.night.verdicts = [20], [True]
        self.night.audit_answer = answer
        return self.night.ledger_row(test_night.night.night(today=day, audit_gate=audit_gate))

    def report(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(autonomy.main(["report"]), 0)
        return out.getvalue()

    def test_planted_finding_in_a_night_returns_the_class_to_full_control(self):
        self.assertIn("контроль выборочный", self.report())
        # проба без ворот (--no-audit-gate): брак остаётся «принять» и возвращает класс на полный контроль
        row = self.run_night(("брак", "scripts/a.py:7 граница <= вместо <.\nИТОГ: брак", 0.9), "2026-12-14",
                             audit_gate=False)
        self.assertEqual((row["verdict"], row["audit"]), ("принять", "брак"))
        st = autonomy.state(autonomy.default_records())
        self.assertEqual((st["mode"], st["streak"], st["findings"]), (autonomy.FULL, 0, 1))
        line = self.report()
        self.assertIn("контроль полный", line)
        self.assertIn(f"на полный вернула находка: ночь {row['id']}", line)

    def test_clean_night_with_review_adds_to_the_series(self):
        row = self.run_night(("чисто", REVIEW, 0.5), "2026-12-14")
        self.assertEqual(row["audit"], "чисто")
        st = autonomy.state(autonomy.default_records())
        self.assertEqual((st["streak"], st["recorded"], st["mode"]), (60, 60, autonomy.SAMPLE))

    def test_clean_night_without_review_does_not_count(self):
        row = self.run_night(("чисто", "Понял, учту.\nИТОГ: чисто", 0.5), "2026-12-14")
        st = autonomy.state(autonomy.default_records())
        self.assertEqual((st["streak"], st["recorded"], st["thin"]), (59, 60, 1))
        self.assertEqual(row["audit"], "чисто")


if __name__ == "__main__":
    unittest.main()
