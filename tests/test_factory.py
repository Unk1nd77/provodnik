"""Устав фабрики (factory.json, scripts/factory.py): схема, файлы на месте, роли совпадают с кодом оболочки."""
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import factory  # noqa: E402


class OwnCharterTest(unittest.TestCase):
    def setUp(self):
        self.data = factory.load()

    def test_provodnik_charter_is_whole(self):
        self.assertEqual(factory.check(self.data), [])

    def broken(self, change):
        data = copy.deepcopy(self.data)
        change(data)
        return factory.check(data)

    def test_signed_roles_follow_sign_py(self):
        def unsign(d):
            next(a for a in d["agents"] if a["id"] == "scout")["signed"] = False
        self.assertTrue(any("sign.ROLES" in p for p in self.broken(unsign)))

    def test_model_follows_agent_file(self):
        def remodel(d):
            d["agents"][0]["model"] = "haiku"
        self.assertTrue(any("в файле model" in p for p in self.broken(remodel)))

    def test_missing_file_and_unknown_approver(self):
        def lose(d):
            d["processes"][0]["doc"] = "skills/provodnik/нет.md"
            d["approval"][0]["who"] = ["незнакомец"]
        problems = self.broken(lose)
        self.assertTrue(any("файла нет" in p for p in problems), problems)

    def test_unknown_approver_is_named(self):
        def stray(d):
            d["approval"][0]["who"] = ["незнакомец"]
        self.assertTrue(any("кто это — незнакомец" in p for p in self.broken(stray)))

    def test_all_five_goals_and_their_scripts(self):
        def drop(d):
            d["evaluation"] = [g for g in d["evaluation"] if g["goal"] != "Ц3"]
        self.assertTrue(any("нужны Ц1" in p for p in self.broken(drop)))

        def script(d):
            d["evaluation"][0]["command"] = "python3 scripts/нет.py"
        self.assertTrue(any("scripts/нет.py — файла нет" in p for p in self.broken(script)))

    def test_schema_and_duplicates(self):
        self.assertTrue(any("schema" in p for p in self.broken(lambda d: d.update(schema=2))))

        def twice(d):
            d["agents"].append(dict(d["agents"][0]))
        self.assertTrue(any("повторы architect" in p for p in self.broken(twice)))
        self.assertEqual(factory.check([]), ["устав — не объект JSON"])


class NightSectionTest(unittest.TestCase):
    """Раздел «ночь»: очередь, потолок, сигналы, кто пушит — и потолок совпадает с tools/night.py."""

    setUp = OwnCharterTest.setUp
    broken = OwnCharterTest.broken

    def test_night_section_is_present_and_whole(self):
        self.assertIn("night", self.data)
        self.assertEqual(factory.check_night(self.data["night"], factory.ROOT, {"человек"}), [])

    def test_cap_must_match_the_runner(self):
        def raise_cap(d):
            d["night"]["cap"]["window_points"] = 500
        self.assertTrue(any("CAP = 50" in p for p in self.broken(raise_cap)))

    def test_night_never_targets_main_and_names_who_pushes(self):
        def to_main(d):
            d["night"]["branch"] = "main"
            del d["night"]["pushes"]
        problems = self.broken(to_main)
        self.assertTrue(any("не main" in p for p in problems))
        self.assertTrue(any("нет поля pushes" in p for p in problems))

    def test_acceptance_rule_is_held_by_code_and_proposal_is_marked(self):
        acceptance = self.data["night"]["acceptance"]
        self.assertEqual(acceptance["enforced_by"], "scripts/holdout.py")
        self.assertNotIn("proposed", acceptance)  # владелец включил правило 14.12 14:55
        self.assertEqual((acceptance["test_green_on"], acceptance["test_red_on"]), (["ready"], ["base", "mutants"]))
        self.assertIn("красный на готовом коде — тоже «вернуть»", acceptance["rule"])
        with open(os.path.join(factory.ROOT, acceptance["enforced_by"])) as handle:
            self.assertIn("def breakage(", handle.read())

        def unmark(d):
            d["night"]["acceptance"]["proposed"] = {"status": "включено"}
            d["night"]["acceptance"]["enforced_by"] = "scripts/нет.py"
        problems = self.broken(unmark)
        self.assertIn("night.acceptance: enforced_by scripts/нет.py — файла нет", problems)
        self.assertIn("night.acceptance.proposed: status «предложено …» — иначе не видно, что правило не включено",
                      problems)
        self.assertEqual(factory.check_acceptance(None, factory.ROOT), [])
        self.assertEqual(factory.check_acceptance([], factory.ROOT), ["night.acceptance: не объект"])
        self.assertEqual(factory.check_acceptance({"proposed": None}, factory.ROOT),
                         ["night.acceptance: нет поля enforced_by", "night.acceptance: нет поля rule"])

    def test_queue_writer_is_known(self):
        def stranger(d):
            d["night"]["queue_by"] = "робот"
        self.assertTrue(any("очередь пишет робот" in p for p in self.broken(stranger)))


