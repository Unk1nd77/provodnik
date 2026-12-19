"""В6 «наблюдатель»: observe.py на подставных прогонах и журнале оград — предложения с доводами, устав не тронут."""
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
import fences  # noqa: E402
import observe  # noqa: E402

CHARTER = {"night": {"cap": {"window_points": 50, "stop_at_percent": 85, "rounds": 3, "builder_usd": 3}}}


def run(n, usd=0.7, low=0.46, high=0.99, rounds=1, verdict="принять", **extra):
    row = {"id": f"2026-12-14-{n}", "task": f"задача {n}", "date": f"2026-12-14T0{n}:00", "verdict": verdict,
           "rounds": [{"verdict": "вернуть"}] * (rounds - 1) + [{"verdict": verdict}], "alarms": [], "usd": usd}
    if low is not None:
        row["forecast"] = {"low": low, "high": high, "named": row["date"]}
    row.update(extra)
    return row


def where(found):
    return [w for w, _, _ in found]


def texts(found):
    return " | ".join(what for _, what, _ in found)


class ProposeTest(unittest.TestCase):

    def test_clean_nights_give_nothing(self):
        self.assertEqual(observe.propose([run(1), run(2), run(3, usd=0.5)], [], CHARTER), [])

    def test_fork_too_low(self):
        found = observe.propose([run(1, usd=1.2), run(2), run(3, usd=1.9), run(4)], [], CHARTER)
        self.assertEqual(found, [("вилка (price.py spread)", "вилка занижена: 2 из 4 выше — поднять верх хотя бы "
                                  "до $1.90 или брать вилку по ночам, а не по В1",
                                  "2026-12-14-1 $1.20, 2026-12-14-3 $1.90")])

    def test_one_of_four_above_is_not_a_reason(self):
        self.assertEqual(observe.propose([run(1, usd=1.2), run(2), run(3), run(4)], [], CHARTER), [])

    def test_fork_too_high(self):
        found = observe.propose([run(1, usd=0.2), run(2, usd=0.3)], [], CHARTER)
        self.assertEqual(texts(found), "вилка завышена: 2 из 2 ниже — опустить низ до $0.20")

    def test_unnamed_fork(self):
        found = observe.propose([run(1, low=None), run(2)], [], CHARTER)
        self.assertEqual(texts(found), "вилка не названа до работы у 1 из 2 прогонов — Ц2 их не считает")
        self.assertEqual(found[0][2], "2026-12-14-1")

    def test_last_round_and_rejected(self):
        found = observe.propose([run(1, rounds=3), run(2), run(3, rounds=3, verdict="вернуть", stop="круги кончились")],
                                [], CHARTER)
        self.assertEqual(where(found), ["factory.json → night.cap.rounds / очередь", "очередь"])
        self.assertIn("до последнего круга (3) дошли 2 из 3", texts(found))
        self.assertEqual(found[1][2], "2026-12-14-3 (вернуть: круги кончились)")

    def test_rounds_without_charter_are_not_judged(self):
        self.assertEqual(observe.propose([run(1, rounds=3)], [], {}), [])

    def test_cap_signal_audit_and_repeat(self):
        rows = [run(1, verdict="потолок", usd=None, stop="ночь заняла 60 пунктов"),
                run(2, alarms=[{"kind": "проглоченная ошибка"}]), run(3, audit="брак: тест пустой"),
                dict(run(4), task="задача 2")]
        found = observe.propose(rows, [], CHARTER)
        self.assertEqual(where(found), ["очередь", "factory.json → night.cap", "factory.json → night.signals",
                                        "factory.json → night.acceptance", "очередь", "очередь"])
        self.assertIn("сигнал «проглоченная ошибка» в настоящих прогонах: 1", texts(found))
        self.assertIn("аудит нашёл брак в 1 из 1", texts(found))
        self.assertIn("задача шла 2 раза", texts(found))
        self.assertIn("потолок окна остановил 1 из 3", texts(found))  # повтор — не прогон
        self.assertEqual(found[-1][2], "2026-12-14-2, 2026-12-14-4")

    def test_repeat_after_cap_is_not_a_repeat(self):
        rows = [run(1, verdict="потолок", usd=None), dict(run(2), task="задача 1")]
        self.assertNotIn("задача шла", texts(observe.propose(rows, [], CHARTER)))

    def test_accepted_with_defect_proposes_a_test_check_before_accept(self):
        rows = [run(1, audit="брак: тест зелёный при сломанном коде"), run(2, audit="чисто"),
                run(3, verdict="вернуть", audit="брак")]
        found = observe.propose(rows, [], CHARTER)
        acceptance = [f for f in found if f[0] == "factory.json → night.acceptance"]
        self.assertEqual(len(acceptance), 1)
        self.assertTrue(acceptance[0][1].startswith("приёмщик принял, а аудит нашёл брак: 1 из 2 принятых с аудитом"))
        self.assertIn("падать на базе", acceptance[0][1])
        self.assertEqual(acceptance[0][2], "2026-12-14-1")
        self.assertFalse([f for f in observe.propose([run(1, audit="брак", verdict="вернуть")], [], CHARTER)
                          if f[0] == "factory.json → night.acceptance"])

    def test_probes_are_not_runs(self):
        rows = [run(1), dict(run(2, verdict="сигнал", alarms=[{"kind": "x"}]), id="2026-12-13-plant-test"),
                dict(run(3, verdict="потолок"), planted=True)]
        self.assertEqual(observe.propose(rows, [], CHARTER), [])

    def test_fences_unused_often_and_other(self):
        journal = [{"rule": "docker", "decision": "ask"}] * observe.OFTEN + [{"rule": "прочее", "decision": "deny"},
                                                                             {"rule": "—", "decision": "pass"}]
        found = observe.propose([run(1)], journal, CHARTER)
        self.assertEqual(where(found), ["factory.json → fences"] * 2 + ["scripts/hooks/fences.py → RULES"])
        self.assertIn(f"правил не сработало ни разу: {len(fences.RULES) - 1} из {len(fences.RULES)} за 22 решений "
                      "журнала и 1 прогон", texts(found))
        self.assertNotIn("docker", found[0][2].split(", "))
        self.assertIn(f"правило «docker» дало ask {observe.OFTEN} раз", texts(found))
        self.assertIn("решений без имени правила («прочее»): 1", texts(found))

    def test_last_row_per_id_wins(self):
        rows = observe.last_per_id([run(1, verdict="вернуть"), run(1), "мусор", {"no": "id"}])
        self.assertEqual([(r["id"], r["verdict"]) for r in rows], [("2026-12-14-1", "принять")])


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha1(handle.read()).hexdigest()


class MainTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rows = os.path.join(self.tmp.name, "rows.jsonl")
        self.fences = os.path.join(self.tmp.name, "fences.jsonl")
        self.out = os.path.join(self.tmp.name, "runs")
        os.makedirs(self.out)
        with open(self.rows, "w") as handle:
            handle.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in
                                 [run(1, usd=1.5), run(2, usd=1.4)]))
        with open(self.fences, "w") as handle:
            handle.write("")

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, *argv):
        from unittest import mock
        out = io.StringIO()
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(observe, "OUT", self.out).start()  # настоящий docs/runs не трогаем (Починка, fbaa7ae)
        with contextlib.redirect_stdout(out):
            code = observe.main(list(argv))
        return code, out.getvalue()

    def test_print_does_not_write_and_charter_is_untouched(self):
        charter = os.path.join(ROOT, "factory.json")
        before = digest(charter)
        code, out = self.call("--rows", self.rows, "--fences", self.fences, "--date", "2000-01-01", "--print")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# Наблюдатель 2000-01-01: предложения к уставу и очереди\n"))
        self.assertIn("1. **вилка (price.py spread)** — вилка занижена: 2 из 2 выше", out)
        self.assertIn("Принимает человек", out)
        self.assertEqual(os.listdir(self.out), [])
        self.assertEqual(digest(charter), before)

    def test_writes_the_dated_file(self):
        target = os.path.join(self.out, "observer-2000-01-02.md")
        code, out = self.call("--rows", self.rows, "--fences", self.fences, "--date", "2000-01-02")
        self.assertEqual(code, 0)
        self.assertTrue(out.rstrip().endswith(f"Записано: {target}"))
        with open(target) as handle:
            self.assertIn("вилка занижена", handle.read())

    def test_tag_names_the_file(self):
        target = os.path.join(self.out, "observer-2000-01-03-after-6.md")
        code, out = self.call("--rows", self.rows, "--fences", self.fences, "--date", "2000-01-03", "--tag", "after-6")
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(target))

    def test_nothing_to_propose_says_so(self):
        with open(self.rows, "w") as handle:
            handle.write(json.dumps(run(1)) + "\n")
        code, out = self.call("--rows", self.rows, "--fences", self.fences, "--print")
        self.assertIn("Предложений нет", out)

    def test_default_folder_is_docs_runs_of_the_shell(self):
        self.assertEqual(observe.OUT, os.path.join(ROOT, "docs", "runs"))

    def test_bad_input(self):
        self.assertEqual(self.call("--rows")[0], 2)
        self.assertEqual(self.call("--what", "x")[0], 2)
        self.assertEqual(self.call("--rows", os.path.join(self.tmp.name, "нет.jsonl"), "--print")[0], 2)
        with open(self.rows, "a") as handle:
            handle.write("не json\n")
        code, out = self.call("--rows", self.rows, "--print")
        self.assertEqual((code, out.startswith("Не сделано: ") and ":3: не JSON" in out), (2, True))
        self.assertEqual(self.call("--help")[0], 0)
        code, out = self.call("--rows", self.rows, "--tag", "../x")
        self.assertEqual((code, out.strip()), (2, "Не сделано: --tag — буквы, цифры и «-», а не ../x"))
        code, out = self.call("--rows", self.rows, "--date", "../../x")
        self.assertEqual((code, out.strip()), (2, "Не сделано: --date ждёт ГГГГ-ММ-ДД, а не ../../x"))


