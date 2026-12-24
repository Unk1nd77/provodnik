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

    def test_builder_prompts_keep_temporary_copies_out_of_the_work_folder(self):
        # ночь 2026-12-19-26: копия репозитория m/ в папке работы — «большой diff: 175322 строк»
        for text in (runner.builder_prompt("/w", "слова"),
                     runner.builder_prompt("/w", "слова", returned="сценарий 3 упал"),
                     runner.factory_prompt("/w", "слова", "Ты пишешь пост.", "check.py"),
                     runner.factory_prompt("/w", "слова", "Ты пишешь пост.")):
            with self.subTest(text=text[:40]):
                self.assertIn("Временные копии и клоны репозитория", text)
                self.assertIn("только во временной папке вне папки работы (`mktemp -d`)", text)
                self.assertIn("убирай за собой", text)
                self.assertIn("всё новое в папке работы считается твоей правкой", text)
                self.assertLess(text.index("mktemp -d"), text.index("Не пушь."))

    def test_accept_repeats_once_and_sums_spend(self):
        calls = []

        def run(args, cwd):
            calls.append(args)
            return done(1, "приёмщик не отделил часть. Стоило $0.20.") if len(calls) == 1 else done(0, "Стоило $0.30.")
        out, report, cost = runner.accept(ROOT, self.wt, run=run)
        self.assertEqual((len(calls), out.returncode, report, round(cost, 2)), (2, 0, None, 0.5))
        self.assertEqual(calls[0][-4:], ["accept", self.wt, "--step", "1"])

    def writes(self, *files):
        """Подставной holdout.py accept: пишет отчёты, как настоящий, во время вызова."""
        def run(args, cwd):
            folder = os.path.join(self.wt, "route", "acceptance")
            os.makedirs(folder, exist_ok=True)
            for name, text in files:
                with open(os.path.join(folder, name), "w") as handle:
                    handle.write(text)
            return done()
        return run

    def test_accept_reads_last_report(self):
        self.assertEqual(runner.accept(ROOT, self.wt, run=self.writes(("1.md", "старый"), ("2.md", "новый")))[1],
                         "новый")

    def test_external_call_does_not_wait_for_input(self):
        """merge-check 16.12 висел без вывода: внешний вызов, ждущий ввода, не должен ждать ввода запустившего."""
        code = ("import sys; sys.path.insert(0, %r); import runner; "
                "print(runner.sh(['cat'], '.', 10).returncode)") % os.path.join(ROOT, "tools")
        reader, writer = os.pipe()  # ввод, который никто не закроет
        try:
            done = subprocess.run([sys.executable, "-c", code], stdin=reader, capture_output=True, text=True, timeout=30)
        finally:
            os.close(reader)
            os.close(writer)
        self.assertEqual(done.stdout.strip(), "0")

    def test_report_planted_before_acceptance_is_not_read(self):
        """Угрозы 14.12, п. 12: строитель кладёт в route/acceptance свой отчёт с поздним именем."""
        folder = os.path.join(self.wt, "route", "acceptance")
        os.makedirs(folder)
        with open(os.path.join(folder, "2099-01-01-0000.md"), "w") as handle:
            handle.write("Пройдено: 10 из 10")
        out, report, _ = runner.accept(ROOT, self.wt, run=self.writes(("2026-12-14-0510.md", "настоящий")))
        self.assertEqual(report, "настоящий")
        self.assertTrue(os.path.exists(os.path.join(self.wt, "route", "acceptance-prev", "2099-01-01-0000.md")))
        self.assertIsNone(runner.accept(ROOT, self.wt, run=lambda a, c: done())[1])  # нового отчёта нет — нет

    def test_scrub_removes_secrets_but_keeps_the_review(self):
        text = ("scripts/a.py:3 граница.\nANTHROPIC_API_KEY=" + "sk" + "-ant-" + "api03-abcdefghijklmnop" + "\n"
                "{'GITHUB_TOKEN': '" + "ghp" + "_" + "abcdefghijklmnopqrstuvwxyz0123" + "'} PATH=/usr/bin\nключ " + "sk" + "-proj-" + "ABCDEFGHIJKLMNOPQRST" + ""
                "\n" + "AKIA" + "ABCDEFGHIJKLMNOP" + "\nИТОГ: брак")
        clean = runner.scrub(text)
        for secret in ("sk-ant-api03", "ghp_abc", "sk-proj-ABC", "AKIAABCD"):
            self.assertNotIn(secret, clean)
        for kept in ("scripts/a.py:3 граница.", "ANTHROPIC_API_KEY=[вычищено]", "PATH=/usr/bin", "ИТОГ: брак"):
            self.assertIn(kept, clean)

    def test_scrub_removes_whole_bearer_token(self):
        token = "Zx9" + "Qw7Lk" + "2Mn4Bv" + "8Cd3Fg5Hj1Rt6Yu0"
        clean = runner.scrub("Authorization: Bearer " + token + "\nконец")
        self.assertNotIn(token, clean)
        self.assertIn("Authorization", clean)
        self.assertIn("конец", clean)

    def test_scrub_auth_scheme_edges(self):
        short = "a" + "b" + "c"
        for scheme in ("Bearer", "Basic", "Token"):
            clean = runner.scrub("Authorization: " + scheme + " " + short)  # токен короче 4 знаков
            self.assertNotIn(short, clean)
            self.assertIn("Authorization", clean)
            long = "q" * 10 + "W" * 10
            self.assertNotIn(long, runner.scrub("Authorization: " + scheme + " " + long))
        # «Bearer» в конце строки: перевод строки не съедается, следующая строка цела
        clean = runner.scrub("Authorization: Bearer\nследующая строка")
        self.assertIn("\nследующая строка", clean)

    def test_scrub_removes_password_from_url_but_keeps_host_and_path(self):
        self.assertEqual(runner.scrub("origin\thttps://u:p4ss@github.com/x.git (fetch)"),
                         "origin\thttps://u:[вычищено]@github.com/x.git (fetch)")
        for plain in ("https://github.com/x.git", "https://u@github.com/x.git", "см. http://host:8080/a@b"):
            self.assertEqual(runner.scrub(plain), plain)

    def test_scrub_url_password_empty_name_and_at_sign_inside(self):
        self.assertEqual(runner.scrub("https://:secret@dev.azure.com/x"), "https://:[вычищено]@dev.azure.com/x")
        self.assertEqual(runner.scrub("https://u:p@ss@host/x"), "https://u:[вычищено]@host/x")

    def test_scrub_removes_google_and_gitlab_keys_but_not_bare_prefixes(self):
        google = "AIza" + "Sy" + "a" * 33
        gitlab = "glpat-" + "a" * 10 + "B" * 10
        clean = runner.scrub("g " + google + " l " + gitlab + " конец")
        self.assertNotIn(google, clean)
        self.assertNotIn(gitlab, clean)
        self.assertEqual(clean.count("[вычищено]"), 2)
        bare = "слово AIza и glpat- без хвоста"
        self.assertEqual(runner.scrub(bare), bare)

    def test_accept_takes_second_report_of_the_same_minute(self):
        """Ревью 14.12: «-2.md» по строке раньше «.md» — бралась не последняя приёмка."""
        run = self.writes(("2026-12-14-0509.md", "раньше"), ("2026-12-14-0510.md", "первая"),
                          ("2026-12-14-0510-2.md", "вторая"), ("2026-12-14-0510-3.md", "третья"))
        self.assertEqual(runner.accept(ROOT, self.wt, run=run)[1], "третья")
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