class ThirdFactoryTest(unittest.TestCase):
    """Третья фабрика — свой устав той же схемы в своей папке; роли кода оболочки к нему не применяются."""

    def test_other_charter_checked_by_its_folder(self):
        with tempfile.TemporaryDirectory() as base:
            os.makedirs(os.path.join(base, "agents"))
            with open(os.path.join(base, "agents", "writer.md"), "w") as handle:
                handle.write("---\nname: writer\nmodel: sonnet\n---\nПишет посты.\n")
            with open(os.path.join(base, "run.py"), "w") as handle:
                handle.write("")
            charter = {"schema": 1, "name": "videogen-tg",
                       "agents": [{"id": "writer", "file": "agents/writer.md", "model": "sonnet", "signed": False,
                                   "does": "пост"}],
                       "roles": [{"id": "приёмщик", "by": "run.py", "does": "приёмка"}],
                       "processes": [{"id": "пост", "runner": "run.py", "does": "пост в канал"}],
                       "approval": [{"what": "публикация", "who": ["человек"], "how": "по слову"}],
                       "evaluation": [{"goal": "Ц1", "name": "Брак", "command": "python3 run.py"}]}
            path = os.path.join(base, "factory.json")
            with open(path, "w") as handle:
                json.dump(charter, handle, ensure_ascii=False)
            out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "factory.py"), "check", path],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout)
            charter["processes"][0]["runner"] = "нет.py"
            with open(path, "w") as handle:
                json.dump(charter, handle, ensure_ascii=False)
            out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "factory.py"), "check", path],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("runner нет.py — файла нет", out.stdout)

    def test_unknown_acceptance_words_are_reported(self):
        with tempfile.TemporaryDirectory() as base:
            charter = make_charter(base)
            path = os.path.join(base, "factory.json")

            def check(green, red):
                charter["night"]["acceptance"] = {"enforced_by": "run.py", "rule": "тест ловит поломку",
                                                  "test_green_on": green, "test_red_on": red}
                with open(path, "w") as handle:
                    json.dump(charter, handle, ensure_ascii=False)
                return factory.check(charter, base)

            self.assertEqual(check(["ready"], ["base", "mutants"]), [])
            self.assertEqual(check(["ready"], ["mutant"]), ["night.acceptance: test_red_on — неизвестное mutant"])
            out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "factory.py"), "check", path],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 1)
            self.assertIn("night.acceptance: test_red_on — неизвестное mutant", out.stdout)
            self.assertEqual(check(["redy"], []), ["night.acceptance: test_green_on — неизвестное redy",
                                                   "night.acceptance: test_red_on — неизвестное []"])
            self.assertEqual(check("ready", ["base"]), ["night.acceptance: test_green_on — неизвестное ready"])
        with open(os.path.join(factory.ROOT, "factory.json")) as handle:
            self.assertEqual(factory.check(json.load(handle), factory.ROOT), [])

    def test_unreadable_charter_exit_two(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "factory.py"), "check", "/нет/factory.json"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)


# --- замер мутантами 14.12 (docs/runs/mutants-2026-12-14.md): каждое замечание и печать — точным текстом
import os

RUNNER = 'CAP, STOP_AT = 50, 85\nROUNDS, BUILDER_USD = 3, "3"\nNAME = "x"\nX = None\n'


def make_charter(base):
    os.makedirs(os.path.join(base, "agents"))
    with open(os.path.join(base, "agents", "writer.md"), "w") as h:
        h.write("---\nname: writer\nmodel: sonnet\n---\nПишет посты.\n")
    with open(os.path.join(base, "agents", "editor.md"), "w") as h:
        h.write("Без шапки.\n")
    for name in ("run.py", "queue.md", "log.jsonl", "alarms.py"):
        with open(os.path.join(base, name), "w") as h:
            h.write(RUNNER if name == "run.py" else "")
    os.makedirs(os.path.join(base, "reports"))
    return {"schema": 1, "name": "videogen-tg",
            "agents": [{"id": "writer", "file": "agents/writer.md", "model": "sonnet", "signed": False, "does": "пост"},
                       {"id": "editor", "file": "agents/editor.md", "model": "opus", "signed": True, "does": "правка"}],
            "roles": [{"id": "приёмщик", "by": "run.py", "does": "приёмка"}],
            "processes": [{"id": "пост", "runner": "run.py", "doc": "queue.md", "does": "пост в канал"}],
            "approval": [{"what": "публикация", "who": ["человек"], "how": "по слову"},
                         {"what": "правка", "who": "editor", "how": "подпись"}],
            "evaluation": [{"goal": "Ц1", "name": "Брак", "command": "python3 run.py"},
                           {"goal": "Ц2", "name": "Цена", "command": None, "note": "потом"}],
            "night": {"runner": "run.py", "queue": "queue.md", "queue_by": "человек", "journal": "log.jsonl",
                      "reports": "reports", "cap": {"window_points": 50, "stop_at_percent": 85, "rounds": 3,
                                                    "builder_usd": 3},
                      "signals": "alarms.py", "on_signal": "стоп", "branch": "night/<n>", "pushes": "облако",
                      "goals": ["Ц2"]},
            "fences": {"hooks": "run.py", "journal": "alarms.py"}}

