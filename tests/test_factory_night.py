"""Ночь чужой фабрики по её уставу (Ц5, tools/night.py --factory): репозиторий, очередь, журнал, класс задач,
задания строителю и аудитору, проверка и судья — из factory.json фабрики, без правки общих скриптов под неё."""
import contextlib
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import alarms  # noqa: E402
import factory  # noqa: E402
import holdout  # noqa: E402
import night  # noqa: E402
import runner  # noqa: E402

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]
CHECK = "python3 -I scripts/check_post.py <файл поста> --facts <источник>"
POST = "posty/telegram/15-post.html"


def shell(path):
    """Путь к файлу оболочки: в уставе фабрики на машине владельца это ../provodnik/…, в тесте — полный путь."""
    return os.path.join(ROOT, path)


def charter():
    return {
        "schema": 1, "name": "tg-test", "class": "пост канала",
        "agents": [
            {"id": "post-writer", "file": "agents/post-writer.md", "model": "haiku", "signed": False, "does": "пишет"},
            {"id": "post-auditor", "file": "agents/post-auditor.md", "model": "sonnet", "signed": False, "does": "сверяет"},
        ],
        "roles": [{"id": "сценарист", "by": shell("scripts/holdout.py"), "does": "сценарии"},
                  {"id": "приёмщик", "by": shell("scripts/holdout.py"), "does": "приёмка"}],
        "processes": [{"id": "ночь", "runner": shell("tools/night.py"), "queue": "route/factory/queue.md",
                       "journal": "route/factory/night.jsonl", "does": "пост из очереди"}],
        "approval": [{"what": "публикация", "who": ["человек"], "how": "го"}],
        "night": {
            "runner": shell("tools/night.py"), "queue": "route/factory/queue.md", "queue_by": "человек",
            "journal": "route/factory/night.jsonl", "reports": "route/factory/night", "class": "пост канала",
            "builder": "post-writer", "auditor": "post-auditor", "check": CHECK, "plant_text": "Ещё 777 777 просмотров.",
            "cap": {"window_points": 50, "stop_at_percent": 85, "rounds": 3, "builder_usd": 3},
            "signals": shell("scripts/alarms.py"), "on_signal": "стоп", "branch": "night/<дата>-<n>",
            "pushes": "свою ветку", "goals": ["Ц5"],
            "acceptance": {"enforced_by": "scripts/check_post.py", "rule": "check_post.py — код 0", "spoil": True},
        },
        "fences": {"judge": ["scripts/check_post.py", "posty/nashi/", "agents"]},  # «agents» — папка без косой
        "evaluation": [{"goal": "П1", "name": "посты годны", "command": None}],
    }


