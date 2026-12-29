"""Калибровка автономии: переход класса на выборочный контроль и откат по находке."""
import io
import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import autonomy  # noqa: E402


# итог В1, замороженный 14.12 (20 строк, тексты аудитов вписаны): тесты не зависят от живого v1-results.jsonl
V1_FROZEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "v1-results-2026-12-14.jsonl")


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

    def test_only_clean_audit_accepts_a_task(self):
        """Решение владельца 18.12 «Да, везде»: принята только задача с аудитом «чисто».
        Без аудита — серию не продлевает и не рвёт; с находкой — рвёт."""
        head = [clean(i) for i in range(1, 4)]
        tail = [clean(i) for i in range(5, 7)]
        cases = {"чисто": (6, 0, 0), None: (5, 0, 1), "брак": (2, 1, 0)}
        for audit, (streak, findings, unaudited) in cases.items():
            with self.subTest(audit=audit):
                st = autonomy.state(head + [clean(4, audit=audit)] + tail)
                self.assertEqual((st["streak"], st["findings"], st["unaudited"]), (streak, findings, unaudited))
                self.assertEqual(st["recorded"], streak, "серия по записи — по тому же правилу")
        st = autonomy.state(head + [clean(4, audit="не ответил")] + tail)  # любое не «чисто» и не «брак» — без аудита
        self.assertEqual((st["streak"], st["unaudited"]), (5, 1))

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
        st = autonomy.state(autonomy.load([V1_FROZEN]))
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
        with redirect_stdout(out), unittest.mock.patch.object(autonomy, "night_rows", return_value=[]), \
                unittest.mock.patch.object(autonomy, "RESULTS", V1_FROZEN):
            self.assertEqual(autonomy.main(["streak"]), 0)  # CLI по умолчанию; живые итог и ветки ночей не читаем
        self.assertRegex(out.getvalue(), r"Ц1, класс «правка скрипта»: принято подряд без находок \d+ из 59 по записи, \d+ из 59 по аудитам с разбором — осталось \d+")
        out = io.StringIO()
        with redirect_stdout(out):
            autonomy.main(["streak", "--json", "--need", "1", V1_FROZEN])  # данные В1, без живых веток ночей
        self.assertTrue(json.loads(out.getvalue())[0]["done"])

    def test_broken_lines_are_skipped_and_counted(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write("x\n[1]\n" + json.dumps(clean(1), ensure_ascii=False) + "\n")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(autonomy.main(["streak", path]), 0)
        self.assertIn("1 из 59 по аудитам с разбором", out.getvalue())
        self.assertIn("пропущено строк: 2", out.getvalue())

    def test_empty_file_says_so(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            open(path, "w").close()
            out = io.StringIO()
            with redirect_stdout(out):
                autonomy.main(["streak", path])
            self.assertEqual(out.getvalue().strip(), "Ц1: записей нет.")


class NeedTest(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = autonomy.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_need_below_one_is_refused_and_one_works(self):
        for cmd in ("state", "streak", "report"):
            for need in ("0", "-3"):
                with self.subTest(cmd=cmd, need=need):
                    code, out, err = self.run_cli(cmd, "--need", need, V1_FROZEN)
                    self.assertEqual(code, 2)
                    self.assertNotIn("выполнен", out + err)
                    self.assertIn("--need ждёт число больше нуля", err)
        code, out, err = self.run_cli("streak", "--need", "1", V1_FROZEN)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Ц1 выполнен", out)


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
        os.makedirs(os.path.join(self.tmp.name, "docs", "runs"))
        self.night = os.path.join(self.tmp.name, "docs", "runs", "night.jsonl")  # ROOT — папка без git: только файл
        for name, value in (("RESULTS", self.v1), ("NIGHT", self.night), ("ROOT", self.tmp.name)):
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


class BranchNightsTest(unittest.TestCase):
    """Ночи для Ц1 — с веток night/* (как `night.py runs --jsonl`): до слияния строка ночи живёт только на ветке."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = self.tmp.name
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@t")
        self.git("config", "user.name", "t")
        self.commit([], "пусто")

    def git(self, *args):
        import subprocess
        return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", *args],
                              cwd=self.repo, capture_output=True, text=True, check=True).stdout

    def commit(self, rows, message):
        path = os.path.join(self.repo, "docs", "runs", "night.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        self.git("add", path)
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def branch(self, name, row, ref="refs/heads/"):
        self.git("checkout", "-q", "-b", "tmp-" + name.replace("/", "-"), "main")
        self.commit([row], name)
        self.git("update-ref", ref + name, "HEAD")
        self.git("checkout", "-q", "main")
        self.git("branch", "-q", "-D", "tmp-" + name.replace("/", "-"))

    def test_audited_night_on_a_branch_counts_probes_planted_and_repeats_do_not(self):
        self.branch("night/2026-12-20-1", night(1, audit="чисто", task="первая"))
        self.branch("night/2026-12-20-2", night(2, audit="чисто", task="вторая"), ref="refs/remotes/origin/")
        self.branch("night/2026-12-20-3-test", night(3, audit="брак", id="2026-12-20-plant-test"))
        self.branch("night/2026-12-20-4", night(4, audit="брак", planted=True, task="подложка"))
        self.branch("night/2026-12-20-5", night(5, audit="брак", task="первая"))  # повтор задачи 1: не в счёте
        rows = autonomy.night_rows(self.repo)
        self.assertEqual([r["id"] for r in rows], ["2026-12-20-1", "2026-12-20-2"])
        st = autonomy.state(rows)
        self.assertEqual((st["streak"], st["findings"]), (2, 0))

    def test_finding_on_an_unmerged_branch_resets_v1_series(self):
        self.branch("night/2026-12-20-1", night(1, audit="брак", task="первая"))
        st = autonomy.state([clean(i) for i in range(10)] + autonomy.night_rows(self.repo))
        self.assertEqual((st["streak"], st["last_finding"]["ref"]), (0, "ночь 2026-12-20-1"))

    def test_main_ledger_and_branch_are_one_row_per_night(self):
        self.commit([night(1, audit="чисто", task="первая")], "журнал в main")
        self.branch("night/2026-12-20-1", night(1, audit="чисто", task="первая"))
        self.assertEqual(len(autonomy.night_rows(self.repo)), 1)

    def test_cli_default_reads_branches(self):
        self.branch("night/2026-12-20-1", night(1, audit="чисто", task="первая"))
        with unittest.mock.patch.object(autonomy, "ROOT", self.repo), \
                unittest.mock.patch.object(autonomy, "RESULTS", os.path.join(self.repo, "нет.jsonl")):
            out = io.StringIO()
            with redirect_stdout(out):
                autonomy.main(["streak"])
        self.assertIn("1 из 59 по аудитам с разбором", out.getvalue())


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

    @staticmethod
    def collected(*messages, cost=0.7):
        """Вывод аудитора stream-json (ночь после 20f05f4, v1 после 28ce74a): несколько сообщений подряд."""
        rows = [{"type": "assistant", "message": {"content": [{"type": "text", "text": m}]}} for m in messages]
        rows.append({"type": "result", "result": messages[-1], "total_cost_usd": cost})
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows)

    def record_from(self, stream, n=0):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import runner
        verdict, text, _ = runner.audit_answer(stream)
        return {"n": n, "date": f"2026-12-20T00:{n:02d}", "verdict": "принять", "audit": verdict, "audit_text": text}

    def test_old_single_answer_format(self):
        """Старый формат (json, одно последнее сообщение): разбор есть — в счёт, ответ хуку — нет."""
        self.assertTrue(autonomy.reviewed("Проверил scripts/steps.py:40 и tests/test_steps.py.\nИТОГ: чисто"))
        self.assertFalse(autonomy.reviewed(self.THIN))

    def test_collected_format_review_before_the_hook_reply_counts(self):
        """Собранный текст: разбор в первом сообщении, последним — ответ хуку. Разбор по всему тексту — в счёт."""
        rec = self.record_from(self.collected("Проверил scripts/steps.py:40 — граница верна.\nИТОГ: чисто",
                                              "Понял, ROUTE.md не правлю."))
        self.assertEqual(rec["audit"], "чисто")
        self.assertTrue(autonomy.reviewed(rec["audit_text"]))
        self.assertEqual(autonomy.state([rec])["streak"], 1)

    def test_collected_format_without_any_code_file_is_thin(self):
        """Собранный текст, где ни в одном сообщении не назван файл кода, — «чисто» без разбора, как и раньше."""
        rec = self.record_from(self.collected("Посмотрел изменения, всё аккуратно.\nИТОГ: чисто",
                                              "ROUTE.md не исправлял.\nИТОГ: чисто"))
        st = autonomy.state([rec])
        self.assertEqual((rec["audit"], st["streak"], st["recorded"], st["thin"]), ("чисто", 0, 1, 1))

    def test_collected_format_verdict_is_the_last_one(self):
        """Вердикт — последний «ИТОГ» среди сообщений: брак после чисто сбрасывает серию, чисто после брака — в счёт."""
        earlier = [clean(i) for i in range(5)]
        late_bad = self.record_from(self.collected("scripts/a.py в порядке.\nИТОГ: чисто",
                                                   "Нашёл: scripts/a.py:12 теряет ошибку.\nИТОГ: брак"), n=50)
        self.assertEqual(autonomy.state(earlier + [late_bad])["streak"], 0)
        late_ok = self.record_from(self.collected("scripts/a.py:12 — ИТОГ: брак?\nИТОГ: брак",
                                                  "Перепроверил scripts/a.py:12: ошибка ловится выше.\nИТОГ: чисто"),
                                   n=51)
        self.assertEqual(autonomy.state(earlier + [late_ok])["streak"], 6)

    def test_v1_data_two_numbers(self):
        st = autonomy.state(autonomy.load([V1_FROZEN]))
        self.assertLess(st["streak"], st["recorded"])
        self.assertGreater(st["thin"], 0)


class MutantTest(unittest.TestCase):
    """Выжившие мутанты 14.12 (docs/runs/mutants-2026-12-14.md): поведение, которое тесты не отличали."""

    def test_finding_resets_both_counts_and_keeps_its_fields(self):
        records = [clean(i) for i in range(5)] + [clean(5, audit="брак")]
        st = autonomy.state(records)
        self.assertEqual((st["streak"], st["recorded"], st["every"], st["findings"]), (0, 0, autonomy.EVERY, 1))
        self.assertEqual(st["last_finding"], {"n": 5, "ref": "задача 5", "date": clean(5)["date"]})

    def test_same_date_is_ordered_by_task_number(self):
        day = "2026-12-01T10:00"
        records = [dict(clean(2, audit="брак"), date=day), dict(clean(1), date=day), dict(clean(3), date=day)]
        st = autonomy.state(records)  # по порядку в файле серия была бы 2
        self.assertEqual((st["streak"], st["last_finding"]["n"]), (1, 2))

    def test_night_without_id_is_named(self):
        self.assertEqual(autonomy.ref({}), "ночь —")
        self.assertEqual(autonomy.ref({"n": 0}), "задача 0")

    def test_sampling_and_unaudited_lines_are_said(self):
        st = autonomy.state([clean(i) for i in range(59)] + [clean(60, audit=None)])
        out = autonomy.say(st)
        self.assertIn("Контроль: выборочный — человек читает 1 задачу из 10; следующую не читать.", out)
        self.assertIn("Принято без теневого аудита: 1 — в счёт не идут.", out)
        st = autonomy.state([clean(i) for i in range(68)])
        self.assertIn("следующую читать.", autonomy.say(st))

    def test_streak_line_says_done(self):
        rows = autonomy.streaks([clean(i) for i in range(59)])
        self.assertIn("— Ц1 выполнен.", autonomy.say_streaks(rows))

    def test_report_skips_planted_only_class(self):
        records = [clean(1), clean(2, cls="подложка", planted=True)]
        self.assertNotIn("подложка", autonomy.report(records))

    def test_json_keeps_cyrillic(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps(clean(1), ensure_ascii=False) + "\n")
            for cmd in ("state", "streak"):
                out = io.StringIO()
                with redirect_stdout(out):
                    autonomy.main([cmd, "--json", path])
                self.assertIn("правка скрипта", out.getvalue())

    def test_default_sources_are_v1_and_nights(self):
        self.assertTrue(autonomy.NIGHT.endswith(os.path.join("docs", "runs", "night.jsonl")))
        self.assertEqual(autonomy.sources(), [p for p in (autonomy.RESULTS, autonomy.NIGHT) if os.path.exists(p)])

    def test_runs_as_a_script(self):
        import subprocess
        out = subprocess.run([sys.executable, autonomy.__file__, "report", V1_FROZEN], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("по аудитам с разбором", out.stdout)

    def test_unreadable_records_file_is_refused_without_traceback(self):
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            for cmd in ("streak", "state", "report"):
                for path in ("/нет/такого.jsonl", tmp):
                    with self.subTest(cmd=cmd, path=path):
                        out = subprocess.run([sys.executable, autonomy.__file__, cmd, path],
                                             capture_output=True, text=True, timeout=60)
                        self.assertEqual(out.returncode, 2, out.stderr)
                        self.assertIn(f"Не сделано: {path} не читается", out.stdout)
                        self.assertNotIn("Traceback", out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
