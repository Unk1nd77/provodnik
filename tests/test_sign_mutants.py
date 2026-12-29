"""sign.py — подпись проверок: границы и тексты, на которых выживали мутанты (замер 14.12, 59 %).

Чистые части (misfit, new_file, next_card, agent_text, хранилище) — в процессе, хранилище подписей
перенаправлено во временную папку. Командная строка — отдельным процессом с заглушкой claude,
приспособление из tests/test_sign.py.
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
import sign  # noqa: E402
import test_sign  # noqa: E402  приспособление: заглушка claude в PATH, свой HOME


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        patcher = mock.patch.object(sign, "SIGNED", os.path.join(self.base, "signed"))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.p = os.path.join(self.base, "proj")
        os.makedirs(self.p)

    def put(self, rel, text):
        path = os.path.join(self.p, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)


class MisfitTest(unittest.TestCase):
    """pass — только по отчёту с итогом pass (или карточке); отчёт шага годится только своему шагу."""

    def test_verdict_must_allow_pass(self):
        self.assertIsNone(sign.misfit({"verdict": "pass"}, "pass"))
        self.assertIsNone(sign.misfit({"verdict": "card"}, "pass"))
        self.assertEqual(sign.misfit({"verdict": "return"}, "pass"),
                         "отчёт подписан с итогом «return», а записывается pass")
        self.assertEqual(sign.misfit({}, "pass"), "отчёт подписан с итогом «None», а записывается pass")
        for verdict in ("return", "pass", None):
            self.assertIsNone(sign.misfit({"verdict": verdict}, "return"), "возврат записывается по любому отчёту")

    def test_step_must_match(self):
        row = {"verdict": "pass", "step": "3"}
        self.assertIsNone(sign.misfit(row, "pass", "3"))
        self.assertIsNone(sign.misfit(row, "pass", 3), "шаг сравнивается строкой")
        self.assertIsNone(sign.misfit(row, "pass"), "без шага записи — не сверяется")
        self.assertIsNone(sign.misfit({"verdict": "pass"}, "pass", "4"), "отчёт без шага годится любому")
        self.assertEqual(sign.misfit(row, "pass", "4"), "отчёт подписан для шага 3, а записывается шаг 4")
        self.assertEqual(sign.misfit(dict(row, verdict="return"), "return", "4"),
                         "отчёт подписан для шага 3, а записывается шаг 4")


class StoreTest(Temp):
    def test_store_is_per_real_path(self):
        a = sign.store(self.p)
        self.assertEqual(os.path.dirname(a), sign.SIGNED)
        self.assertRegex(os.path.basename(a), r"^proj-[0-9a-f]{8}\.json$")
        other = os.path.join(self.base, "x", "proj")
        self.assertNotEqual(sign.store(other), a)
        link = os.path.join(self.base, "link")
        os.symlink(self.p, link)
        self.assertEqual(sign.store(link), a)

    def test_broken_or_foreign_store_means_nothing_signed(self):
        os.makedirs(sign.SIGNED)
        for text in ("не json", "[1, 2]", '"строка"'):
            with self.subTest(text=text):
                with open(sign.store(self.p), "w") as handle:
                    handle.write(text)
                self.assertEqual(sign.signatures(self.p), {})

    def test_stamp_records_who_when_verdict_cost_and_step(self):
        self.put("route/r.md", "ИТОГ: pass\n")
        sign.stamp(self.p, "route/r.md", "critic", "pass", 0.3)
        row = sign.signatures(self.p)["route/r.md"]
        self.assertEqual((row["role"], row["verdict"], row["cost"]), ("critic", "pass", 0.3))
        self.assertNotIn("step", row)
        self.assertRegex(row["date"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")
        sign.stamp(self.p, "route/r.md", "critic", "pass", step=7)
        self.assertEqual(sign.signatures(self.p)["route/r.md"]["step"], "7")
        with open(sign.store(self.p), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('"role": "critic"', text)
        self.assertIn('\n "route/r.md": {', text)  # отступ 1 — читает человек

    def test_stamp_keeps_other_files(self):
        self.put("a.md", "a\n")
        self.put("b.md", "b\n")
        sign.stamp(self.p, "a.md", "critic", "pass")
        sign.stamp(self.p, "b.md", "critic", "return")
        self.assertEqual(sorted(sign.signatures(self.p)), ["a.md", "b.md"])
        self.assertEqual(sign.verified(self.p, "a.md")["verdict"], "pass")

    def test_verified_needs_same_bytes(self):
        self.put("a.md", "a\n")
        self.assertIsNone(sign.verified(self.p, "a.md"))
        sign.stamp(self.p, "a.md", "critic", "pass")
        self.assertEqual(sign.verified(self.p, "a.md")["role"], "critic")
        self.put("a.md", "a!\n")
        self.assertIsNone(sign.verified(self.p, "a.md"))
        os.remove(os.path.join(self.p, "a.md"))
        self.assertIsNone(sign.verified(self.p, "a.md"))


class FilesTest(Temp):
    def test_new_file_numbers_from_two(self):
        folder = os.path.join(self.p, "route", "reviews")
        names = [sign.new_file(folder, "2026-12-14-0500-critic") for _ in range(3)]
        self.assertEqual(names, ["2026-12-14-0500-critic.md", "2026-12-14-0500-critic-2.md",
                                 "2026-12-14-0500-critic-3.md"])
        self.assertEqual(sign.new_file(folder, "x", ext=".json"), "x.json")
        self.assertEqual(sorted(os.listdir(folder))[0], "2026-12-14-0500-critic-2.md")

    def test_next_card_number_and_slug(self):
        self.assertEqual(sign.next_card(self.p, "Выбор базы данных!"), "route/decisions/001-выбор-базы-данных.md")
        self.put("route/decisions/009-старое.md", "x")
        self.put("route/decisions/заметки.md", "x")
        self.assertEqual(sign.next_card(self.p, "  --Очередь  задач--  "), "route/decisions/010-очередь-задач.md")
        self.assertEqual(sign.next_card(self.p, "!!!"), "route/decisions/010-reshenie.md")
        self.assertEqual(sign.next_card(self.p, "я" * 60), "route/decisions/010-" + "я" * 40 + ".md")

    def test_next_card_counts_only_three_digit_names(self):
        self.put("route/decisions/2026-12-14-заметки.md", "x")
        self.assertEqual(sign.next_card(self.p, "Очередь"), "route/decisions/001-очередь.md")
        self.put("route/decisions/009-старое.md", "x")
        self.assertEqual(sign.next_card(self.p, "Очередь"), "route/decisions/010-очередь.md")

    def test_agent_tools_from_front_matter(self):
        body, tools = sign.agent_text("critic")
        self.assertEqual(tools, ["Read", "Grep", "Glob"])
        self.assertFalse(body.startswith("---"))
        self.assertNotIn("name: critic", body)
        _, tools = sign.agent_text("code-reviewer")
        self.assertEqual(tools, ["Read", "Grep", "Glob", "Bash"])
        with mock.patch.object(sign, "ROOT", self.base):
            self.put("../agents/bare.md", "Просто текст без шапки.\n")
            self.assertEqual(sign.agent_text("bare"), ("Просто текст без шапки.\n", ["Read", "Grep", "Glob"]))


class CliTest(test_sign.Stand):
    def sign(self, *args):
        return self.script("sign.py", *args)

    def test_usage(self):
        for args in ((), ("run",), ("подписать", self.p)):
            with self.subTest(args=args):
                out = self.sign(*args)
                self.assertEqual((out.returncode, out.stdout.strip()), (1, sign.__doc__.strip()))

    def test_project_without_route_names_the_template(self):
        bare = os.path.join(self.base, "bare")
        os.makedirs(bare)
        out = self.sign("list", bare)
        self.assertEqual(out.returncode, 1)
        self.assertTrue(out.stdout.startswith(f"Не сделано: в {bare} нет ROUTE.md — сначала маршрут: прочитай "
                                              f"шаблон {test_sign.ROOT}/skills/provodnik/templates/ROUTE.md"))

    def test_run_messages(self):
        self.reply("ИТОГ: pass")
        out = self.sign("run", self.p, "кто-то", "--task", test_sign.TASK)
        self.assertEqual(out.stdout, "Не сделано: роль — одна из: code-reviewer, security-reviewer, auditor, "
                                     "critic, scout\n")
        out = self.sign("run", self.p, "critic", "--task", "коротко")
        self.assertTrue(out.stdout.startswith("Не сделано: нужно задание: --task <файл или текст>"))
        out = self.review("Всё хорошо.")
        self.assertEqual(out.stdout, "Не сделано: code-reviewer не написал последней строкой «ИТОГ: pass|return» — "
                                     "отчёт не принят, повтори\n")
        out = self.review("ИТОГ: return", frozen="2026-12-14T05:07")
        self.assertEqual((out.returncode, out.stdout),
                         (1, "code-reviewer: return. Отчёт: route/reviews/2026-12-14-0507-code-reviewer.md "
                             "(подписан; правка файла снимет подпись). Стоило $0.10.\n"))

    def test_prompt_asks_for_final_line_and_budget_option(self):
        self.reply("ИТОГ: pass")
        self.assertEqual(self.sign("run", self.p, "critic", "--task", test_sign.TASK, "--budget", "0.7").returncode, 0)
        argv = self.calls()[-1]["argv"]
        self.assertEqual(argv[argv.index("--max-budget-usd") + 1], "0.7")
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--output-format") + 1], "json")
        prompt = argv[argv.index("-p") + 1]
        self.assertIn(f"## Задание\nПроект: {self.p}\n\n{test_sign.TASK}\n\n## Ответ\n", prompt)
        self.assertIn("Самой последней строкой ответа напиши ровно «ИТОГ: pass»", prompt)
        self.assertIn("при любой находке CRITICAL или HIGH", prompt)

    def test_model_error_messages(self):
        self.reply("", raw="сломалось")
        out = self.sign("run", self.p, "critic", "--task", test_sign.TASK)
        self.assertEqual((out.returncode, out.stdout), (1, "Не сделано: critic не ответил: сломалось\n"))
        self.reply("", raw=json.dumps({"is_error": True, "result": "лимит"}))
        out = self.sign("run", self.p, "critic", "--task", test_sign.TASK)
        self.assertEqual(out.stdout, "Не сделано: critic завершился с ошибкой: лимит\n")
        self.reply("", raw=json.dumps({"result": None}))
        out = self.sign("run", self.p, "critic", "--task", test_sign.TASK)
        self.assertIn("не написал последней строкой", out.stdout, "пустой ответ — не отчёт")

    def test_list_and_verify_lines(self):
        self.review("ИТОГ: pass", frozen="2026-12-14T05:07")
        self.review("ИТОГ: return", frozen="2026-12-14T05:08")
        [first, second] = self.reports()
        with open(os.path.join(self.p, second), "a") as handle:
            handle.write("правка\n")
        out = self.sign("list", self.p)
        self.assertEqual((out.returncode, out.stdout),
                         (0, f"2026-12-14T05:07  code-reviewer      pass    {first} — подписан\n"
                             f"2026-12-14T05:08  code-reviewer      return  {second} — ИЗМЕНЁН после подписи или удалён\n"))
        out = self.sign("verify", self.p, first)
        self.assertEqual((out.returncode, out.stdout), (0, f"{first}: подписан (code-reviewer, 2026-12-14T05:07)\n"))
        out = self.sign("verify", self.p, second)
        self.assertEqual((out.returncode, out.stdout), (1, f"{second}: не подписан или изменён\n"))

    def test_damaged_rows_are_not_signed_and_listed_as_damaged(self):
        store_dir = os.path.join(self.home, ".provodnik", "signed")
        os.makedirs(store_dir, exist_ok=True)
        for name in ("a.md", "b.md"):
            with open(os.path.join(self.p, name), "w") as handle:
                handle.write(name)
        with mock.patch.object(sign, "SIGNED", store_dir):
            with open(sign.store(self.p), "w") as handle:
                json.dump({"a.md": "oops", "b.md": {"sha256": "x"}}, handle)
            self.assertIsNone(sign.verified(self.p, "a.md"))
            self.assertIsNone(sign.verified(self.p, "b.md"))
        out = self.sign("list", self.p)
        self.assertEqual((out.returncode, out.stdout),
                         (0, "a.md — запись подписи повреждена\nb.md — запись подписи повреждена\n"))
        self.assertNotIn("Traceback", out.stderr)

    def test_scout_prompt_and_card_verdict(self):
        self.reply("# Решение: база\n\n**Вердикт:** взять готовое\n**Работа:** выбор базы\n" + test_sign.CARD)
        out = self.sign("run", self.p, "scout", "--task", test_sign.TASK, "--step", "3")
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertTrue(out.stdout.startswith("scout: card. Отчёт: route/decisions/001-выбор-базы.md"), out.stdout)
        prompt = self.calls()[-1]["argv"][self.calls()[-1]["argv"].index("-p") + 1]
        self.assertIn("Верни только карточку решения по шаблону", prompt)
        self.assertNotIn("ИТОГ: pass", prompt)
        self.assertNotIn("step", json.dumps(self.signed_rows()), "карточка разведчика не привязана к шагу")

    def signed_rows(self):
        [store] = os.listdir(os.path.join(self.home, ".provodnik", "signed"))
        with open(os.path.join(self.home, ".provodnik", "signed", store)) as handle:
            return json.load(handle)


if __name__ == "__main__":
    unittest.main()