VARIANTS = {
    "schema": lambda d: d.update(schema="1"),
    "name": lambda d: d.update(name=""),
    "agents-not-list": lambda d: d.update(agents={}),
    "agents-empty": lambda d: d.update(agents=[]),
    "row-not-object": lambda d: d["roles"].append("x"),
    "missing-field": lambda d: d["agents"][0].pop("does"),
    "empty-field": lambda d: d["approval"][0].update(who=[]),
    "command-null-ok": lambda d: d["evaluation"][0].update(command=None),
    "path-missing": lambda d: d["processes"][0].update(doc="нет.md"),
    "duplicate": lambda d: d["roles"].append(dict(d["roles"][0])),
    "name-mismatch": lambda d: d["agents"][0].update(id="author"),
    "model-mismatch": lambda d: d["agents"][0].update(model="opus"),
    "signed-not-bool": lambda d: d["agents"][1].update(signed="да"),
    "stray-approver": lambda d: d["approval"][1].update(who="робот"),
    "command-not-string": lambda d: d["evaluation"][0].update(command=5),
    "command-script-missing": lambda d: d["evaluation"][0].update(command="python3 нет.py --x"),
    "fences-not-object": lambda d: d.update(fences=[]),
    "fences-missing": lambda d: d["fences"].update(hooks="нет.json", journal="нет.py"),
    "night-not-object": lambda d: d.update(night="ночь"),
    "night-missing-fields": lambda d: [d["night"].pop(k) for k in ("on_signal", "pushes")],
    "night-files": lambda d: d["night"].update(queue="нет.md", reports="нет"),
    "night-stranger": lambda d: d["night"].update(queue_by="робот"),
    "night-cap-not-number": lambda d: d["night"]["cap"].update(rounds="3"),
    "night-cap-zero": lambda d: d["night"]["cap"].update(rounds=0),
    "night-cap-code": lambda d: d["night"]["cap"].update(window_points=60, builder_usd=3.0),
    "night-cap-extra-key": lambda d: d["night"]["cap"].update(other=7),
    "night-branch": lambda d: d["night"].update(branch="main"),
    "night-goal": lambda d: d["night"].update(goals=["Ц9", "Ц1"]),
    "night-no-goals": lambda d: d["night"].pop("goals"),
    "night-agent-writes-queue": lambda d: d["night"].update(queue_by="writer"),
    "night-role-writes-queue": lambda d: d["night"].update(queue_by="приёмщик"),
}

EXPECTED = {
    'schema': ["schema: нужна 1, а не '1'"],
    'name': ['name: пусто'],
    'agents-not-list': ['agents: нет списка'],
    'agents-empty': ['agents: нет списка'],
    'row-not-object': ['roles[1]: не объект'],
    'missing-field': ['agents:writer: нет поля does'],
    'empty-field': ['approval:публикация: нет поля who'],
    'command-null-ok': [],
    'path-missing': ['processes:пост: doc нет.md — файла нет'],
    'duplicate': ['roles: повторы приёмщик'],
    'name-mismatch': ['agents:author: в файле name writer'],
    'model-mismatch': ['agents:writer: в файле model sonnet, в уставе opus'],
    'signed-not-bool': ['agents:editor: signed — true или false'],
    'stray-approver': ['approval:правка: кто это — робот'],
    'command-not-string': ['evaluation:Ц1: command — строка или null'],
    'command-script-missing': ['evaluation:Ц1: нет.py — файла нет'],
    'fences-not-object': ['fences: не объект'],
    'fences-missing': ['fences: hooks нет.json — файла нет', 'fences: journal нет.py — файла нет'],
    'night-not-object': ['night: не объект'],
    'night-missing-fields': ['night: нет поля on_signal', 'night: нет поля pushes'],
    'night-files': ['night: queue нет.md — файла нет', 'night: reports нет — файла нет'],
    'night-stranger': ['night: очередь пишет робот — не агент, не роль и не человек'],
    'night-cap-not-number': ['night: cap — числа больше нуля'],
    'night-cap-zero': ['night: cap — числа больше нуля'],
    'night-cap-code': ['night: cap.window_points = 60, а в run.py CAP = 50'],
    'night-cap-extra-key': [],
    'night-branch': ['night: ветка ночи — night/…, не main'],
    'night-goal': ['night: цель Ц9 — не из Ц1, Ц2, Ц3, Ц4, Ц5'],
    'night-no-goals': [],
    'night-agent-writes-queue': [],
    'night-role-writes-queue': [],
}