class FetchTest(unittest.TestCase):
    """--fetch: сбой git fetch не валит наблюдателя, а попадает в отчёт строкой."""
    setUp = MainTest.setUp
    tearDown = MainTest.tearDown
    call = MainTest.call

    def fetch_with(self, side_effect=None, result=None):
        from unittest import mock
        patch = mock.patch.object(observe.subprocess, "run", side_effect=side_effect, return_value=result)
        fake = patch.start()
        self.addCleanup(patch.stop)
        code, out = self.call("--rows", self.rows, "--fences", self.fences, "--print", "--fetch")
        return code, out, fake

    def fetch_via_branches(self, side_effect=None, result=None):
        from unittest import mock
        patch = mock.patch.object(observe.subprocess, "run", side_effect=side_effect, return_value=result)
        fake = patch.start()
        self.addCleanup(patch.stop)
        rows = mock.patch.object(observe, "branch_rows", return_value=observe.last_per_id(observe.read_jsonl(self.rows)))
        rows.start()
        self.addCleanup(rows.stop)
        code, out = self.call("--fences", self.fences, "--print", "--fetch")
        return code, out, fake

    def test_timeout_is_a_line_in_the_report_and_code_zero(self):
        import subprocess
        code, out, fake = self.fetch_via_branches(side_effect=subprocess.TimeoutExpired(["git", "fetch"], 60))
        self.assertEqual(code, 0)
        self.assertIn("ветки не обновлены: git fetch не уложился в 60 с", out)
        self.assertIn("вилка занижена", out)  # разбор пошёл по тому, что есть
        args, kwargs = fake.call_args
        self.assertEqual(args[0], ["git", "fetch", "origin", "+refs/heads/night/*:refs/remotes/origin/night/*"])
        self.assertEqual(kwargs["timeout"], 60)
        self.assertEqual(kwargs["env"]["GIT_TERMINAL_PROMPT"], "0")

    def test_failed_fetch_names_the_reason(self):
        from types import SimpleNamespace
        code, out, _ = self.fetch_via_branches(result=SimpleNamespace(returncode=128, stderr="fatal: нет доступа\n"))
        self.assertEqual(code, 0)
        self.assertIn("ветки не обновлены: fatal: нет доступа", out)

    def test_fetch_error_without_stderr_names_the_code(self):
        from types import SimpleNamespace
        from unittest import mock
        with mock.patch.object(observe.subprocess, "run", return_value=SimpleNamespace(returncode=5, stderr="")):
            self.assertEqual(observe.fetch_branches(), "git fetch вернул код 5")

    def test_fetch_oserror_is_a_reason(self):
        from unittest import mock
        with mock.patch.object(observe.subprocess, "run", side_effect=OSError("нет git")):
            self.assertEqual(observe.fetch_branches(), "git fetch не запустился (нет git)")

    def test_rows_file_means_no_fetch(self):
        code, out, fake = self.fetch_with(result=None)
        self.assertEqual(code, 0)
        fake.assert_not_called()
        self.assertNotIn("ветки не обновлены", out)

    def test_fetch_runs_before_branch_rows(self):
        from unittest import mock
        order = []
        with mock.patch.object(observe, "fetch_branches", side_effect=lambda: order.append("fetch") or "сеть"), \
                mock.patch.object(observe, "branch_rows", side_effect=lambda: order.append("rows") or []):
            code, out = self.call("--fences", self.fences, "--print", "--fetch")
        self.assertEqual((code, order), (0, ["fetch", "rows"]))
        self.assertIn("ветки не обновлены: сеть", out)

    def test_branch_rows_survives_git_timeout(self):
        import subprocess
        from unittest import mock
        import tempfile
        with tempfile.TemporaryDirectory() as empty, \
                mock.patch.object(observe.subprocess, "run", side_effect=subprocess.TimeoutExpired(["git"], 30)):
            self.assertEqual(observe.branch_rows(root=empty), [])

    def test_good_fetch_adds_no_line(self):
        from types import SimpleNamespace
        code, out, _ = self.fetch_via_branches(result=SimpleNamespace(returncode=0, stderr=""))
        self.assertEqual(code, 0)
        self.assertNotIn("ветки не обновлены", out)


if __name__ == "__main__":
    unittest.main()
