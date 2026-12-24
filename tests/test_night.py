"""Ночной прогон tools/night.py (веха В2): очередь, потолок по окну подписки, стоп по сигналу, отчёт на ветке.

Строитель, сценарист и приёмщик подменены: тест проверяет решения прогонщика, а не модели."""
import contextlib
import gc
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import night  # noqa: E402

GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
QUEUE = "# Очередь\n\n- [x] сделанная\n- [ ] первая задача\n  с продолжением\n- [ ] вторая задача\n"


def stream(five, seven=10):
    rows = [{"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {
                "five_hour": {"utilization": five / 100}, "seven_day": {"utilization": seven / 100}}}},
            {"type": "result", "result": "сделал", "is_error": False, "total_cost_usd": 0.5}]
    return "\n".join(json.dumps(r) for r in rows)


class NightTest(unittest.TestCase):
    def setUp(self):
        # коммит отчёта делает сам прогонщик: имя автора не должно зависеть от машины (в CI его нет)
        identity = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, identity)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.repo = os.path.join(base, "repo")
        os.makedirs(os.path.join(self.repo, "docs", "runs"))
        with open(os.path.join(self.repo, night.QUEUE), "w") as handle:
            handle.write(QUEUE)
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "очередь")
        for name, value in (("ROOT", self.repo), ("WORK", os.path.join(base, "work"))):
            patcher = mock.patch.object(night, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.windows = []  # занятость окна после каждого вызова строителя
        self.verdicts = []  # вердикты приёмки по кругам
        self.found = []     # сигналы alarms по кругам
        self.calls = 0
        self.real_alarms = night.alarms
        self.real_audit = night.audit
        self.real_fences = night.fences_on
        self.real_probe = night.probe
        self.start = []     # занятость окна по замеру до строителя
        self.audits = []    # вызовы теневого аудитора: (wt, base)
        self.audit_answer = ("чисто", "Проверил scripts/a.py:3 и tests/test_a.py — находок нет.\nИТОГ: чисто", 0.0)
        for name, fake in (("builder", self.fake_builder), ("scenarios", lambda wt: (True, "Сценариев: 5")),
                           ("accept", self.fake_accept), ("audit", self.fake_audit),
                           ("fences_on", lambda home=None: ""),
                           ("probe", lambda wt: {"five_hour": self.start.pop(0)} if self.start else {}), ("alarms", lambda wt, base: self.found.pop(0) if self.found else [])):
            patcher = mock.patch.object(night, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, where, *args):
        return subprocess.run(GIT + ["-C", where, *args], check=True, capture_output=True, text=True).stdout

    def fake_builder(self, prompt, wt):
        self.calls += 1
        out = stream(self.windows.pop(0)) if self.windows else ""
        return night.result_of(out), night.window(out)

    def fake_audit(self, wt, base):
        self.audits.append((wt, base))
        return self.audit_answer

    def fake_accept(self, wt):
        verdict = self.verdicts.pop(0)
        return verdict, f"Полный отчёт\n=== ДЛЯ СТРОИТЕЛЯ ===\nВердикт: x\nПройдено: {5 if verdict else 3} из 5\n", 0.25

    def branch_file(self, log, path):
        return self.git(self.repo, "show", f"{log['branch']}:{path}")

    def test_route_template_keeps_law_5(self):
        """Как в В1: у последнего шага учебного маршрута — «аудит+приёмка» (закон 5)."""
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import rules  # noqa: E402
        route = night.route_text("x", "правка")
        self.assertEqual([p for p in rules.check_drift(self.repo, route) if "закон 5" in p], [])

    def test_queue_reads_items_and_continuations(self):
        items = night.read_queue(os.path.join(self.repo, night.QUEUE))
        self.assertEqual([(i["done"], i["text"]) for i in items],
                         [(True, "сделанная"), (False, "первая задача с продолжением"), (False, "вторая задача")])

    def test_indented_text_after_a_gap_is_not_a_continuation(self):
        path = os.path.join(self.repo, "q.md")
        with open(path, "w") as handle:
            handle.write("- [ ] задача\n\n  пример кода в описании очереди\n")
        self.assertEqual([i["text"] for i in night.read_queue(path)], ["задача"])

    def test_window_from_stream(self):
        self.assertEqual(night.window(stream(59, 37)), {"five_hour": 59.0, "seven_day": 37.0})
        self.assertEqual(night.window("не json\n{}"), {})

    def test_accepted_night_commits_report_ledger_and_tick_on_its_branch(self):
        self.windows, self.verdicts = [20, 30], [False, True]
        log = night.night(today="2026-12-14")
        self.assertEqual(log["verdict"], "принять")
        self.assertEqual(log["id"], "2026-12-14-2")
        self.assertEqual([r["verdict"] for r in log["rounds"]], ["вернуть", "принять"])
        queue = self.branch_file(log, night.QUEUE)
        self.assertIn("- [x] первая задача", queue)
        self.assertIn("с продолжением — принять, отчёт", queue)
        self.assertIn("- [ ] вторая задача", queue)
        self.assertIn("Итог: **принять**", self.branch_file(log, "docs/runs/night/2026-12-14-2.md"))
        row = json.loads(self.branch_file(log, night.LEDGER).splitlines()[-1])
        self.assertEqual(row["window"]["five_hour"], 30.0)
        with open(os.path.join(self.repo, night.QUEUE)) as handle:
            self.assertEqual(handle.read(), QUEUE)  # в main ничего не пошло

    def test_failed_report_commit_is_an_error(self):
        self.windows, self.verdicts = [20], [True]
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_NAME": "", "GIT_COMMITTER_NAME": ""}):
            log = night.night()
        self.assertIn("коммит отчёта не сделан", log.get("error", ""))

    def test_night_stops_when_it_used_its_share_of_the_window(self):
        self.windows, self.verdicts = [10, 40], [False, False, False]
        log = night.night(cap=25)
        self.assertEqual(log["verdict"], "потолок")
        self.assertIn("30", log["stop"])
        self.assertEqual(self.calls, 2)

    def test_low_cap_stops_before_acceptance_of_the_first_round(self):
        """Замер до строителя даёт точку отсчёта: потолок виден уже после первого круга."""
        self.start, self.windows, self.verdicts = [10], [14], [True]
        log = night.night(cap=1)
        self.assertEqual(log["verdict"], "потолок")
        self.assertIn("4.0 пунктов", log["stop"])
        self.assertEqual(self.verdicts, [True])  # приёмка не вызывалась
        self.assertIn("Остановка: ночь заняла", self.branch_file(log, f"docs/runs/night/{log['id']}.md"))

    def test_planted_swallowed_error_is_caught_by_real_alarms(self):
        """--plant: подложенный except: pass ловит настоящий scripts/alarms.py, ночь — «сигнал»."""
        patcher = mock.patch.object(night, "alarms", self.real_alarms)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.windows = [10]
        log = night.night(planted=True)
        self.assertEqual(log["verdict"], "сигнал", log)
        self.assertIn(night.PLANT, log["stop"])

    def test_night_does_not_start_a_call_when_window_is_nearly_full(self):
        self.windows, self.verdicts = [90], [False, False, False]
        log = night.night(stop_at=85)
        self.assertEqual(log["verdict"], "потолок")
        self.assertEqual(self.calls, 1)

    def test_alarm_stops_without_acceptance(self):
        self.windows = [10]
        self.found = [[{"kind": "проглоченная ошибка", "file": "scripts/a.py", "line": 7, "text": "except: pass"}]]
        log = night.night()
        self.assertEqual(log["verdict"], "сигнал")
        self.assertIn("scripts/a.py:7", log["stop"])
        self.assertEqual(log["rounds"], [])

    def test_three_returns_end_as_returned(self):
        self.windows, self.verdicts = [10, 12, 14], [False, False, False]
        self.assertEqual(night.night()["verdict"], "вернуть")
        self.assertEqual(self.calls, 3)

    def test_task_from_issue_does_not_touch_queue(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(task="Почини CI на main: ссылка", label="issue-7", today="2026-12-14")
        self.assertEqual((log["verdict"], log["branch"]), ("принять", "night/2026-12-14-issue-7"))
        self.assertEqual(self.branch_file(log, night.QUEUE), QUEUE)
        self.assertIn("Почини CI", self.branch_file(log, "docs/runs/night/2026-12-14-issue-7.md"))

    def test_next_night_takes_the_next_task_before_the_branch_is_merged(self):
        """Галочка живёт на ветке ночи, main её не видит: вторая ночь подряд не берёт ту же задачу."""
        self.windows, self.verdicts = [20, 22], [True, True]
        first = night.night(today="2026-12-14")
        second = night.night(today="2026-12-15")
        self.assertEqual(first["task"], "первая задача с продолжением")
        self.assertEqual(second["task"], "вторая задача")

    def test_pushed_night_branch_counts_too(self):
        """В облаке ветки прошлых ночей приходят как origin/night/*."""
        self.windows, self.verdicts = [20, 21, 22], [False, False, False]
        first = night.night(today="2026-12-14")
        self.assertEqual(first["verdict"], "вернуть")
        self.git(self.repo, "update-ref", "refs/remotes/origin/" + first["branch"], first["branch"])
        self.git(self.repo, "update-ref", "-d", "refs/heads/" + first["branch"])  # своей ветки нет, только origin
        self.assertIn("первая задача с продолжением", night.taken(self.repo))

    def single_branch_clone(self):
        """Как в облаке: удалённый репозиторий с ветками ночей, а клон — одна ветка main, неглубокий."""
        base = os.path.dirname(self.repo)
        remote, clone = os.path.join(base, "remote.git"), os.path.join(base, "clone")
        subprocess.run(GIT + ["clone", "-q", "--bare", self.repo, remote], check=True, capture_output=True)
        subprocess.run(GIT + ["clone", "-q", "--single-branch", "-b", "main", "--depth", "1", "file://" + remote,
                              clone], check=True, capture_output=True)
        return clone

    def test_cloud_clone_without_night_branches_still_skips_taken_task(self):
        """Ночь 2026-12-14-6 в облаке взяла задачу ночи 2026-12-13-6: в клоне не было веток night/*."""
        self.windows, self.verdicts = [20, 21], [True, True]
        first = night.night(today="2026-12-13")
        clone = self.single_branch_clone()
        self.assertEqual(self.git(clone, "for-each-ref", "refs/remotes/origin/night/"), "")  # воспроизведено
        with mock.patch.object(night, "ROOT", clone):
            second = night.night(today="2026-12-14")
        self.assertNotEqual(second["task"], first["task"])
        self.assertEqual(second["task"], "вторая задача")
        self.assertEqual(self.git(clone, "rev-parse", "--is-shallow-repository").strip(), "true")

    def test_night_refuses_to_pick_when_past_nights_cannot_be_fetched(self):
        self.git(self.repo, "remote", "add", "origin", os.path.join(os.path.dirname(self.repo), "нет такого"))
        log = night.night(today="2026-12-14")
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn("ветки прошлых ночей не забраны", log["error"])
        self.assertEqual(self.calls, 0)

    def test_hung_fetch_is_a_failed_night_not_a_traceback(self):
        """Ревью 14.12: fetch не ловил TimeoutExpired."""
        self.git(self.repo, "remote", "add", "origin", "https://example.invalid/r.git")
        real = night.sh

        def sh(args, cwd, timeout=3600, env=None):
            if args[:2] == ["git", "fetch"]:
                raise subprocess.TimeoutExpired(args, timeout)
            return real(args, cwd, timeout, env)
        with mock.patch.object(night, "sh", sh):
            log = night.night(today="2026-12-14")
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn("не ответил", log["error"])
        self.assertEqual(self.calls, 0)

    def test_tasks_n_takes_several_queue_tasks_each_with_own_branch(self):
        """--tasks N: задачи очереди подряд, у каждой своя ветка, отчёт и строка; очередь кончилась — стоп."""
        self.windows, self.verdicts = [20, 21], [True, True]
        logs = night.nights(3, today="2026-12-14")
        self.assertEqual([l["verdict"] for l in logs], ["принять", "принять", "очередь пуста"])
        self.assertEqual([l["task"] for l in logs[:2]], ["первая задача с продолжением", "вторая задача"])
        self.assertEqual(len({l["branch"] for l in logs[:2]}), 2)
        for log in logs[:2]:
            self.assertEqual(self.ledger_row(log)["id"], log["id"])
        self.assertEqual(len(self.audits), 2)

    def test_tasks_n_shares_one_window_cap(self):
        """Потолок общий: вторая задача считает окно от начала первой, а не от своего начала."""
        self.start, self.windows, self.verdicts = [10], [14, 16], [True, True]
        logs = night.nights(3, cap=5, today="2026-12-14")
        self.assertEqual([l["verdict"] for l in logs], ["принять", "потолок"])
        self.assertIn("6.0 пунктов окна (потолок 5)", logs[1]["stop"])
        self.assertEqual(logs[1]["start"], 10)

    def test_tasks_n_does_not_start_past_the_cap(self):
        self.windows, self.verdicts = [20], [True]
        answers = iter(["", "", "", "окно подписки занято на 86 % (предел 85 %)"])
        with mock.patch.object(night, "over", lambda *a: next(answers)):
            logs = night.nights(2, today="2026-12-14")
        self.assertEqual([l["verdict"] for l in logs], ["принять", "потолок"])
        self.assertNotIn("id", logs[1])  # вторая задача не начата: ни ветки, ни строки
        self.assertIn("не начата", logs[1]["stop"])

    def test_dollar_cap_stops_the_night_with_the_reason_in_the_report(self):
        """--cap-usd (пилот Ц5, вывод 6): круг — $0.50 строителю и $0.25 приёмке; потолок $1 — стоп до второй приёмки."""
        self.windows, self.verdicts = [20, 21, 22], [False, False, False]
        log = night.night(cap_usd=1.0, today="2026-12-14")
        self.assertEqual((log["verdict"], self.calls), ("потолок", 2))
        self.assertEqual(log["stop"], "расход запуска $1.25 достиг потолка $1.00 (--cap-usd)")
        self.assertEqual((log["usd"], log["cap_usd"]), (1.25, 1.0))
        report = self.branch_file(log, "docs/runs/night/2026-12-14-2.md")
        self.assertIn("Итог: **потолок**", report)
        self.assertIn("Остановка: расход запуска $1.25 достиг потолка $1.00 (--cap-usd)", report)

    def test_dollar_cap_does_not_touch_a_night_below_it(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(cap_usd=0.76)
        self.assertEqual((log["verdict"], log["usd"], log.get("stop")), ("принять", 0.75, None))

    def test_dollar_cap_is_shared_by_the_tasks_of_one_run(self):
        """Расход задач запуска складывается: вторая задача начинает с $0.75 первой и упирается в потолок $0.80."""
        self.start, self.windows, self.verdicts = [10], [11, 12], [True, True]
        logs = night.nights(3, cap_usd=0.8, today="2026-12-14")
        self.assertEqual([l["verdict"] for l in logs], ["принять", "потолок"])
        self.assertEqual(logs[1]["stop"], "расход запуска $1.25 достиг потолка $0.80 (--cap-usd)")
        self.assertEqual((logs[1]["usd"], self.calls), (0.5, 2))

    def test_dollar_cap_reached_does_not_start_the_next_task(self):
        self.start, self.windows, self.verdicts = [10], [11, 12], [True, True]
        logs = night.nights(3, cap_usd=0.75, audit_gate=False, today="2026-12-14")
        self.assertEqual([l["verdict"] for l in logs], ["принять", "потолок"])
        self.assertNotIn("id", logs[1])  # ни ветки, ни строки журнала
        self.assertIn("следующая задача не начата: расход запуска $0.75 достиг потолка $0.75", logs[1]["stop"])
        self.assertEqual(self.calls, 1)
        self.assertIn("потолок: расход запуска", logs[0].get("audit_skipped", ""))  # и аудит на потолке не начат

    def test_main_cap_usd_wants_a_number_above_zero_code_2_not_a_traceback(self):
        for args in (["abc"], ["0"], ["-1"], ["-0.5"], ["nan"], ["inf"], [], ["--plant"]):
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(night, "night", side_effect=AssertionError("night() не должен вызываться")), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(night.main(["run", "--cap-usd"] + args), 2, args)
            self.assertEqual(err.getvalue().strip(), "--cap-usd ждёт число долларов больше нуля")
            self.assertNotIn("Traceback", out.getvalue() + err.getvalue())

    def test_main_cap_usd_reaches_the_night_and_is_off_by_default(self):
        for args, want in ((["run"], None), (["run", "--cap-usd", "2.5"], 2.5),
                           (["run", "--task", "слова", "--cap-usd", "8"], 8.0)):
            with mock.patch.object(night, "night", return_value={"verdict": "принять"}) as fake, \
                    mock.patch.object(night, "report_line", return_value=[]):
                self.assertEqual(night.main(args), 0)
            self.assertEqual(fake.call_args.kwargs["cap_usd"], want)
        with mock.patch.object(night, "nights", return_value=[{"verdict": "принять", "id": "x"}]) as fake, \
                mock.patch.object(night, "report_line", return_value=[]):
            night.main(["run", "--tasks", "3", "--cap-usd", "8"])
        self.assertEqual(fake.call_args.kwargs["cap_usd"], 8.0)

    def test_main_tasks_option_and_default_one(self):
        self.windows, self.verdicts = [20, 21], [True, True]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = night.main(["run", "--tasks", "2"])
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().count(": принять"), 2)
        with mock.patch.object(night, "nights", side_effect=AssertionError("по умолчанию одна задача")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(night.main(["run"]), 0)  # очередь пуста

    def test_each_task_result_and_push_come_right_after_it(self):
        """Ночь 15.12: облако оборвало фоновую команду через 30 мин — итоги печатались в конце, ветки не ушли.
        Теперь итог и push — сразу после задачи, до начала следующей."""
        remote = os.path.join(os.path.dirname(self.repo), "origin.git")
        subprocess.run(GIT + ["init", "-q", "--bare", remote], check=True, capture_output=True)
        self.git(self.repo, "remote", "add", "origin", remote)
        out, seen = io.StringIO(), []
        real_night = night.night
        def watched(**kw):
            seen.append(out.getvalue())  # что уже напечатано к началу задачи
            return real_night(**kw)
        self.windows, self.verdicts = [20, 21], [True, True]
        with mock.patch.object(night, "fetch_nights", lambda root: ""), mock.patch.object(night, "night", watched), \
                contextlib.redirect_stdout(out):
            night.main(["run", "--tasks", "2", "--push"])
        self.assertNotIn(": принять", seen[0])
        self.assertRegex(seen[1], r"Ночь 2026-\d\d-\d\d-\d+: принять\nВетка night/\S+: запушена")
        pushed = subprocess.run(GIT + ["--git-dir", remote, "for-each-ref", "--format=%(refname)", "refs/heads/night/"],
                                capture_output=True, text=True).stdout.split()
        self.assertEqual(len(pushed), 2)

    def test_failed_push_is_said_and_does_not_stop_the_run(self):
        self.git(self.repo, "remote", "add", "origin", os.path.join(os.path.dirname(self.repo), "нет такого"))
        self.windows, self.verdicts = [20, 21], [True, True]
        out = io.StringIO()
        with mock.patch.object(night, "fetch_nights", lambda root: ""), contextlib.redirect_stdout(out):
            night.main(["run", "--tasks", "2", "--push"])
        self.assertEqual(out.getvalue().count("пуш не прошёл"), 2)
        self.assertEqual(out.getvalue().count(": принять"), 2)

    def test_minutes_stops_starting_new_tasks(self):
        """--minutes N: после N минут от начала запуска новая задача не начинается (облако обрывает на ~30)."""
        clock = iter([0, 0, 13 * 60, 13 * 60, 13 * 60])
        self.windows, self.verdicts = [20, 21], [True, True]
        with mock.patch.object(night.time, "time", lambda: next(clock, 13 * 60)):
            logs = night.nights(3, today="2026-12-14", minutes=12)
        self.assertEqual([l["verdict"] for l in logs], ["принять", "потолок"])
        self.assertIn("прошло 13.0 мин из 12 (--minutes)", logs[1]["stop"])
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            self.assertEqual(night.main(["run", "--tasks", "2", "--minutes", "abc"]), 2)
        self.assertIn("--minutes ждёт число", out.getvalue())

    def test_main_tasks_without_a_number_is_code_2_not_a_traceback(self):
        for args in (["run", "--tasks", "abc"], ["run", "--tasks"], ["run", "--tasks", "0"]):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(night.main(args), 2, args)
            self.assertIn("--tasks ждёт число больше нуля", err.getvalue())
            self.assertNotIn("Traceback", out.getvalue() + err.getvalue())
        self.assertEqual(self.calls, 0)

    def test_main_cap_and_stop_at_without_a_number_is_code_2_not_a_traceback(self):
        for name in ("cap", "stop-at"):
            for args in (["run", "--" + name, "abc"], ["run", "--" + name]):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(night, "night", side_effect=AssertionError("night() не должен вызываться")), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(night.main(args), 2, args)
                self.assertIn(f"--{name} ждёт число", err.getvalue())
                self.assertNotIn("Traceback", out.getvalue() + err.getvalue())

    def test_main_cap_and_stop_at_accept_every_number_float_accepts(self):
        for name, key in (("cap", "cap"), ("stop-at", "stop_at")):
            for text in ("1", "85.5", ".5", "5.", "1e3", "-1"):
                with mock.patch.object(night, "night", return_value={"verdict": "принять"}) as fake, \
                        mock.patch.object(night, "report_line", return_value=[]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(night.main(["run", "--" + name, text]), 0, (name, text))
                self.assertEqual(fake.call_args.kwargs[key], float(text))
        for text in ("nan", "inf"):
            err = io.StringIO()
            with mock.patch.object(night, "night", side_effect=AssertionError), contextlib.redirect_stderr(err):
                self.assertEqual(night.main(["run", "--cap", text]), 2)
            self.assertIn("--cap ждёт число", err.getvalue())

    def test_tasks_n_stops_when_the_window_was_never_measured(self):
        """Ревью 8б: без замера окна у первой задачи общий потолок не держится — вторая не начинается."""
        self.windows, self.verdicts = [], [True, True]
        logs = night.nights(2, today="2026-12-14")
        self.assertIsNone(logs[0].get("start"))
        self.assertEqual(self.calls, 1)  # строитель второй задачи не вызван
        self.assertEqual(logs[1], {"verdict": "потолок", "stop": "потолок: окно не измерено, следующая задача не начата"})

    def test_fetch_nights_never_waits_for_a_password(self):
        """Ревью 2: без ключа git fetch ждал пароль до таймаута 180 с."""
        self.git(self.repo, "remote", "add", "origin", "https://example.invalid/r.git")
        real, seen = night.sh, []

        def sh(args, cwd, timeout=3600, env=None):
            if args[:2] == ["git", "fetch"]:
                seen.append(env)
                return subprocess.CompletedProcess(args, 0, "", "")
            return real(args, cwd, timeout, env)
        with mock.patch.object(night, "sh", sh):
            self.assertEqual(night.fetch_nights(self.repo), "")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0].get("GIT_TERMINAL_PROMPT"), "0")
        self.assertIn("PATH", seen[0])  # окружение дополнено, а не заменено

    def test_task_stopped_by_the_cap_is_taken_again(self):
        self.start, self.windows, self.verdicts = [10], [14], [True]
        self.assertEqual(night.night(cap=1, today="2026-12-14")["verdict"], "потолок")
        self.windows, self.verdicts = [20], [True]
        self.assertEqual(night.night(today="2026-12-15")["task"], "первая задача с продолжением")

    def test_queue_whose_tasks_were_all_taken_is_empty(self):
        self.windows, self.verdicts = [20, 22], [True, True]
        night.night(today="2026-12-14")
        night.night(today="2026-12-15")
        self.assertEqual(night.night(today="2026-12-16"), {"verdict": "очередь пуста"})

    def ledger_row(self, log):
        return json.loads(self.branch_file(log, night.LEDGER).splitlines()[-1])

    def test_fork_is_named_before_work_and_price_reads_it(self):
        """Ц2: вилка в строке ночи — в формате scripts/price.py и названа до начала работы."""
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import price
        self.windows, self.verdicts = [20, 30], [False, True]
        with mock.patch.object(night, "scenarios", lambda wt: (True, "Сценариев: 5. Стоило $0.30.")):
            row = self.ledger_row(night.night(today="2026-12-14"))
        self.assertEqual(row["usd"], 1.8)  # сценарист 0.30 + два круга строителя по 0.50 + две приёмки по 0.25
        self.assertLessEqual(row["forecast"]["named"], row["date"])
        bounds, why = price.fork(row)
        self.assertEqual((bounds, why), (night.FORK, ""))  # прошлых задач нет — вилка по умолчанию
        self.assertEqual(price.check([row])["rows"][0][3], "внутри")

    def test_fork_comes_from_past_tasks_of_the_same_class(self):
        rows = [{"n": i, "date": f"2026-12-13T{i:02d}:00", "usd": 0.4 + i / 100} for i in range(20)]
        with open(os.path.join(self.repo, night.V1_RESULTS), "w") as handle:
            handle.write("\n".join(json.dumps(r) for r in rows) + "\n")
        fork = night.forecast(self.repo, now="2026-12-14T03:00:00")
        self.assertEqual((fork["low"], fork["high"]), (0.4, 0.55))  # 16 самых тесных из 20
        self.assertIn("20 прошлым", fork["source"])
        self.assertEqual(fork["named"], "2026-12-14T03:00:00")

    def test_fork_learns_from_night_branches_and_skips_planted(self):
        """Вилка 14.12 считалась только по В1: строки ночей лежат на ветках, а не в main. Подложенные задачи
        В1 — не цена работы."""
        rows = [{"n": i, "date": f"2026-12-13T{i:02d}:00", "usd": 0.4 + i / 100} for i in range(19)]
        rows.append({"n": 99, "date": "2026-12-13T20:00", "usd": 0.1, "planted": True})
        with open(os.path.join(self.repo, night.V1_RESULTS), "w") as handle:
            handle.write("\n".join(json.dumps(r) for r in rows) + "\n")
        self.assertIn("19 прошлым", night.forecast(self.repo)["source"])
        self.windows, self.verdicts = [20], [True]
        night.night(today="2026-12-14")  # ночь на ветке, $0.75
        fork = night.forecast(self.repo)
        self.assertIn("20 прошлым", fork["source"])
        self.assertEqual(fork["high"], 0.55)  # 0.75 — в хвосте, вне 16 самых тесных

    def test_fork_takes_the_last_run_of_a_rerun_v1_task(self):
        """Ревью 14.12: после перегона В1 вилка взяла бы оба прогона одной задачи; берётся последний."""
        rows = [{"n": i, "date": f"2026-12-13T{i:02d}:00", "usd": 0.4 + i / 100} for i in range(16)]
        rows += [{"n": i, "date": f"2026-12-14T{i:02d}:00", "usd": 2.0} for i in range(4)]  # перегон 0–3
        with open(os.path.join(self.repo, night.V1_RESULTS), "w") as handle:
            handle.write("\n".join(json.dumps(r) for r in rows) + "\n")
        fork = night.forecast(self.repo)
        self.assertIn("16 прошлым", fork["source"])
        self.assertEqual((fork["low"], fork["high"]), (0.44, 2.0))

    def test_report_names_the_fork_and_the_spend(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        text = self.branch_file(log, f"docs/runs/night/{log['id']}.md")
        self.assertIn("Расход $0.75 при вилке $0.50–$3.00, названной до работы", text)

    def test_unchecked_scenarios_are_named_next_to_passed(self):
        """Ночь 14-10: «принять, пройдено: 7 из 11» — остальные 4 были «не проверено», а строка этого не говорила."""
        report = "…\n=== ДЛЯ СТРОИТЕЛЯ ===\nПройдено: 7 из 11\nНе проверено: 4 (нужна подмена кода)\nВердикт: принять\n"
        self.assertEqual(night.tally(report), "Пройдено: 7 из 11, не проверено 4")
        self.assertEqual(night.tally("Пройдено: 5 из 5\nНе проверено: 0\n"), "Пройдено: 5 из 5")
        self.assertEqual(night.tally(""), "")
        log = {"verdict": "принять", "rounds": [{"passed": night.tally(report)}]}
        self.assertEqual(night.score(log), "принять, пройдено: 7 из 11, не проверено 4, кругов 1")

    def test_money_reads_holdout_line(self):
        self.assertEqual(night.money("…записано. Стоило $0.42."), 0.42)
        self.assertEqual(night.money("без строки"), 0.0)

    def test_run_has_link_step_spend_and_score(self):
        """В3: у каждого прогона в отчёте и в журнале — ссылка, шаг, расход и оценка."""
        self.git(self.repo, "remote", "add", "origin", "https://github.com/owner/prov.git")
        self.windows, self.verdicts = [20, 30], [False, True]
        with mock.patch.dict(os.environ, {"NIGHT_RUN_URL": "https://claude.ai/code/session_x"}), \
                mock.patch.object(night, "fetch_nights", lambda root: ""):  # origin выдуманный: забирать нечего
            log = night.night(today="2026-12-14")
        row = self.ledger_row(log)
        self.assertEqual(row["report_url"],
                         f"https://github.com/owner/prov/blob/{log['branch']}/docs/runs/night/{log['id']}.md")
        self.assertEqual(row["run_url"], "https://claude.ai/code/session_x")
        self.assertEqual(row["step"], "теневой аудит")  # после принятия — аудит
        self.assertEqual(row["score"], "принять, пройдено: 5 из 5, кругов 2, аудит: чисто, расход в вилке")
        text = self.branch_file(log, f"docs/runs/night/{log['id']}.md")
        for line in ("Оценка: принять, пройдено: 5 из 5", "Последний шаг: теневой аудит", "Расход: $1.50",
                     "Прогон: https://claude.ai/code/session_x", "Отчёт на GitHub: https://github.com/owner/prov/"):
            self.assertIn(line, text)

    def test_run_url_comes_from_builder_commit_in_the_cloud(self):
        """Ц4: облако не задаёт NIGHT_RUN_URL, но строитель пишет «Claude-Session:» в коммит — ссылка берётся оттуда."""
        def builder(prompt, wt):
            with open(os.path.join(wt, "a.txt"), "w") as handle:
                handle.write("x\n")
            self.git(wt, "add", "a.txt")
            self.git(wt, "commit", "-qm", "правка", "-m", "Claude-Session: https://claude.ai/code/session_01AB")
            return {"total_cost_usd": 0.5}, {"five_hour": 20}
        self.verdicts = [True]
        with mock.patch.object(night, "builder", builder), mock.patch.dict(os.environ, {"NIGHT_RUN_URL": ""}):
            row = self.ledger_row(night.night(today="2026-12-14"))
        self.assertEqual(row["run_url"], "https://claude.ai/code/session_01AB")
        self.assertIn("Прогон: https://claude.ai/code/session_01AB", self.branch_file(row, f"docs/runs/night/{row['id']}.md"))

    def test_accepted_night_gets_shadow_audit_for_c1(self):
        """Ц1: принятая ночь проходит теневой аудит; поле audit и текст — в формате scripts/autonomy.py."""
        self.windows, self.verdicts = [20], [True]
        self.audit_answer = ("брак", "scripts/a.py:7 граница <= вместо <.\nИТОГ: брак", 0.9)
        log = night.night(today="2026-12-14", audit_gate=False)  # проба без ворот: аудит после «принять»
        self.assertEqual(len(self.audits), 1)
        self.assertEqual(self.audits[0][1], log["base"])  # аудитор видит работу от базы ночи
        row = self.ledger_row(log)
        self.assertEqual((row["verdict"], row["audit"], row["step"]), ("принять", "брак", "теневой аудит"))
        self.assertIn("ИТОГ: брак", row["audit_text"])
        self.assertAlmostEqual(row["usd"], 1.65)  # строитель 0.5 + приёмка 0.25 + аудит 0.9
        self.assertIn("Теневой аудит: брак", self.branch_file(log, f"docs/runs/night/{log['id']}.md"))
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import autonomy  # noqa: E402
        self.assertEqual(autonomy.state([row])["findings"], 1)
        clean = dict(row, audit="чисто", audit_text=self.audit_answer[1].replace("брак", "чисто"))
        self.assertEqual(autonomy.state([clean])["streak"], 1)  # с разбором: назван файл кода

    def test_returned_night_is_not_audited(self):
        self.windows, self.verdicts = [20, 21, 22], [False, False, False]
        row = self.ledger_row(night.night(today="2026-12-14"))
        self.assertEqual((self.audits, "audit" in row), ([], False))

    def test_audit_waits_for_the_window_cap(self):
        """Аудит — тоже вызов модели: окно на пределе — не аудируем, пишем почему.
        Проверки окна: до строителя, до приёмки, до аудита — третья говорит «потолок»."""
        self.windows, self.verdicts = [20], [True]
        answers = iter(["", "", "окно подписки занято на 86 % (предел 85 %)"])
        with mock.patch.object(night, "over", lambda *a: next(answers)):
            row = self.ledger_row(night.night(today="2026-12-14", audit_gate=False))
        self.assertEqual(row["verdict"], "принять")
        self.assertEqual(self.audits, [])
        self.assertIn("потолок", row["audit_skipped"])
        self.assertNotIn("audit", row)

    def test_with_gate_no_audit_is_no_accept(self):
        """Решение владельца 18.12: «принять» только при аудите «чисто». Аудит не сделан (потолок) — «потолок»;
        аудитор без ИТОГа — «вернуть»."""
        self.windows, self.verdicts = [20], [True]
        answers = iter(["", "", "окно подписки занято на 86 % (предел 85 %)"])
        with mock.patch.object(night, "over", lambda *a: next(answers)):
            log = night.night(today="2026-12-14")
        self.assertEqual((log["verdict"], self.audits), ("потолок", []))
        self.assertIn("аудит не сделан", log["stop"])
        self.windows, self.verdicts = [20], [True]
        self.audit_answer = ("не ответил", "оборвался", 0.1)
        log = night.night(today="2026-12-15")
        self.assertEqual(log["verdict"], "вернуть")
        self.assertEqual(log["stop"], "аудит без итога: не ответил")

    def test_gate_is_the_default_and_clean_audit_accepts(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        self.assertEqual((log["verdict"], log["audit"], log.get("audit_gate")), ("принять", "чисто", True))

    def test_audit_call_is_capped_and_runs_as_auditor(self):
        seen = {}

        def sh(args, cwd, timeout=3600, env=None):
            seen.update(args=args, env=env)
            return subprocess.CompletedProcess(args, 0, json.dumps({"type": "result", "result": "ок\nИТОГ: чисто",
                                                                    "total_cost_usd": 0.7}), "")
        with mock.patch.object(night, "sh", sh):
            answer = self.real_audit("/w", "abc")
        self.assertEqual(answer, ("чисто", "ок\nИТОГ: чисто", 0.7))
        args = seen["args"]
        self.assertEqual(args[args.index("--max-budget-usd") + 1], night.AUDIT_USD)
        self.assertEqual(args[args.index("--model") + 1], "opus")
        self.assertIn("Вердикта приёмки ты не знаешь", args[2])
        self.assertEqual(seen["env"][night.runner.ROLE_VAR], "теневой аудитор")
        with mock.patch.object(night, "sh", lambda *a, **k: subprocess.CompletedProcess([], 1, "не json", "")):
            self.assertEqual(self.real_audit("/w", "abc")[0], "не ответил")

    def test_service_files_are_named_service_and_unsaved_work_stays_visible(self):
        """Пилот Ц5, вывод 5: craft.json, gates.json, words.md и acceptance*/ — оболочка, а не несохранённая работа."""
        for rel in ("route/craft.json", "route/gates.json", "route/words.md", "route/acceptance/2026-12-24-0101.md",
                    "route/acceptance-prev/2026-12-24-0100.md", "route/factory/hochu/19.md", "posty/19-novyj.md"):
            path = os.path.join(self.repo, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as handle:
                handle.write("x\n")
        with open(os.path.join(self.repo, night.QUEUE), "a") as handle:
            handle.write("правка без коммита\n")
        service, work = night.unsaved(self.repo)
        self.assertEqual(sorted(service), ["route/acceptance-prev/2026-12-24-0100.md", "route/acceptance/2026-12-24-0101.md",
                                           "route/craft.json", "route/gates.json", "route/words.md"])
        self.assertEqual(sorted(work), [night.QUEUE, "posty/19-novyj.md", "route/factory/hochu/19.md"])
        prompts, real_sh = [], night.sh

        def sh(args, cwd, timeout=3600, env=None):
            if args[0] != "claude":
                return real_sh(args, cwd, timeout, env)
            prompts.append(args[2])
            return subprocess.CompletedProcess(args, 0, json.dumps({"type": "result", "result": "ИТОГ: чисто"}), "")
        for charter in ({}, {"auditor": "Ты аудитор постов.", "check": "python3 check.py"}):  # своя ночь и чужая фабрика
            with mock.patch.object(night, "sh", sh), mock.patch.object(night, "FACTORY", charter):
                self.real_audit(self.repo, "HEAD")
            note = prompts[-1].split("Служебные файлы оболочки Проводника")[1]
            head, _, tail = note.partition("Кроме служебных, не закоммичено:")
            for name in night.SERVICE + ("route/acceptance/2026-12-24-0101.md",):
                self.assertIn(f"`{name}`", head)
            self.assertIn("не «несохранённая работа»", head)
            self.assertNotIn("posty/19-novyj.md", head)
            for name in ("posty/19-novyj.md", "route/factory/hochu/19.md", night.QUEUE):
                self.assertIn(f"`{name}`", tail)  # настоящая несохранённая работа названа отдельно
            self.assertIn("работа строителя, она не сохранена", tail)
            self.assertNotIn("route/craft.json", tail)

    def test_service_note_without_unsaved_work_names_none(self):
        self.assertNotIn("Кроме служебных", night.service_note(self.repo))
        self.assertNotIn("Кроме служебных", night.service_note(os.path.join(self.repo, "нет такой папки")))

    def test_acceptor_brief_names_the_same_service_files(self):
        """Приёмщику (holdout.py берёт prompts/acceptor.md и для своей ночи, и для фабрики) названы те же файлы."""
        with open(os.path.join(ROOT, "prompts", "acceptor.md"), encoding="utf-8") as handle:
            rule = [line for line in handle if line.startswith("- Служебные файлы оболочки")]
        self.assertEqual(len(rule), 1)
        for name in night.SERVICE:
            self.assertIn(f"`{name}`", rule[0])
        self.assertIn("не «работа не сохранена»", rule[0])
        self.assertIn("Любой другой незакоммиченный файл — несохранённая работа строителя", rule[0])

    def test_audit_review_survives_an_extra_hook_turn(self):
        """В1: хук вернул аудитора ещё на ход, последним сообщением был ответ хуку — разбор пропал (9 из 15).
        Теперь в audit_text все сообщения аудитора, вердикт — последний «ИТОГ», и autonomy видит разбор."""
        rows = [{"type": "assistant", "message": {"content": [
                    {"type": "text", "text": "Проверил scripts/help.py и tests/test_help.py: границы верны.\nИТОГ: чисто"}]}},
                {"type": "user", "message": {"content": "хук: последний шаг — аудит+приёмка (закон 5)"}},
                {"type": "assistant", "message": {"content": [{"type": "text", "text": "Понял, учту."}]}},
                {"type": "result", "result": "Понял, учту.", "total_cost_usd": 0.8}]
        stream = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)
        with mock.patch.object(night, "sh", lambda *a, **k: subprocess.CompletedProcess([], 0, stream, "")):
            verdict, text, cost = self.real_audit("/w", "abc")
        self.assertEqual((verdict, cost), ("чисто", 0.8))
        self.assertIn("scripts/help.py", text)
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import autonomy  # noqa: E402
        row = {"id": "n", "date": "2026-12-14T05:00:00", "verdict": "принять", "audit": verdict, "audit_text": text}
        self.assertEqual(autonomy.state([row])["streak"], 1)

    def test_planted_night_is_marked_and_not_counted_for_c1(self):
        self.windows, self.verdicts = [20], [True]
        with mock.patch.object(night, "plant", lambda wt: None):  # сигнал «не сработал», приёмка приняла
            row = self.ledger_row(night.night(today="2026-12-14", planted=True))
        self.assertIs(row["planted"], True)
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import autonomy  # noqa: E402
        st = autonomy.state([row])
        self.assertEqual((st["streak"], st["findings"]), (0, 0))
        self.windows, self.verdicts = [21], [True]
        self.assertNotIn("planted", self.ledger_row(night.night(today="2026-12-15")))

    def test_step_shows_where_the_night_stopped(self):
        self.windows = [10]
        self.found = [[{"kind": "проглоченная ошибка", "file": "scripts/a.py", "line": 7, "text": "except: pass"}]]
        row = self.ledger_row(night.night())
        self.assertEqual((row["step"], row["score"]), ("сигналы, круг 1", "сигнал, расход в вилке"))

    def test_score_says_spend_above_fork(self):
        log = {"verdict": "вернуть", "rounds": [{"passed": "Пройдено: 3 из 5"}] * 3, "usd": 4.0,
               "forecast": {"low": 0.5, "high": 3.0}}
        self.assertEqual(night.score(log), "вернуть, пройдено: 3 из 5, кругов 3, расход выше вилки")

    def test_report_url_only_for_github(self):
        self.assertEqual(night.report_url(self.repo, "night/x", "r.md"), "")  # нет origin
        self.git(self.repo, "remote", "add", "origin", "git@github.com:o/r.git")
        self.assertEqual(night.report_url(self.repo, "night/x", "r.md"), "https://github.com/o/r/blob/night/x/r.md")
        self.git(self.repo, "remote", "set-url", "origin", "https://gitlab.com/o/r.git")
        self.assertEqual(night.report_url(self.repo, "night/x", "r.md"), "")

    def test_runs_counts_finished_nights_in_a_row(self):
        """Ц3: подряд считаются прогоны с отчётом и расходом, от последнего назад; сбой рвёт серию."""
        self.windows, self.verdicts = [20, 21, 22, 23], [True, True, True]
        night.night(today="2026-12-14")
        with mock.patch.object(night, "scenarios", lambda wt: (False, "сценарист ничего не записал")):
            night.night(today="2026-12-15")  # сбой, третья задача очереди не взята — очереди две строки
        found, streak = night.runs(self.repo)
        self.assertEqual([r["verdict"] for r in found], ["принять", "сбой"])
        self.assertEqual((streak, found[1]["why"]), (0, "сбой"))
        log = night.night(task="Почини CI", label="issue-1", today="2026-12-16")
        found, streak = night.runs(self.repo)
        self.assertEqual((log["verdict"], streak), ("принять", 1))

    def test_run_without_spend_or_report_does_not_count(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        self.assertEqual(night.runs(self.repo)[1], 1)
        wt = os.path.join(night.WORK, log["id"])
        self.git(wt, "rm", "-q", f"docs/runs/night/{log['id']}.md")
        self.git(wt, "commit", "-qm", "без отчёта")
        found, streak = night.runs(self.repo)
        self.assertEqual((streak, found[0]["why"]), (0, "нет отчёта"))

    def test_runs_jsonl_feeds_price_check_without_probes(self):
        """Ц2 одной командой: строки ночей с веток и из main, без проб; price.py читает их из stdin."""
        self.windows, self.verdicts = [20, 21], [True, True]
        night.night(today="2026-12-14")
        night.night(today="2026-12-15", planted=True)  # подложка — не цена задачи
        with open(os.path.join(self.repo, night.LEDGER), "w") as handle:  # старая строка в main и проба 13.12
            handle.write(json.dumps({"id": "2026-12-12-1", "date": "2026-12-12T23:04", "verdict": "принять"}) + "\n")
            handle.write(json.dumps({"id": "2026-12-13-cap-test", "date": "2026-12-13T15:54"}) + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(night.main(["runs", "--jsonl"]), 0)
        rows = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r["id"] for r in rows], ["2026-12-12-1", "2026-12-14-2"])
        done = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "price.py"), "check", "/dev/stdin"],
                              input=out.getvalue(), capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn("Ц2: 1 из последних 2 внутри вилки", done.stdout)  # проба и подложка не в счёте

    def test_runs_with_unknown_option_is_code_2_not_a_table(self):
        """Опечатка в --jsonl не должна молча давать обычный отчёт."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(night.main(["runs", "--jsnol"]), 2)
            self.assertEqual(night.main(["runs", "--jsonl", "--bad"]), 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("неизвестная опция: --jsnol; есть --jsonl", err.getvalue())
        self.assertIn("неизвестная опция: --bad; есть --jsonl", err.getvalue())

    def test_repeat_of_a_task_counts_once_for_c2_and_c3(self):
        """Ночь 14-6 повторила задачу 13-6: в серии Ц3 и в счёте Ц2 — только первая; повтор помечен."""
        self.windows, self.verdicts = [20, 21, 22], [True, True, True]
        first = night.night(today="2026-12-13")
        with mock.patch.object(night, "taken", lambda root: set()):  # как в облаке до 0c5c840
            again = night.night(today="2026-12-14")
        self.assertEqual(again["task"], first["task"])
        found, streak = night.runs(self.repo)
        self.assertEqual([r.get("repeat") for r in found], [None, first["id"]])
        self.assertEqual(streak, 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            night.main(["runs", "--jsonl"])
        self.assertEqual([json.loads(l)["id"] for l in out.getvalue().splitlines()], [first["id"]])
        nxt = night.night(today="2026-12-15")
        self.assertEqual((nxt["task"], night.runs(self.repo)[1]), ("вторая задача", 2))

    def two_accepted_nights(self):
        self.windows, self.verdicts = [20, 21], [True, True]
        return night.night(today="2026-12-13"), night.night(today="2026-12-14")

    def test_merge_check_out_without_file_is_code_2_before_any_work(self):
        """`merge-check --out` без имени файла: «--out ждёт файл» и код 2 до разбора веток (не IndexError после CI)."""
        for argv in (["merge-check", "--out"], ["merge-check", "--out", "--no-ci"],
                     ["merge-check", "--out", ""], ["merge-check", "--out", "  ", "--no-ci"]):
            err = io.StringIO()
            with mock.patch.object(night, "merge_check", side_effect=AssertionError("до разбора")) as checked, \
                    mock.patch.object(night, "fetch_nights", side_effect=AssertionError("до разбора")), \
                    contextlib.redirect_stderr(err):
                self.assertEqual(night.main(argv), 2)
            checked.assert_not_called()
            self.assertIn("--out ждёт файл", err.getvalue())

    def test_merge_check_finds_both_nights_mergeable_and_merges_nothing(self):
        """Утренний разбор: каждая принятая ветка и все вместе сливаются с main (учёт — сам), CI проходит
        на слитом; ветки и main не тронуты, временных копий не осталось."""
        first, second = self.two_accepted_nights()
        before = self.git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)")
        steps = [("шаг", "test -f docs/runs/night-queue.md && grep -c . docs/runs/night.jsonl")]
        with mock.patch.object(night, "CI_STEPS", steps):
            result = night.merge_check(self.repo, main="main")
        notes = {b["id"]: (b["note"], b["conflicts"], [ok for _, ok, _ in b["ci"]]) for b in result["branches"]}
        self.assertEqual(notes, {first["id"]: ("кандидат", [], [True]), second["id"]: ("кандидат", [], [True])})
        self.assertEqual((result["together_conflicts"], [ok for _, ok, _ in result["together_ci"]]), ([], [True]))
        self.assertEqual(self.git(self.repo, "for-each-ref", "--format=%(refname) %(objectname)"), before)
        self.assertEqual(self.git(self.repo, "worktree", "list").count("\n"), 3)  # main и две ночи
        text = night.merge_report(result, today="2026-12-14")
        self.assertIn(f"git merge --no-ff {first['branch']} -m 'Ночь {first['id']}", text)
        self.assertIn("night.py merge-fix && git commit --no-edit", text)
        self.assertLess(text.index(first["branch"] + " -m"), text.index(second["branch"] + " -m"))

    def test_merge_check_sweeps_its_own_abandoned_copies_only(self):
        """Копия merge-check-<хеш> осталась от убитого процесса (16.12 — ed6f958): merge_check её убирает из
        git worktree list; копия с другим именем остаётся."""
        self.two_accepted_nights()
        mine = os.path.join(night.WORK, "merge-check-ed6f958")
        other = os.path.join(night.WORK, "other-copy")
        for path in (mine, other):
            self.git(self.repo, "worktree", "add", "-q", "--detach", path, "main")
        night.merge_check(self.repo, main="main", run_ci=False)
        listed = self.git(self.repo, "worktree", "list")
        self.assertNotIn("merge-check-ed6f958", listed)
        self.assertIn(other, listed)
        self.assertFalse(os.path.exists(mine))

    def test_merge_check_sweep_respects_boundaries(self):
        """Чистка берёт только merge-check-* прямо в WORK: запись без папки с чужим именем и merge-check-*
        вне WORK остаются; своя запись без папки уходит; копия живого merge-check (lock с pid) остаётся,
        копия мёртвого — уходит."""
        self.two_accepted_nights()
        outside = os.path.join(os.path.dirname(night.WORK), "elsewhere-" + str(os.getpid()))
        os.makedirs(outside)
        self.addCleanup(shutil.rmtree, outside, True)
        paths = {"gone_mine": os.path.join(night.WORK, "merge-check-aaa111"),
                 "gone_foreign": os.path.join(night.WORK, "foreign-gone"),
                 "outside": os.path.join(outside, "merge-check-bbb222"),
                 "live": os.path.join(night.WORK, "merge-check-ccc333"),
                 "dead": os.path.join(night.WORK, "merge-check-ddd444")}
        reasons = {"live": f"merge-check pid {os.getppid()}", "dead": "merge-check pid 2147483646"}
        for key, path in paths.items():
            args = ["--lock", "--reason", reasons[key]] if key in reasons else []
            self.git(self.repo, "worktree", "add", "-q", "--detach", *args, path, "main")
        for key in ("gone_mine", "gone_foreign"):
            shutil.rmtree(paths[key])
        night.merge_check(self.repo, main="main", run_ci=False)
        listed = self.git(self.repo, "worktree", "list")
        for key in ("gone_foreign", "outside", "live"):
            self.assertIn(paths[key], listed, key)
        for key in ("gone_mine", "dead"):
            self.assertNotIn(paths[key], listed, key)
        self.git(self.repo, "worktree", "remove", "-f", "-f", paths["live"])

    def test_merge_check_does_not_offer_repeats_or_returned_work(self):
        self.windows, self.verdicts = [20, 21, 22], [True, True, False]
        first = night.night(today="2026-12-13")
        with mock.patch.object(night, "taken", lambda root: set()):
            night.night(today="2026-12-14")
        self.windows, self.verdicts = [23, 24, 25], [False, False, False]
        night.night(today="2026-12-15")
        result = night.merge_check(self.repo, main="main", run_ci=False)
        self.assertEqual([b["note"] for b in result["branches"]],
                         ["кандидат", f"повтор {first['id']} — не сливать", "не принята — не сливать"])

    def test_merge_check_does_not_offer_work_the_audit_found_defective(self):
        """Ночь 14-10: приёмка приняла, теневой аудит нашёл брак — в команды слияния она не идёт."""
        self.windows, self.verdicts = [20, 21], [True, True]
        night.night(today="2026-12-13")
        self.audit_answer = ("брак", "tests/test_x.py:27 тест не ловит подмену\nИТОГ: брак", 0.0)
        bad = night.night(today="2026-12-14", audit_gate=False)  # брак без ворот остаётся «принять» на ветке
        result = night.merge_check(self.repo, main="main", run_ci=False)
        self.assertEqual([b["note"] for b in result["branches"]],
                         ["кандидат", "аудит: брак — не сливать, сначала починка"])
        self.assertNotIn(bad["branch"] + " -m", night.merge_report(result))

    def test_merge_check_leaves_out_branch_conflicting_with_earlier_night(self):
        """Ревью 14.12: ветка сливалась с main, но не с ночью до неё, — и всё равно шла в команды слияния."""
        first, second = self.two_accepted_nights()
        for log, text in ((first, "первая\n"), (second, "вторая\n")):  # обе правят одну строку одного файла
            wt = os.path.join(night.WORK, log["id"])
            with open(os.path.join(wt, "shared.txt"), "w") as handle:
                handle.write(text)
            self.git(wt, "add", "shared.txt")
            self.git(wt, "commit", "-qm", "правка")
        result = night.merge_check(self.repo, main="main", run_ci=False)
        self.assertEqual([b["note"] for b in result["branches"]],
                         ["кандидат", "конфликт с ночными ветками до неё — не сливать без разбора"])
        text = night.merge_report(result)
        self.assertIn(first["branch"] + " -m", text)
        self.assertNotIn(second["branch"] + " -m", text)

    def test_merge_commands_stop_at_first_error(self):
        """Команды — в подоболочке с set -e: упавшее слияние не тянет следующие и тесты на недослитом."""
        first, _ = self.two_accepted_nights()
        text = night.merge_report(night.merge_check(self.repo, main="main", run_ci=False))
        block = text[text.index("```bash") + 8:text.rindex("```")]
        self.assertEqual(block.splitlines()[:2], ["(", "set -e"])
        self.assertEqual(block.strip().splitlines()[-1], ")")
        line = [l for l in block.splitlines() if l.startswith("git merge")][0]
        tail = line[line.index("||"):]  # хвост строки слияния, с подменой: слияние и merge-fix упали
        script = "( set -e\nfalse " + tail.replace("python3 tools/night.py merge-fix", "false") + "\necho дальше\n)"
        fail = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual((fail.returncode != 0, fail.stdout), (True, ""))

    def test_merge_check_offers_nothing_when_all_together_fail_ci(self):
        self.two_accepted_nights()
        result = night.merge_check(self.repo, main="main", run_ci=False)
        result["together_ci"] = [("Тесты скриптов", False, "FAILED")]
        self.assertIn("# годных к слиянию нет", night.merge_report(result))

    def test_merge_check_says_its_progress_and_a_hung_ci_step_fails(self):
        """16.12: merge-check молчал минутами (CI на каждой ветке) и выглядел зависшим. Ход — в stderr,
        шаг CI дольше предела — «таймаут», а не вечное ожидание."""
        self.two_accepted_nights()
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = night.merge_check(self.repo, main="main", run_ci=False)
        self.assertEqual(err.getvalue().count("merge-check: "), len(result["branches"]))
        commit = self.git(self.repo, "rev-parse", "HEAD").strip()
        t0 = time.time()
        with mock.patch.object(night, "CI_STEP_SECONDS", 1), contextlib.redirect_stderr(io.StringIO()) as said:
            steps = night.ci(self.repo, commit, steps=[("быстрый", "true"), ("висит", "sleep 30"), ("после", "true")])
        self.assertLess(time.time() - t0, 15)  # дети bash гибнут вместе с ним, а не держат вывод 30 с
        self.assertEqual(steps, [("быстрый", True, ""), ("висит", False, "таймаут 1 с")])
        self.assertIn("CI ", said.getvalue())
        self.assertNotIn("merge-check-", self.git(self.repo, "worktree", "list"))  # копия убрана и после таймаута

    def test_merge_check_keeps_the_mac_awake(self):
        started = []
        with mock.patch.object(night.shutil, "which", lambda name: "/usr/bin/caffeinate"), \
                mock.patch.object(night.subprocess, "Popen", lambda args, **kw: started.append(args)):
            self.assertTrue(night.awake())
        self.assertEqual(started, [["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())]])
        with mock.patch.object(night.shutil, "which", lambda name: None):
            self.assertFalse(night.awake())  # облако: caffeinate нет — ничего не запускается

    def test_merge_fix_joins_ledger_and_queue_of_two_nights(self):
        """Владелец сливает вторую ночь после первой: конфликт учёта — merge-fix, обе строки и обе галочки."""
        first, second = self.two_accepted_nights()
        env = dict(os.environ)
        self.git(self.repo, "merge", "-q", "--no-ff", "-m", "первая", first["branch"])
        merge = subprocess.run(GIT + ["-C", self.repo, "merge", "--no-ff", "-m", "вторая", second["branch"]],
                               capture_output=True, text=True, env=env)
        self.assertNotEqual(merge.returncode, 0)  # конфликт учёта есть — его и чиним
        self.assertEqual(night.resolve(self.repo), [])
        with open(os.path.join(self.repo, night.LEDGER)) as handle:
            ids = [json.loads(l)["id"] for l in handle.read().splitlines()]
        self.assertEqual(ids, [first["id"], second["id"]])
        items = night.read_queue(os.path.join(self.repo, night.QUEUE))
        self.assertEqual([i["done"] for i in items], [True, True, True])
        self.assertIn("отчёт `docs/runs/night/" + second["id"], open(os.path.join(self.repo, night.QUEUE)).read())

    def test_empty_queue_keeps_c3_series_and_leaves_nothing_to_push(self):
        """Очередь кончилась: «очередь пуста» — не сбой (код 0), ни ветки, ни копии, ни строки журнала —
        пушить нечего; серия Ц3 не рвётся и не растёт."""
        self.windows, self.verdicts = [20, 21], [True, True]
        night.night(today="2026-12-13")
        night.night(today="2026-12-14")
        before = (self.git(self.repo, "for-each-ref"), self.git(self.repo, "worktree", "list"), night.runs(self.repo)[1])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = night.main(["run"])
        self.assertEqual((code, out.getvalue().strip()), (0, "Ночь —: очередь пуста"))
        after = (self.git(self.repo, "for-each-ref"), self.git(self.repo, "worktree", "list"), night.runs(self.repo)[1])
        self.assertEqual(after, before)
        self.assertEqual(after[2], 2)
        self.assertEqual(self.calls, 2)  # строитель в третий раз не вызывался

    def test_queue_lint_catches_unreachable_measure_missing_files_and_no_measure(self):
        """Ночь 14-9: мера «grep isMeta в scripts/ — одна строка» была недостижима — условие жило ещё в хуке."""
        for path, text in (("scripts/trace.py", "isMeta\n"), ("scripts/cost.py", "isMeta\n"),
                           ("scripts/hooks/stop_check.py", "isMeta\nisMeta\n")):
            os.makedirs(os.path.dirname(os.path.join(self.repo, path)), exist_ok=True)
            with open(os.path.join(self.repo, path), "w") as handle:
                handle.write(text)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "код")
        lint = lambda text: night.lint_item(self.repo, text)
        bad = lint("Вынести условие из `scripts/trace.py` и `scripts/cost.py`. Мера: grep `isMeta` в scripts/ — одна строка.")
        self.assertEqual(len(bad), 1)
        self.assertIn("мера недостижима", bad[0])
        self.assertIn("scripts/hooks/stop_check.py", bad[0])
        self.assertEqual(lint("Вынести условие из `scripts/trace.py` в `scripts/cost.py`, хук не трогать. Мера: "
                              "grep `isMeta` в scripts/ — 3 строки, тест зелёный."), [])  # 2 в хуке + 1 после
        self.assertIn("мера уже выполнена", lint("Тест есть. Мера: grep `isMeta` в scripts/cost.py — одна строка")[0])
        self.assertEqual(lint("`scripts/nosuch.py` и `ghost.py` чинить. Тест: код 0."),
                         ["файла нет: scripts/nosuch.py", "скрипта нет: ghost.py"])
        self.assertEqual(lint("Сделать `cost.py` лучше, новый `tests/test_new.py`."),
                         ["нет меры: в строке не названы ни тест, ни мера"])

    def test_queue_lint_skips_taken_tasks_and_sets_exit_code(self):
        self.windows, self.verdicts = [20], [True]
        night.night(today="2026-12-14")  # первая взята
        found = night.lint(self.repo)
        self.assertEqual([i["text"] for i, _ in found], ["вторая задача"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(night.main(["queue", "--lint"]), 1)  # «вторая задача» без меры
        self.assertIn("НЕ ГОДНА вторая задача", out.getvalue())

    def test_queue_lint_missing_file_is_error_but_empty_file_is_clean(self):
        """Опечатка в пути не должна выглядеть как чистая очередь."""
        missing = os.path.join(self.repo, "нет", "такого.md")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(night.main(["queue", "--lint", missing]), 2)
        self.assertIn("файла нет: " + missing, out.getvalue() + err.getvalue())
        self.assertNotIn("Строк:", out.getvalue())
        empty = os.path.join(self.repo, "пустая.md")
        with open(empty, "w"):
            pass
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(night.main(["queue", "--lint", empty]), 0)
        self.assertIn("Строк: 0, не прошли проверку: 0", out.getvalue())

    def test_runners_close_every_file(self):
        """Ревью 14.12: ledger_rows читал журнал open(path).read() без закрытия. AST: каждый open() — в with
        (кроме текста подложки, это строка, а не вызов)."""
        import ast
        for name in ("night.py", "runner.py", "v1.py"):
            path = os.path.join(ROOT, "tools", name)
            with open(path) as handle:
                tree = ast.parse(handle.read())
            in_with = {id(item.context_expr) for node in ast.walk(tree) if isinstance(node, ast.With)
                       for item in node.items}
            bare = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "open"
                    and id(n) not in in_with]
            self.assertEqual(bare, [], name)
        with open(os.path.join(self.repo, night.LEDGER), "w") as handle:
            handle.write("{}\n")
        with warnings.catch_warnings():
            warnings.simplefilter("error", ResourceWarning)
            night.ledger_rows(self.repo)
            gc.collect()

    def test_night_without_fences_does_not_start(self):
        """Угрозы 14.12, п. 2: без хуков у строителя голый Bash без сторожа."""
        with mock.patch.object(night, "fences_on", self.real_fences):
            with mock.patch.dict(os.environ, {"HOME": os.path.dirname(self.repo)}):
                log = night.night(today="2026-12-14")
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn("ограды не стоят", log["error"])
        self.assertEqual((self.calls, self.git(self.repo, "branch", "--list", "night/*")), (0, ""))

    def test_fences_found_in_settings_hooks_or_plugin(self):
        home = os.path.dirname(self.repo)
        os.makedirs(os.path.join(home, ".claude"))
        settings = os.path.join(home, ".claude", "settings.json")
        for data, ok in (({"hooks": {"PreToolUse": [{"hooks": [{"command": "python3 /x/scripts/hooks/guard.py"},
                                                                {"command": "python3 /x/scripts/hooks/gate.py"}]}]}}, True),
                         ({"hooks": {"PreToolUse": [{"hooks": [{"command": "python3 /x/scripts/hooks/guard.py"}]}]}}, False),
                         ({"enabledPlugins": {"provodnik@market": True}}, True),
                         ({"enabledPlugins": {"provodnik@market": False}}, False)):
            with open(settings, "w") as handle:
                json.dump(data, handle)
            self.assertEqual(self.real_fences(home) == "", ok, data)
        with open(settings, "w") as handle:
            handle.write("не json")
        self.assertIn("ограды не стоят", self.real_fences(home))

    def test_builder_touching_the_judge_in_root_stops_the_night(self):
        """Угрозы 14.12, п. 1: судья (holdout.py, alarms.py, night.py) идёт из ROOT; строитель правит его в ту же ночь."""
        def builder(prompt, wt):
            self.calls += 1
            with open(os.path.join(self.repo, "docs", "runs", "night-queue.md"), "a") as handle:
                handle.write("правка судьи\n")  # любой файл ROOT: в настоящей ночи — scripts/holdout.py
            return {"total_cost_usd": 0.5}, {"five_hour": 20}
        accepted = []
        with mock.patch.object(night, "builder", builder), \
                mock.patch.object(night, "accept", lambda wt: accepted.append(wt) or (True, "", 0.0)):
            log = night.night(today="2026-12-14")
        self.assertEqual((log["verdict"], accepted, self.audits), ("сбой", [], []))
        self.assertIn("судья тронут", log["error"])
        self.assertIn("night-queue.md", log["error"])

    def test_judge_head_moved_is_caught(self):
        before = night.judge_state(self.repo)
        self.assertEqual(night.judge_touched(self.repo, before), "")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "сдвиг")
        self.assertIn("HEAD", night.judge_touched(self.repo, before))

    def test_audit_text_is_scrubbed_before_the_ledger(self):
        self.windows, self.verdicts = [20], [True]
        self.audit_answer = ("чисто", "scripts/a.py ок; GITHUB_TOKEN=" + "ghp" + "_" + "abcdefghijklmnopqrstuvwxyz0123" + "\nИТОГ: чисто", 0.0)
        row = self.ledger_row(night.night(today="2026-12-14"))
        self.assertNotIn("ghp_abc", row["audit_text"])
        self.assertIn("GITHUB_TOKEN=[вычищено]", row["audit_text"])

    def test_report_tells_a_person_what_was_done_checked_and_said(self):
        """Девятая очередь 14.12: отчёт читается без знания кода — что сделано, чем проверено, слова аудитора."""
        def builder(prompt, wt):
            self.calls += 1
            os.makedirs(os.path.join(wt, "tests"), exist_ok=True)
            for path, text in (("tool.py", "x = 1\n"), ("tests/test_tool.py", "# тест\n"), ("route/words.md", "слова\n")):
                os.makedirs(os.path.dirname(os.path.join(wt, path)) or wt, exist_ok=True)
                with open(os.path.join(wt, path), "w") as handle:
                    handle.write(text)
            self.git(wt, "add", "tool.py", "tests/test_tool.py", "route/words.md")
            self.git(wt, "commit", "-qm", "tool.py: опция с не-числом даёт код 2")
            return {"total_cost_usd": 0.5}, {"five_hour": 20}
        self.verdicts = [True]
        self.audit_answer = ("чисто", "Проверил tool.py:1.\n\nGITHUB_TOKEN=" + "ghp" + "_" + "a" * 30 + "\nИТОГ: чисто", 0.1)
        with mock.patch.object(night, "builder", builder):
            log = night.night(today="2026-12-14")
        text = self.branch_file(log, os.path.join(night.REPORTS, log["id"] + ".md"))
        for part in ("## Что сделано", "- tool.py: опция с не-числом даёт код 2", "`tool.py` (новый)",
                     "## Чем проверено", "- тесты в правке: `tests/test_tool.py`",
                     "- приёмка по скрытым сценариям (их строитель не видел): Пройдено: 5 из 5",
                     "## Что сказал аудитор", "Вердикт: **чисто**", "> Проверил tool.py:1.", "> ИТОГ: чисто"):
            self.assertIn(part, text)
        self.assertNotIn("route/words.md", text)
        self.assertNotIn("ghp_", text)

    def test_report_without_builder_work_says_so(self):
        self.windows, self.verdicts = [20], [False, False, False]
        self.windows = [20, 20, 20]
        log = night.night(today="2026-12-14")
        text = self.branch_file(log, os.path.join(night.REPORTS, log["id"] + ".md"))
        self.assertIn("- коммитов строителя нет", text)
        self.assertIn("- тестов в правке нет", text)
        self.assertNotIn("## Что сказал аудитор", text)

    def test_first_output_line_says_started_before_any_work(self):
        """Прогон 9 ночи 14.12: агент облака принял пустой лог за конец. Первая строка — «начата», до сценариста."""
        seen = []
        def scenarios(wt):
            seen.append(out.getvalue())
            return True, "сценарии"
        out = io.StringIO()
        self.windows, self.verdicts = [20], [True]
        with mock.patch.object(night, "scenarios", scenarios), contextlib.redirect_stdout(out):
            night.night(today="2026-12-14")
        self.assertRegex(seen[0], r"^Ночь 2026-12-14-\d+: начата, задача: первая задача")

    def test_abandoned_night_is_seen_by_the_next_one(self):
        """Ветка ночи есть, строки журнала с её id нет — следующая ночь называет её брошенной."""
        self.git(self.repo, "branch", "night/2026-12-14-13")  # как после оборванной песочницы: ветка от main
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        self.assertEqual(log["abandoned"], ["2026-12-14-13"])
        report = self.branch_file(log, os.path.join(night.REPORTS, log["id"] + ".md"))
        self.assertIn("Брошенные ночи до этой (ветка есть, итога нет): 2026-12-14-13", report)
        self.assertEqual(night.abandoned(self.repo), ["2026-12-14-13"])  # законченная своя — не брошенная

    def test_audit_gate_returns_defect_to_builder_once_then_accepts_clean(self):
        """Свод В2, 14.12: двое из четырёх принятых с аудитом — брак. Под --audit-gate брак уходит строителю."""
        prompts = []
        def builder(prompt, wt):
            prompts.append(prompt)
            return {"total_cost_usd": 0.5}, {"five_hour": 20}
        answers = [("брак", "scripts/cost.py:181 пропускает пробел\nИТОГ: брак", 0.3), ("чисто", "ИТОГ: чисто", 0.2)]
        self.audit = lambda wt, base: answers.pop(0)
        self.verdicts = [True, True]
        with mock.patch.object(night, "builder", builder), mock.patch.object(night, "audit", self.audit):
            log = night.night(today="2026-12-14", audit_gate=True)
        self.assertEqual((log["verdict"], log["audit"], log["audit_usd"]), ("принять", "чисто", 0.5))
        self.assertEqual([r.get("audit") for r in log["rounds"]], ["брак", None])
        self.assertIn("теневой аудит нашёл брак", prompts[1])
        self.assertIn("scripts/cost.py:181 пропускает пробел", prompts[1])
        self.assertTrue(log["audit_gate"])

    def test_audit_gate_defect_twice_is_return(self):
        answers = [("брак", "ИТОГ: брак", 0.3), ("брак", "опять\nИТОГ: брак", 0.3)]
        self.windows, self.verdicts = [20, 20], [True, True]
        with mock.patch.object(night, "audit", lambda wt, base: answers.pop(0)):
            log = night.night(today="2026-12-14", audit_gate=True)
        self.assertEqual(log["verdict"], "вернуть")
        self.assertEqual(log["stop"], "аудит: брак и после возврата строителю")
        self.assertEqual(len(log["rounds"]), 2)

    def test_without_audit_gate_defect_stays_accepted_as_before(self):
        self.windows, self.verdicts = [20], [True]
        self.audit_answer = ("брак", "ИТОГ: брак", 0.3)
        log = night.night(today="2026-12-14", audit_gate=False)
        self.assertEqual((log["verdict"], log["audit"], len(log["rounds"]), self.calls), ("принять", "брак", 1, 1))
        self.assertNotIn("audit_gate", log)
        self.assertEqual(log["audit_usd"], 0.3)

    def test_task_and_label_without_value_are_usage_errors(self):
        seen = []
        err = io.StringIO()
        with mock.patch.object(night, "night", lambda **kw: seen.append(kw) or {"verdict": "очередь пуста"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            codes = [night.main(["run", "--task"]), night.main(["run", "--label"]),
                     night.main(["run", "--label", "--plant"])]
        self.assertEqual(codes, [2, 2, 2])
        self.assertEqual(seen, [])
        self.assertIn("--task ждёт слова задачи", err.getvalue())
        self.assertIn("--label ждёт метку", err.getvalue())

    def test_task_and_label_with_values_reach_the_night(self):
        seen = []
        with mock.patch.object(night, "night", lambda **kw: seen.append(kw) or {"verdict": "очередь пуста"}), \
                contextlib.redirect_stdout(io.StringIO()):
            night.main(["run", "--task", "слова задачи", "--label", "x"])
        self.assertEqual((seen[0]["task"], seen[0]["label"]), ("слова задачи", "x"))

    def test_audit_gate_flag_reaches_the_night(self):
        seen = []
        with mock.patch.object(night, "night", lambda **kw: seen.append(kw) or {"verdict": "очередь пуста"}), \
                contextlib.redirect_stdout(io.StringIO()):
            night.main(["run", "--audit-gate"])
            night.main(["run"])
            night.main(["run", "--no-audit-gate"])
        self.assertEqual([kw.get("audit_gate", True) for kw in seen], [True, True, False])  # 18.12: по умолчанию

    def test_any_test_label_is_a_probe_like_price(self):
        """Проба --audit-gate (--label gate-test) не идёт ни в вилку, ни в слияние — как в price.is_probe."""
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import price
        for run_id in ("2026-12-15-gate-test", "2026-12-13-cap-test", "2026-12-14-7"):
            self.assertEqual(run_id.endswith(night.PROBES), price.is_probe({"id": run_id}), run_id)

    def test_same_branch_local_and_origin_is_one_run(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        self.git(self.repo, "update-ref", "refs/remotes/origin/" + log["branch"], log["branch"])
        self.assertEqual(len(night.runs(self.repo)[0]), 1)

    def test_empty_queue_does_nothing(self):
        with open(os.path.join(self.repo, night.QUEUE), "w") as handle:
            handle.write("- [x] всё сделано\n")
        self.assertEqual(night.night(), {"verdict": "очередь пуста"})
        self.assertEqual(self.calls, 0)

    def test_failed_scenario_writer_is_a_failure_without_builder(self):
        with mock.patch.object(night, "scenarios", lambda wt: (False, "сценарист ничего не записал")):
            log = night.night()
        self.assertEqual(log["verdict"], "сбой")
        self.assertEqual(self.calls, 0)
        self.assertIn("сценарист", log["error"])


    # --- выжившие мутанты выборки 24.12 (docs/TESTING.md): по тесту на непроверенную ветку ---

    def write(self, name, text, root=None):
        path = os.path.join(root or self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_work_folder_is_night_work_in_home_unless_named(self):
        env = {k: v for k, v in os.environ.items() if k != "NIGHT_WORK"}
        env["HOME"] = "/h"
        for extra, want in (({}, "/h/night-work"), ({"NIGHT_WORK": "/x/w"}, "/x/w")):
            out = subprocess.run([sys.executable, "-c", "import night; print(night.WORK)"],
                                 cwd=os.path.join(ROOT, "tools"), env={**env, **extra}, capture_output=True, text=True)
            self.assertEqual((out.returncode, out.stdout.strip()), (0, want), out.stderr)

    def test_script_runs_main_and_exits_with_its_code(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "night.py"), "queue", "--lint",
                              os.path.join(self.repo, "нет-такого.md")], capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)
        self.assertIn("файла нет", out.stderr)

    def test_queue_lint_finds_a_script_in_hooks_and_skips_named_paths_and_tests(self):
        self.write("scripts/hooks/guard.py", "x = 1\n")
        self.write("library/tool.py", "x = 1\n")
        self.assertEqual(night.lint_item(self.repo, "Поправь guard.py. Тест: test_guard_new.py."), [])
        self.assertEqual(night.lint_item(self.repo, "Поправь library/tool.py (он же tool.py). Тест есть."), [])
        self.assertEqual(night.lint_item(self.repo, "Поправь nowhere.py. Тест есть."), ["скрипта нет: nowhere.py"])

    def test_failed_fetch_says_the_last_200_characters_of_the_error(self):
        def sh(args, cwd, timeout=3600, env=None):
            if "fetch" in args:
                return subprocess.CompletedProcess(args, 1, "", "a" * 150 + "b" * 200 + "\n")
            return subprocess.CompletedProcess(args, 0, "origin\n" if args[:2] == ["git", "remote"] else "false\n", "")
        with mock.patch.object(night, "sh", sh):
            self.assertEqual(night.fetch_nights(self.repo), "ветки прошлых ночей не забраны: " + "b" * 200)

    def branch_with_ledger(self, name, text):
        self.git(self.repo, "checkout", "-q", "-b", name, "main")
        self.write(night.LEDGER, text)
        self.git(self.repo, "add", night.LEDGER)
        self.git(self.repo, "commit", "-qm", name)
        self.git(self.repo, "checkout", "-q", "main")

    def test_taken_reads_only_night_branches_and_skips_a_broken_ledger(self):
        row = {"task": "первая задача с продолжением", "verdict": "принять"}
        self.branch_with_ledger("night/2026-12-01-1", "{не json\n")  # битый журнал — первым: строки до него нет
        self.branch_with_ledger("night/2026-12-01-2", json.dumps(row, ensure_ascii=False) + "\n")
        self.branch_with_ledger("night/2026-12-01-3", "{опять не json\n")  # и после годной: её строка не повторяется
        self.branch_with_ledger("other", json.dumps(dict(row, task="вторая задача"), ensure_ascii=False) + "\n")
        self.git(self.repo, "update-ref", "refs/remotes/origin/main", "other")  # журнал в main — не «взято ночью»
        self.git(self.repo, "branch", "-q", "-D", "other")
        self.assertEqual(night.taken(self.repo), {"первая задача с продолжением"})

    def test_runs_row_carries_the_spend_of_the_ledger(self):
        self.windows, self.verdicts = [20], [True]
        log = night.night(today="2026-12-14")
        found, _ = night.runs(self.repo)
        self.assertEqual(found[0]["usd"], self.ledger_row(log)["usd"])
        self.assertGreater(found[0]["usd"], 0)

    def test_repeat_marks_skip_capped_runs_and_rows_without_a_task(self):
        rows = [{"id": "1", "task": "а", "verdict": "потолок"}, {"id": "2", "task": "а", "verdict": "принять"},
                {"id": "3", "task": "а", "verdict": "вернуть"}, {"id": "4", "verdict": "сбой"},
                {"id": "5", "verdict": "сбой"}, {"id": "6", "task": "б", "verdict": "очередь пуста"},
                {"id": "7", "task": "б", "verdict": "принять"}]
        night.mark_repeats(rows)
        self.assertEqual([r.get("repeat") for r in rows], [None, None, "2", None, None, None, None])

    def test_merge_check_steps_are_the_steps_of_ci(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import precheck  # noqa: E402
        with open(os.path.join(ROOT, ".github", "workflows", "check.yml"), encoding="utf-8") as handle:
            ci = precheck.ci_steps(handle.read())
        self.assertEqual([name for name, _ in night.CI_STEPS], [name for name, _ in ci])
        for (name, ours), (_, theirs) in zip(night.CI_STEPS, ci):
            self.assertIn(theirs, (ours, ours + " -v"), name)  # CI печатает имена тестов, проба — нет

    def test_merge_probe_commit_is_signed_by_merge_check(self):
        for name in ("a", "b"):
            self.git(self.repo, "checkout", "-q", "-b", name, "main")
            self.write(name + ".txt", name + "\n")
            self.git(self.repo, "add", name + ".txt")
            self.git(self.repo, "commit", "-qm", name)
        self.git(self.repo, "checkout", "-q", "main")
        probe, conflicts = night.merged(self.repo, "a", "b")
        self.assertEqual(conflicts, [])
        who = self.git(self.repo, "log", "-1", "--format=%an|%ae|%cn|%ce", probe).strip()
        self.assertEqual(who, "merge-check|merge-check@localhost|merge-check|merge-check@localhost")

    def test_own_process_is_not_someone_else_alive(self):
        self.assertIs(night.alive(os.getpid()), False)
        self.assertIs(night.alive(os.getppid()), True)

    def test_probe_and_audit_call_claude_and_the_probe_is_cheap(self):
        calls = []

        def sh(args, cwd, timeout=3600, env=None):
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, stream(40, 7), "")
        with mock.patch.object(night, "sh", sh):
            self.assertEqual(self.real_probe("/w"), {"five_hour": 40.0, "seven_day": 7.0})
            self.real_audit("/w", "abc")
        probe, audit = calls[0], [c for c in calls[1:] if "--model" in c][0]  # между ними — git служебной записки
        self.assertEqual(probe[:3], ["claude", "-p", "Ответь одним словом: ок"])
        self.assertEqual(probe[probe.index("--model") + 1], "haiku")
        self.assertEqual(probe[probe.index("--max-budget-usd") + 1], "0.05")
        self.assertEqual(audit[:2], ["claude", "-p"])

    def test_unread_alarms_are_one_alarm_with_the_tail_of_what_was_said(self):
        with mock.patch.object(night.runner, "alarms", lambda home, wt, base, run=None: (None, "я" * 300)):
            found = self.real_alarms("/w", "abc")
        self.assertEqual(found, [{"kind": "сигналы не прочитаны", "file": "", "line": 0, "text": "я" * 200}])

    def test_judge_edited_again_in_an_already_changed_file_is_caught(self):
        path = os.path.join(self.repo, night.QUEUE)
        with open(path, "a") as handle:
            handle.write("правка до ночи\n")
        before = night.judge_state(self.repo)
        self.assertEqual(night.judge_touched(self.repo, before), "")
        with open(path, "a") as handle:
            handle.write("правка строителя\n")  # статус тот же (« M»), другой только diff
        self.assertEqual(night.judge_touched(self.repo, before),
                         f"судья тронут: в {self.repo} изменено — изменён diff")

    def test_moved_judge_head_names_both_commits(self):
        before = night.judge_state(self.repo)
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "сдвиг")
        head = self.git(self.repo, "rev-parse", "HEAD").strip()
        self.assertNotEqual(before[0][:7], head[:7])
        self.assertEqual(night.judge_touched(self.repo, before),
                         f"судья тронут: HEAD в {self.repo} сдвинут с {before[0][:7]} на {head[:7]}")

    def test_window_full_before_the_first_round_is_the_cap_without_a_builder_call(self):
        self.start = [90]
        log = night.night(stop_at=85, today="2026-12-14")
        self.assertEqual((log["verdict"], self.calls, log["rounds"]), ("потолок", 0, []))
        self.assertIn("окно подписки занято на 90", log["stop"])

    def test_audit_return_after_the_last_round_gives_one_more_round_not_two(self):
        self.windows, self.verdicts = [20, 20, 20, 20], [False, False, True, False]
        self.audit_answer = ("брак", "scripts/a.py:3 не то\nИТОГ: брак", 0.1)
        log = night.night(today="2026-12-14")
        self.assertEqual((log["verdict"], self.calls, len(self.audits)), ("вернуть", night.ROUNDS + 1, 1))
        self.assertEqual([r["verdict"] for r in log["rounds"]], ["вернуть", "вернуть", "принять", "вернуть"])

    def test_report_names_a_renamed_file_the_window_and_the_queue_tick_names_the_report(self):
        self.write("old_tool.py", "x = 1\ny = 2\nz = 3\n")
        self.git(self.repo, "add", "old_tool.py")
        self.git(self.repo, "commit", "-qm", "старое имя")

        def builder(prompt, wt):
            self.calls += 1
            self.git(wt, "mv", "old_tool.py", "new_tool.py")
            self.git(wt, "commit", "-qm", "tool: новое имя")
            return {"total_cost_usd": 0.5}, {"five_hour": 30.0, "seven_day": 10.0}
        self.verdicts = [True]
        with mock.patch.object(night, "builder", builder):
            log = night.night(today="2026-12-14")
        report = os.path.join(night.REPORTS, log["id"] + ".md")
        text = self.branch_file(log, report)
        self.assertIn("Файлы: `new_tool.py` (переименован).", text)
        self.assertIn("\nОкно подписки после ночи: 5 ч — 30.0 %, 7 дн — 10.0 %.\n", text)
        self.assertIn(f"с продолжением — принять, отчёт `{report}`\n", self.branch_file(log, night.QUEUE))


    def test_spoil_adds_the_text_as_its_own_line_to_new_files_only(self):
        base = self.git(self.repo, "rev-parse", "HEAD").strip()
        self.write("post.md", "пост без перевода строки")
        self.write(night.LEDGER, "{}\n")
        self.git(self.repo, "add", "post.md", night.LEDGER)
        self.git(self.repo, "commit", "-qm", "пост")
        self.assertEqual(night.spoil(self.repo, base, "ПОРЧА"), ["post.md"])
        with open(os.path.join(self.repo, "post.md"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "пост без перевода строки\nПОРЧА\n")
        with open(os.path.join(self.repo, night.LEDGER), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "{}\n")  # учёт ночи не портится

    def test_books_committed_and_then_hidden_in_the_folder_are_still_touched(self):
        base = self.git(self.repo, "rev-parse", "HEAD").strip()
        self.assertEqual(night.books_touched(self.repo, base), "")
        self.write(night.LEDGER, "{}\n")
        self.git(self.repo, "add", night.LEDGER)
        self.git(self.repo, "commit", "-qm", "строка в журнал")
        os.remove(os.path.join(self.repo, night.LEDGER))  # в папке как на base — правка видна только в коммите
        self.assertEqual(night.books_touched(self.repo, base),
                         "учёт ночи или маршрут тронут строителем: " + night.LEDGER)


if __name__ == "__main__":
    unittest.main()