class ExactProblemsTest(unittest.TestCase):
    """Третья фабрика во временной папке: каждая поломка даёт ровно своё замечание, целая — ни одного."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = self.tmp.name
        self.data = make_charter(self.base)

    def tearDown(self):
        self.tmp.cleanup()

    def test_whole_charter_has_no_problems(self):
        self.assertEqual(factory.check(self.data, self.base), [])

    def test_each_break_names_exactly_itself(self):
        for name, change in VARIANTS.items():
            data = copy.deepcopy(self.data)
            change(data)
            with self.subTest(name):
                self.assertEqual(factory.check(data, self.base), EXPECTED[name])

    def test_show_prints_the_whole_charter(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            factory.show(self.data)
        self.assertEqual(out.getvalue(), SHOW)

    def test_show_without_night(self):
        import contextlib
        import io
        del self.data["night"]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            factory.show(self.data)
        self.assertNotIn("Ночь:", out.getvalue())
        self.assertIn("Меряем:", out.getvalue())

    def test_constants_and_frontmatter_edges(self):
        self.assertEqual(factory.constants(os.path.join(self.base, "run.py")),
                         {"CAP": 50.0, "STOP_AT": 85.0, "ROUNDS": 3.0, "BUILDER_USD": 3.0})
        self.assertEqual(factory.constants(os.path.join(self.base, "нет.py")), {})
        with open(os.path.join(self.base, "bad.py"), "w") as handle:
            handle.write("def (:\n")
        self.assertEqual(factory.constants(os.path.join(self.base, "bad.py")), {})
        self.assertEqual(factory.frontmatter(os.path.join(self.base, "agents", "writer.md")),
                         {"name": "writer", "model": "sonnet"})
        self.assertEqual(factory.frontmatter(os.path.join(self.base, "agents", "editor.md")), {})
        self.assertEqual(factory.frontmatter(os.path.join(self.base, "нет.md")), {})
        self.assertIsNone(factory.code_roles(self.base))
        self.assertEqual(factory.code_roles(factory.ROOT)[1], {"сценарист", "приёмщик"})

    def test_main_codes_and_text(self):
        import contextlib
        import io
        path = os.path.join(self.base, "factory.json")
        with open(path, "w") as handle:
            json.dump(self.data, handle, ensure_ascii=False)
        for argv, code, text in ((["check", path], 0, f"{path}: цел"), (["show", path], 0, "Фабрика videogen-tg"),
                                 (["--help"], 0, "factory.py check"), (["-h"], 0, "factory.py check"),
                                 ([], 2, "factory.py check"), (["x"], 2, "factory.py check")):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(factory.main(argv), code, argv)
            self.assertIn(text, out.getvalue(), argv)
        self.data["name"] = ""
        with open(path, "w") as handle:
            json.dump(self.data, handle, ensure_ascii=False)
        for command in ("check", "show"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(factory.main([command, path]), 1)
            self.assertEqual(out.getvalue(), f"name: пусто\n{path}: замечаний 1\n")
        with open(path, "w") as handle:
            handle.write("{")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(factory.main(["check", path]), 2)
        self.assertTrue(out.getvalue().startswith(f"Не сделано: {path} не читается ("), out.getvalue())


SHOW = 'Фабрика videogen-tg: 2 агентов, 1 ролей, 1 процессов\n  writer             sonnet          пост\n  editor             opus    подпись правка\n  приёмщик                   run.py   приёмка\nПроцессы:\n  пост         queue.md: пост в канал\nОдобряет:\n  публикация                 человек\n  правка                     editor\nНочь: run.py по queue.md (пишет человек); потолок 50 пунктов окна, стоп при 85 %, 3 круга по $3; сигнал — стоп; пушит: облако\nМеряем:\n  Ц1 Брак                       python3 run.py\n  Ц2 Цена                       — потом\n'


if __name__ == "__main__":
    unittest.main()
