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

    def test_unreadable_charter_exit_two(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "factory.py"), "check", "/нет/factory.json"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 2)


if __name__ == "__main__":
    unittest.main()
