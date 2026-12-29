"""holdout.py — судья ночей: границы вердикта и разбор, на которых выживали мутанты (замер 14.12, 54 %).

Отдельный файл от tests/test_holdout.py, чтобы не пересекаться с правкой mismatch в работе. Логика вердикта —
в процессе (mismatch, count, folder); приёмка и командная строка — отдельным процессом с заглушкой claude,
приспособление из tests/test_holdout.py.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import holdout  # noqa: E402
import test_holdout  # noqa: E402  приспособление: заглушка claude в PATH, свой HOME


class MismatchTest(unittest.TestCase):
    """Принять можно, только если N + K = M, M — число сценариев и K не больше половины."""

    def why(self, public, total=4):
        return holdout.mismatch(public, total)

    def test_all_passed_or_named_unchecked_is_fine(self):
        for public in ("Пройдено: 4 из 4", "Пройдено:4 из 4", "Пройдено:  4  из  4",
                       "Пройдено: 2 из 4\nНе проверено: 2", "Пройдено: 3 из 4\nНе проверено:1",
                       "Пройдено: 4 из 4\nНе проверено: 0"):
            with self.subTest(public=public):
                self.assertEqual(self.why(public), "")

    def test_missing_count_line(self):
        for public in ("", "Вердикт: принять", "Пройдено 4 из 4", "пройдено: 4 из 4", "Пройдено: четыре из 4"):
            with self.subTest(public=public):
                self.assertEqual(self.why(public), "нет строки «Пройдено: N из M»")

    def test_count_must_match_the_scenarios(self):
        self.assertEqual(self.why("Пройдено: 3 из 3"), "посчитано 3 сценариев, а их 4")
        self.assertEqual(self.why("Пройдено: 5 из 5"), "посчитано 5 сценариев, а их 4")
        self.assertEqual(self.why("Пройдено: 5 из 5", total=5), "")

    def test_failed_scenarios_return_the_work(self):
        self.assertEqual(self.why("Пройдено: 3 из 4"), "пройдено 3 из 4, не проверено 0 — остальные провалены")
        self.assertEqual(self.why("Пройдено: 1 из 4\nНе проверено: 2"),
                         "пройдено 1 из 4, не проверено 2 — остальные провалены")
        self.assertEqual(self.why("Пройдено: 0 из 4\nНе проверено: 0"),
                         "пройдено 0 из 4, не проверено 0 — остальные провалены")

    def test_unchecked_at_most_half(self):
        self.assertEqual(self.why("Пройдено: 2 из 4\nНе проверено: 2"), "")  # ровно половина — можно
        self.assertEqual(self.why("Пройдено: 1 из 4\nНе проверено: 3"), "не проверено 3 из 4 — больше половины")
        self.assertEqual(self.why("Пройдено: 2 из 5\nНе проверено: 3", total=5),
                         "не проверено 3 из 5 — больше половины")
        self.assertEqual(self.why("Пройдено: 3 из 5\nНе проверено: 2", total=5), "")

    def test_first_count_line_wins(self):
        """Строка счёта — первая в части для строителя; цитата ниже её не подменяет."""
        self.assertEqual(self.why("Пройдено: 4 из 4\n> было: Пройдено: 1 из 4"), "")
        self.assertIn("остальные провалены", self.why("Пройдено: 1 из 4\nпотом: Пройдено: 4 из 4"))

    def test_count_above_the_total_is_rejected(self):
        self.assertEqual(self.why("Пройдено: 5 из 4"), "пройдено 5 и не проверено 0 не дают 4")
        self.assertEqual(self.why("Пройдено: 3 из 4\nНе проверено: 2"), "пройдено 3 и не проверено 2 не дают 4")
        self.assertEqual(self.why("Пройдено: 2 из 4\nНе проверено: 2"), "")


    def test_test_is_asked_by_word_not_by_part_of_another(self):
        """«Аттестация» — не просьба о тесте; «тест», его формы и «протестировать» — просьба."""
        public = "Пройдено: 4 из 4"
        for words in ("Аттестация сотрудников: список в CSV", "Замесить тесто", "Протестантские праздники"):
            with self.subTest(words=words):
                self.assertEqual(holdout.mismatch(public, 4, words), "")
        for words in ("добавь тест", "Тесты на вход", "без теста не принимать", "покрой тестом",
                      "протестировать вход", "Протестируй вход", "нужен юнит-тест"):
            with self.subTest(words=words):
                self.assertIn("задача просит тест", holdout.mismatch(public, 4, words))


class FolderAndCountTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        patcher = mock.patch.object(holdout, "HOLDOUT", os.path.join(self.base, "holdout"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_folder_is_name_and_path_print(self):
        a, b = os.path.join(self.base, "x", "proj"), os.path.join(self.base, "y", "proj")
        fa, fb = holdout.folder(a), holdout.folder(b)
        self.assertNotEqual(fa, fb)  # одноимённые проекты в разных папках не делят сценарии
        self.assertRegex(os.path.basename(fa), r"^proj-[0-9a-f]{8}$")
        self.assertEqual(os.path.dirname(fa), holdout.HOLDOUT)
        self.assertEqual(holdout.scenarios_path(a), os.path.join(fa, "scenarios.md"))
        os.makedirs(a)
        link = os.path.join(self.base, "link")
        os.symlink(a, link)
        self.assertEqual(holdout.folder(link), fa)  # по настоящему пути

    def test_count_only_second_level_headings(self):
        project = os.path.join(self.base, "p")
        os.makedirs(holdout.folder(project))
        self.assertEqual(holdout.count(project), 0)
        with open(holdout.scenarios_path(project), "w", encoding="utf-8") as handle:
            handle.write("# Сценарии\n## Первый\nтекст ## не заголовок\n### подзаголовок\n##Слитно\n## Второй\n")
        self.assertEqual(holdout.count(project), 2)

    def test_count_skips_headings_inside_code_blocks(self):
        project = os.path.join(self.base, "p")
        os.makedirs(holdout.folder(project))
        for text, expected in (
                ("## Один\n```\n## комментарий\n```\n", 1),
                ("## Один\n  ```sh\n## комментарий\n  ```\n## Два\n```\n## ещё\n```\n## Три\n", 3),
                ("## Один\n````md\n```\n## комментарий\n```\n````\n## Два\n", 2),
                ("## Один\n```не блок``` в строке\n## Два\n```\nкод\n```\n", 2),
                ("## Один\n```\nне закрыт\n## Два\n", 2)):
            with self.subTest(text=text):
                with open(holdout.scenarios_path(project), "w", encoding="utf-8") as handle:
                    handle.write(text)
                self.assertEqual(holdout.count(project), expected)


class AcceptVerdictTest(test_holdout.Stand):
    """Вердикт берётся только из части для строителя, словом «принять», и проверяется счётом."""

    def accept(self, public, *args):
        self.reply(test_holdout.acceptor_reply(public))
        return self.holdout("accept", self.p, *args)

    def test_verdict_word_spacing_and_case(self):
        self.scenarios(test_holdout.SECRET)
        for public, code in (("Вердикт: принять\nПройдено: 1 из 1\n", 0), ("вердикт:ПРИНЯТЬ\nПройдено: 1 из 1\n", 0),
                             ("Вердикт: вернуть\nПройдено: 1 из 1\n", 1), ("Пройдено: 1 из 1\n", 1),
                             ("Вердикт принять\nПройдено: 1 из 1\n", 1)):
            with self.subTest(public=public):
                out = self.accept(public)
                self.assertEqual(out.returncode, code, out.stdout)
                self.assertIn("Приёмка: " + ("принять" if code == 0 else "вернуть") + ", пройдено 1 из 1. "
                              "Отчёт для строителя: route/acceptance/", out.stdout)

    def test_return_report_keeps_counts_and_reason(self):
        self.scenarios(test_holdout.SECRET + "## Сценарий 2: выйти\n")
        out = self.accept("Вердикт: принять\nПройдено: 1 из 2\n")
        self.assertEqual(out.returncode, 1)
        [report] = self.acceptance()
        with open(report, encoding="utf-8") as handle:
            text = handle.read()
        self.assertTrue(text.startswith("# Приёмка по скрытым сценариям\n\nВердикт: принять\nПройдено: 1 из 2\n"))
        self.assertTrue(text.endswith("Вердикт «принять» не засчитан: пройдено 1 из 2, не проверено 0 — "
                                      "остальные провалены.\n"))

    def test_returned_count_line_without_numbers_in_output(self):
        self.scenarios(test_holdout.SECRET)
        out = self.accept("Вердикт: вернуть\nНе прошло: всё\n")
        self.assertEqual(out.returncode, 1)
        self.assertIn("Приёмка: вернуть. Отчёт для строителя: route/acceptance/", out.stdout)
        self.assertIn("Стоило $0.20.", out.stdout)


class CliTest(test_holdout.Stand):
    def test_usage_and_unknown_command(self):
        for args in ((), ("count",), ("удалить", self.p), ("count", self.p, "лишний")):
            with self.subTest(args=args):
                out = self.holdout(*args)
                self.assertEqual((out.returncode, out.stdout.strip()), (1, holdout.__doc__.strip()))

    def test_project_without_route(self):
        bare = os.path.join(self.base, "bare")
        os.makedirs(bare)
        out = self.holdout("count", bare)
        self.assertEqual((out.returncode, out.stdout), (1, f"Не сделано: в {bare} нет ROUTE.md\n"))

    def test_count_prints_number_only(self):
        self.scenarios(test_holdout.SECRET + "## Сценарий 2: выйти\n")
        out = self.holdout("count", self.p)
        self.assertEqual((out.returncode, out.stdout), (0, "Скрытых сценариев: 2.\n"))

    def test_options_are_read_as_pairs(self):
        """--budget 5 уходит в claude как предел; одиночный хвост «--x» без значения — не опция, а аргумент."""
        self.scenarios(test_holdout.SECRET)
        self.reply(test_holdout.acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        self.assertEqual(self.holdout("accept", self.p, "--budget", "5").returncode, 0)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "5")
        self.assertEqual(self.holdout("accept", self.p, "--budget").returncode, 1)  # три аргумента — справка



class WriteMessagesTest(test_holdout.Stand):
    """holdout.py write: задание сценаристу, его права и что видит строитель."""

    def argv(self):
        return self.calls()[-1]["argv"]

    def arg(self, name):
        argv = self.argv()
        return argv[argv.index(name) + 1]

    def test_writer_call_prompt_and_output(self):
        self.reply("Записал.")
        out = self.holdout("write", self.p, add=test_holdout.SECRET)
        self.assertEqual(out.returncode, 0, out.stdout)
        folder = holdout_folder(self)
        self.assertEqual(out.stdout, "Скрытых сценариев: 1 (добавлено 1). Текст строителю не показывается. "
                                     "Стоило $0.20.\nЧеловек может прочитать их сам: open "
                                     f"{folder}/scenarios.md\n")
        self.assertEqual((self.arg("--model"), self.arg("--output-format"), self.arg("--max-budget-usd")),
                         ("sonnet", "json", "2"))
        self.assertEqual(self.arg("--allowedTools"), "Read,Grep,Glob,Write,Edit")
        self.assertEqual(self.arg("--plugin-dir"), test_holdout.ROOT)
        self.assertEqual(self.calls()[-1]["role"], "сценарист")
        prompt = self.arg("-p")
        with open(os.path.join(test_holdout.ROOT, "prompts", "scenario-writer.md"), encoding="utf-8") as handle:
            self.assertTrue(prompt.startswith(handle.read()))
        self.assertIn(f"\n\n## Задание\nПроект: {self.p}\nФайл сценариев: {folder}/scenarios.md\n"
                      "Сценариев уже есть: 0.\nСлов человека отдельно нет: бери ROUTE.md.\n", prompt)
        self.reply("Ещё.")
        out = self.holdout("write", self.p, "--budget", "0.5", add="## Второй\n")
        self.assertIn("(добавлено 1)", out.stdout)
        self.assertIn("Сценариев уже есть: 1.\n", self.arg("-p"))
        self.assertEqual(self.arg("--max-budget-usd"), "0.5")

    def test_words_reach_the_prompt_from_absolute_path(self):
        words = os.path.join(self.base, "words.md")
        with open(words, "w", encoding="utf-8") as handle:
            handle.write("\n  Хочу видеть кабинет.  \n")
        self.reply("Записал.")
        self.assertEqual(self.holdout("write", self.p, "--words", words, add=test_holdout.SECRET).returncode, 0)
        self.assertIn("Слова человека:\n\nХочу видеть кабинет.\n", self.arg("-p"))
        out = self.holdout("write", self.p, "--words", "нет.md", add="## x\n")
        self.assertEqual(out.stdout, "Не сделано: файл со словами человека пустой или не найден: нет.md\n")

    def test_writer_that_adds_nothing_is_quoted(self):
        self.reply("  " + "я" * 400 + "конец  ")
        out = self.holdout("write", self.p)
        self.assertEqual(out.returncode, 1)
        self.assertEqual(out.stdout, "Не сделано: сценарист ничего не записал. Его ответ: "
                                     + ("я" * 400 + "конец")[-300:] + "\n")

    def test_model_failure_messages(self):
        self.reply("", raw="не json")
        out = self.holdout("write", self.p, add=test_holdout.SECRET)
        self.assertEqual(out.stdout, "Не сделано: сценарист не ответил: не json\n")
        self.reply("", raw=json.dumps({"is_error": True, "result": "лимит"}))
        out = self.holdout("write", self.p, add=test_holdout.SECRET)
        self.assertEqual(out.stdout, "Не сделано: сценарист завершился с ошибкой: лимит\n")


class AcceptMessagesTest(test_holdout.Stand):
    def arg(self, name):
        argv = self.calls()[-1]["argv"]
        return argv[argv.index(name) + 1]

    def test_acceptor_call_prompt_and_output(self):
        self.scenarios(test_holdout.SECRET)
        self.reply(test_holdout.acceptor_reply("Вердикт: принять\nПройдено: 1 из 1\n"))
        out = self.holdout("accept", self.p)
        self.assertEqual(out.returncode, 0, out.stdout)
        folder = holdout_folder(self)
        [report] = self.acceptance()
        name = os.path.basename(report)
        self.assertRegex(name, r"^\d{4}-\d\d-\d\d-\d{4}\.md$")
        self.assertEqual(out.stdout, f"Приёмка: принять, пройдено 1 из 1. Отчёт для строителя: route/acceptance/{name}. "
                                     f"Стоило $0.20.\nПолный отчёт для человека: open {folder}/runs/{name}\n")
        self.assertTrue(os.path.isfile(os.path.join(folder, "runs", name)))
        self.assertEqual((self.arg("--max-budget-usd"), self.arg("--allowedTools")), ("3", "Read,Grep,Glob,Bash"))
        self.assertEqual(self.calls()[-1]["role"], "приёмщик")
        prompt = self.arg("-p")
        with open(os.path.join(test_holdout.ROOT, "prompts", "acceptor.md"), encoding="utf-8") as handle:
            self.assertTrue(prompt.startswith(handle.read()))
        self.assertTrue(prompt.endswith(f"\n\n## Задание\nПроект: {self.p}\nФайл сценариев: {folder}/scenarios.md\n"
                                        "Сценариев: 1.\n"))
        row = signed_row(self, f"route/acceptance/{name}")
        self.assertEqual((row["role"], row["verdict"]), ("приёмщик", "pass"))

    def test_refusals(self):
        out = self.holdout("accept", self.p)
        self.assertEqual(out.stdout, "Не сделано: скрытых сценариев нет — сначала holdout.py write\n")
        self.scenarios(test_holdout.SECRET)
        self.reply("только полный отчёт, без черты")
        out = self.holdout("accept", self.p)
        self.assertEqual(out.stdout, "Не сделано: приёмщик не отделил часть для строителя — отчёт не сохранён, "
                                     "повтори приёмку\n")

    def test_return_is_signed_return(self):
        self.scenarios(test_holdout.SECRET)
        self.reply(test_holdout.acceptor_reply("Вердикт: вернуть\nПройдено: 0 из 1\n"))
        self.assertEqual(self.holdout("accept", self.p).returncode, 1)
        [report] = self.acceptance()
        self.assertEqual(signed_row(self, "route/acceptance/" + os.path.basename(report))["verdict"], "return")


def holdout_folder(stand):
    [folder] = stand.folders()
    return folder


def signed_row(stand, rel):
    signed = os.path.join(stand.home, ".provodnik", "signed")
    [store] = os.listdir(signed)
    with open(os.path.join(signed, store), encoding="utf-8") as handle:
        return json.load(handle)[rel]


if __name__ == "__main__":
    unittest.main()