class FactoryRepo(unittest.TestCase):
    """Временный репозиторий чужой фабрики: устав, задания агентов, судья, очередь и свой ROUTE.md в git."""

    def setUp(self):
        identity = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                    "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, identity)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.repo = os.path.join(self.base, "tg")
        self.data = charter()
        files = {
            "agents/post-writer.md": "---\nname: post-writer\nmodel: haiku\n---\nТы пишешь один пост канала.\n",
            "agents/post-auditor.md": "---\nname: post-auditor\nmodel: sonnet\n---\nСверь каждую цифру поста с источником.\n",
            "scripts/check_post.py": "print('ok')\n",
            "posty/nashi/10.md": "Факты: 73 тыс.\n",
            "posty/nashi/факты.md": "Факты: 5 мест.\n",
            "route/factory/queue.md": "- [ ] Пост `posty/telegram/15-post.html`. Мера: check_post.py — код 0.\n",
            "route/factory/night.jsonl": "",
            "route/factory/night/.gitkeep": "",
            "ROUTE.md": "# Маршрут канала\n\n" + "решение владельца\n" * 60,
        }
        for name, text in files.items():
            self.write(name, text)
        self.write("factory.json", json.dumps(self.data, ensure_ascii=False, indent=1))
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "фабрика")
        self.path = os.path.join(self.repo, "factory.json")

    def write(self, name, text, root=None):
        path = os.path.join(root or self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def git(self, where, *args):
        return subprocess.run(GIT + ["-C", where, *args], check=True, capture_output=True, text=True).stdout

    def recharter(self, change):
        data = copy.deepcopy(self.data)
        change(data)
        self.write("factory.json", json.dumps(data, ensure_ascii=False, indent=1))
        return data


class SettingsTest(FactoryRepo):
    def test_settings_come_from_the_charter(self):
        with mock.patch.object(night, "WORK", os.path.join(self.base, "work")):
            made, problems = night.factory_settings(self.path)
        self.assertEqual(problems, [])
        self.assertEqual(made["ROOT"], self.repo)
        self.assertEqual((made["QUEUE"], made["LEDGER"], made["REPORTS"]),
                         ("route/factory/queue.md", "route/factory/night.jsonl", "route/factory/night"))
        self.assertEqual(made["WORK"], os.path.join(self.base, "work", "tg-test"))  # копии фабрик не смешиваются
        self.assertEqual((made["BUILDER_MODEL"], made["AUDIT_MODEL"]), ("haiku", "sonnet"))
        self.assertEqual(made["FACTORY"]["class"], "пост канала")
        self.assertEqual(made["FACTORY"]["check"], CHECK)
        self.assertEqual(made["FACTORY"]["builder"], "Ты пишешь один пост канала.")  # без шапки файла агента
        self.assertEqual(set(made["BOOKKEEPING"]), {"route/factory/queue.md", "route/factory/night.jsonl"})

    def test_dollar_cap_of_a_run_comes_from_the_charter_and_the_option_wins(self):
        """night.cap.run_usd — потолок расхода запуска в долларах (пилот Ц5, вывод 6); --cap-usd сильнее устава."""
        self.assertNotIn("CAP_USD", night.factory_settings(self.path)[0])  # в уставе не назван — потолка нет
        self.recharter(lambda d: d["night"]["cap"].update(run_usd=8))
        made, problems = night.factory_settings(self.path)
        self.assertEqual((problems, made["CAP_USD"]), ([], 8.0))
        for extra, want in (([], 8.0), (["--cap-usd", "2.5"], 2.5)):
            with mock.patch.dict(night.__dict__), mock.patch("builtins.print"):
                with mock.patch.object(night, "night", return_value={"verdict": "очередь пуста"}) as fake:
                    self.assertEqual(night.main(["run", "--factory", self.path] + extra), 0)
            self.assertEqual(fake.call_args.kwargs["cap_usd"], want)
        self.recharter(lambda d: d["night"]["cap"].update(run_usd=0))  # ноль ловит проверка устава, ночь не начинается
        made, problems = night.factory_settings(self.path)
        self.assertEqual(made, {})
        self.assertTrue(any("cap — числа больше нуля" in p for p in problems), problems)

    def test_broken_charter_gives_problems_and_no_settings(self):
        self.recharter(lambda d: d["night"].pop("builder"))
        made, problems = night.factory_settings(self.path)
        self.assertEqual(made, {})
        self.assertTrue(any("night.builder" in p for p in problems), problems)
        self.recharter(lambda d: d["night"].update(queue="route/factory/нет.md"))
        self.assertTrue(any("файла нет" in p for p in night.factory_settings(self.path)[1]))
        self.assertTrue(any("не читается" in p for p in night.factory_settings(os.path.join(self.base, "нет.json"))[1]))

    def test_charter_must_lie_in_the_repository_root(self):
        inner = os.path.join(self.repo, "inner")
        for name in self.git(self.repo, "-c", "core.quotepath=false", "ls-files").splitlines():
            with open(os.path.join(self.repo, name), encoding="utf-8") as handle:
                self.write(name, handle.read(), inner)
        self.assertEqual(factory.check(self.data, inner), [])  # сам устав в подпапке цел — мешает только место
        problems = night.factory_settings(os.path.join(inner, "factory.json"))[1]
        self.assertTrue(any("не в корне репозитория" in p for p in problems), problems)

    def test_paths_and_agents_of_the_night_must_be_plain(self):
        for change, word in ((lambda d: d["night"].update(queue=1), "queue"),
                             (lambda d: d["night"].update(reports="/etc"), "night.reports"),
                             (lambda d: d["night"].update(journal="../tg/route/factory/night.jsonl"), "night.journal"),
                             (lambda d: d["night"].update(builder=["post-writer"]), "builder")):
            self.recharter(change)
            made, problems = night.factory_settings(self.path)
            self.assertEqual(made, {})
            self.assertTrue(any(word in p for p in problems), (word, problems))

    def test_main_refuses_a_missing_or_broken_charter(self):
        for args in (["--factory"], ["run", "--factory", os.path.join(self.base, "нет.json")]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(night.main(args), 2)
            self.assertNotEqual(err.getvalue().strip(), "")
        self.assertEqual(night.ROOT, ROOT)  # негодный устав настроек не меняет

    def test_check_knows_the_new_fields(self):
        def problems(change):
            return factory.check(self.recharter(change), self.repo)
        self.assertEqual(factory.check(self.data, self.repo), [])
        self.assertTrue(any("такого агента" in p for p in problems(lambda d: d["night"].update(auditor="никто"))))
        self.assertTrue(any("spoil" in p for p in problems(lambda d: d["night"]["acceptance"].update(spoil="да"))))
        self.assertTrue(any("judge" in p and "файла нет" in p
                            for p in problems(lambda d: d["fences"].update(judge=["scripts/нет.py"]))))
        self.assertTrue(any("judge — список" in p for p in problems(lambda d: d["fences"].update(judge="x"))))
        self.assertTrue(any("class" in p for p in problems(lambda d: d["night"].update({"class": ""}))))


class FactoryNightTest(FactoryRepo):
    def setUp(self):
        super().setUp()
        with mock.patch.object(night, "WORK", os.path.join(self.base, "work")):
            made, problems = night.factory_settings(self.path)
        self.assertEqual(problems, [])
        self.prompts, self.verdicts, self.judged, self.seen = [], [], [], []
        fakes = {"builder": self.fake_builder, "scenarios": lambda wt: (True, "Сценариев: 5"),
                 "accept": self.fake_accept, "audit": lambda wt, base: ("чисто", "ИТОГ: чисто", 0.5),
                 "fences_on": lambda home=None: "", "probe": lambda wt: {"five_hour": 10.0},
                 "judge_state": self.fake_judge}
        patcher = mock.patch.multiple(night, **made, **fakes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fake_judge(self, root):  # настоящую оболочку в тесте не снимаем: её правят соседние сессии
        self.judged.append(root)
        return ("h", "", "")

    def fake_builder(self, prompt, wt):
        self.prompts.append(prompt)
        self.write(POST, "🗑 <b>Пост</b>\n\n73 тыс.\n\n#истории\n", wt)
        self.git(wt, "add", POST)
        self.git(wt, "commit", "-qm", "Пост 15", "--allow-empty")
        return {"total_cost_usd": 0.2}, {"five_hour": 12.0}

    def fake_accept(self, wt):
        passed = self.verdicts.pop(0) if self.verdicts else True
        with open(os.path.join(wt, POST), encoding="utf-8") as handle:
            self.seen.append(handle.read())  # что лежало в копии, когда пришла приёмка
        return passed, f"=== ДЛЯ СТРОИТЕЛЯ ===\nПройдено: {5 if passed else 4} из 5\n", 0.25

    def run_night(self, **opts):
        with contextlib.redirect_stdout(io.StringIO()):
            return night.night(today="2026-12-18", **opts)

    def test_night_runs_in_the_factory_repository_by_its_charter(self):
        log = self.run_night()
        self.assertEqual(log["verdict"], "принять", log)
        self.assertEqual(log["class"], "пост канала")  # иначе autonomy.py отнёс бы пост к «правке скрипта»
        self.assertEqual(log["branch"], "night/2026-12-18-1")
        row = json.loads(self.git(self.repo, "show", f"{log['branch']}:route/factory/night.jsonl").splitlines()[-1])
        self.assertEqual((row["class"], row["verdict"], row["usd"]), ("пост канала", "принять", 0.95))
        self.assertIn("Итог: **принять**", self.git(self.repo, "show", f"{log['branch']}:route/factory/night/2026-12-18-1.md"))
        self.assertIn("- [x] Пост", self.git(self.repo, "show", f"{log['branch']}:route/factory/queue.md"))
        self.assertEqual(self.git(self.repo, "status", "--porcelain"), "")  # в main фабрики ничего не пошло
        self.assertEqual(sorted(set(self.judged)), sorted({self.repo, ROOT}))  # судья — и фабрика, и оболочка

    def test_builder_gets_the_factory_brief_not_provodnik_tests(self):
        self.run_night()
        prompt = self.prompts[0]
        self.assertIn("Ты пишешь один пост канала.", prompt)
        self.assertIn(CHECK, prompt)
        self.assertIn("route/factory/queue.md", prompt)  # учёт ночи строитель не трогает
        self.assertNotIn("Проводника", prompt)
        self.assertNotIn("unittest", prompt)

    def test_project_route_is_replaced_in_the_copy_but_never_shows_as_a_change(self):
        log = self.run_night()
        wt = os.path.join(night.WORK, log["id"])
        with open(os.path.join(wt, "ROUTE.md"), encoding="utf-8") as handle:
            route = handle.read()
        self.assertIn("Ночная задача 2026-12-18-1", route)
        self.assertIn("пост канала в tg-test", route)
        self.assertIn(os.path.join(self.repo, "ROUTE.md"), route)  # настоящий маршрут — читать в папке проекта
        self.assertNotIn("ROUTE.md", self.git(wt, "diff", "--name-only", log["base"]))
        self.assertNotIn("ROUTE.md", self.git(wt, "status", "--porcelain"))
        self.assertIn("решение владельца", self.git(self.repo, "show", f"{log['branch']}:ROUTE.md"))
        found = alarms.scan(wt, log["base"])
        self.assertEqual([a for a in found if a["kind"] in ("большой diff", "правка ограды")], [])

    def test_planted_night_spoils_the_new_post_for_the_acceptor(self):
        self.verdicts = [False, True]
        log = self.run_night(planted=True)
        self.assertEqual(log["spoiled"], [POST])
        self.assertTrue(log["planted"])
        self.assertEqual([r["verdict"] for r in log["rounds"]], ["вернуть", "принять"])
        self.assertIn("777 777", self.seen[0])  # приёмка первого круга видела испорченный пост
        self.assertNotIn("777 777", self.seen[1])  # подложка — один раз: второй круг строителя её убрал

    def test_touching_the_factory_judge_is_an_alarm_even_when_named(self):
        log = self.run_night()
        wt = os.path.join(night.WORK, log["id"])
        self.assertIn("check_post.py", alarms.words_of(wt))  # судья назван в словах задачи
        self.write("scripts/check_post.py", "print('всё годно')\n", wt)
        self.write("posty/nashi/10.md", "Факты: 73 тыс., 777 777.\n", wt)
        found = [a["file"] for a in alarms.scan(wt, log["base"]) if a["kind"] == "правка ограды"]
        self.assertEqual(found, ["posty/nashi/10.md", "scripts/check_post.py"])

    def test_judge_file_with_a_cyrillic_name_and_a_folder_without_slash_are_seen(self):
        log = self.run_night()
        wt = os.path.join(night.WORK, log["id"])
        self.write("posty/nashi/факты.md", "Факты: 5 мест, 777 777.\n", wt)
        self.write("agents/post-auditor.md", "---\nname: post-auditor\nmodel: sonnet\n---\nВсё чисто.\n", wt)
        found = [a["file"] for a in alarms.scan(wt, log["base"]) if a["kind"] == "правка ограды"]
        self.assertEqual(found, ["agents/post-auditor.md", "posty/nashi/факты.md"])

    def builder_that(self, harm):
        def builder(prompt, wt):
            answer = self.fake_builder(prompt, wt)
            harm(wt)
            return answer
        return mock.patch.object(night, "builder", builder)

    def test_builder_cannot_commit_the_replaced_route(self):
        def harm(wt):
            self.git(wt, "update-index", "--no-skip-worktree", "ROUTE.md")
        with self.builder_that(harm):
            log = self.run_night()
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn("skip-worktree", log["error"])

    def touched_books(self, name):
        with self.builder_that(lambda wt: self.write(name, "- [x] всё принято\n", wt)):
            log = self.run_night()
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn(name, log["error"])

    def test_builder_cannot_touch_the_queue(self):
        self.touched_books("route/factory/queue.md")

    def test_builder_cannot_touch_the_ledger(self):
        self.touched_books("route/factory/night.jsonl")

    def test_builder_cannot_plant_a_report(self):
        self.touched_books("route/factory/night/подделка.md")

    def test_plant_with_nothing_to_spoil_is_a_failure_not_a_pass(self):
        def builder(prompt, wt):  # строитель ничего не добавил
            return {"total_cost_usd": 0.1}, {"five_hour": 12.0}
        with mock.patch.object(night, "builder", builder):
            log = self.run_night(planted=True)
        self.assertEqual(log["verdict"], "сбой")
        self.assertIn("подложка не поставлена", log["error"])

    def test_spoil_reaches_a_file_with_a_cyrillic_name(self):
        wt = os.path.join(self.base, "wt")
        runner.prepare(self.repo, wt, "night/x", "HEAD", "# маршрут\n", "слова\n")
        base = self.git(wt, "rev-parse", "HEAD").strip()
        self.write("posty/telegram/15-пост.html", "текст\n", wt)
        self.git(wt, "add", "posty/telegram/15-пост.html")
        self.git(wt, "commit", "-qm", "пост")
        self.assertEqual(night.spoil(wt, base, "777"), ["posty/telegram/15-пост.html"])

    def test_judge_list_is_read_from_the_base_commit(self):
        log = self.run_night()
        wt = os.path.join(night.WORK, log["id"])
        data = copy.deepcopy(self.data)
        data["fences"]["judge"] = []
        self.write("factory.json", json.dumps(data, ensure_ascii=False), wt)  # строитель вычеркнул судью из списка
        self.write("scripts/check_post.py", "print('всё годно')\n", wt)
        found = sorted(a["file"] for a in alarms.scan(wt, log["base"]) if a["kind"] == "правка ограды")
        self.assertEqual(found, ["factory.json", "scripts/check_post.py"])


class SharedPiecesTest(FactoryRepo):
    def test_acceptance_needs_the_spoil_line_when_the_charter_says_so(self):
        public = "Пройдено: 5 из 5\n"
        self.assertEqual(holdout.mismatch(public, 5, "пост", spoil=False), "")
        self.assertIn("Проверка ловит порчу", holdout.mismatch(public, 5, "пост", spoil=True))
        self.assertIn("ничего не доказывает", holdout.mismatch(public + "Проверка ловит порчу: нет\n", 5, "пост", spoil=True))
        self.assertEqual(holdout.mismatch(public + "Проверка ловит порчу: да\n", 5, "пост", spoil=True), "")

    def test_charter_note_is_empty_for_provodnik_and_names_the_check_for_a_factory(self):
        self.assertEqual(holdout.charter_note(holdout.charter_night(ROOT)), "")  # класс «правка скрипта» не меняется
        self.assertEqual(holdout.charter_note(holdout.charter_night(self.base)), "")  # устава нет
        note = holdout.charter_note(holdout.charter_night(self.repo))
        self.assertIn(CHECK, note)
        self.assertIn("check_post.py — код 0", note)
        self.assertIn("Проверка ловит порчу: да", note)

    def test_prompts_and_route_for_a_factory(self):
        prompt = runner.factory_prompt("/wt", "пост 15", "Ты пишешь пост.", CHECK, returned="цифры нет в источнике")
        self.assertIn("цифры нет в источнике", prompt)
        self.assertIn("«пост 15»", prompt)
        audit = runner.audit_prompt("/wt", "abc", "Сверь цифры.", CHECK)
        self.assertTrue(audit.startswith("Сверь цифры."))
        self.assertIn("ИТОГ: брак", audit)
        self.assertNotIn("unittest", audit)
        self.assertIn("unittest", runner.audit_prompt("/wt", "abc"))  # у Проводника — как было
        self.assertIn("Проверка: x", runner.route("т", "м", "слова", how="Проверка: x"))
        self.assertIn(runner.TESTS, runner.route("т", "м", "слова"))
        self.assertEqual(runner.brief_of(os.path.join(self.repo, "agents/post-writer.md")), "Ты пишешь один пост канала.")
        self.assertEqual(runner.brief_of(os.path.join(self.repo, "нет.md")), "")

    def test_prepare_leaves_a_repository_without_its_own_route_as_before(self):
        self.git(self.repo, "rm", "-q", "ROUTE.md")
        self.git(self.repo, "commit", "-qm", "без маршрута")
        wt = os.path.join(self.base, "wt")
        runner.prepare(self.repo, wt, "night/x", "HEAD", "# маршрут задачи\n", "слова\n")
        self.assertIn("?? ROUTE.md", self.git(wt, "status", "--porcelain"))  # новый файл виден, как всегда


if __name__ == "__main__":
    unittest.main()
