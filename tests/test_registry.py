"""Реестр registry.py: карточки проверяются до сборки, наём копирует со склада только внутрь
<проект>/.claude, чужой файл не перезаписывается, увольнение убирает ровно нанятое."""
import datetime
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import registry  # noqa: E402


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        handle.write(text)


def card(name, kind, layer, path, **extra):
    base = {"name": name, "kind": kind, "layer": layer, "role": "роль", "stages": ["код"], "does": "делает",
            "hire_when": "когда", "not_when": "когда нет", "needs": "что нужно", "returns": "что вернёт",
            "status": "проверен", "source": "свой", "path": path}
    base.update(extra)
    return base


def agent_file(name, tools="Read, Grep", model=None):
    return f"---\nname: {name}\ntools: {tools}\n" + (f"model: {model}\n" if model else "") + "---\nТы агент.\n"


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.root = os.path.join(base, "shell")
        self.project = os.path.join(base, "proj")
        os.makedirs(self.project)
        self.add_card("registry/core/critic.json", card("critic", "agent", "core", "agents/critic.md"))
        write(os.path.join(self.root, "agents/critic.md"), agent_file("critic", "Read, Grep, Glob", "opus"))
        self.add_card("shelf/agents/py-reviewer/card.json",
                      card("py-reviewer", "agent", "shelf", "shelf/agents/py-reviewer/py-reviewer.md"))
        write(os.path.join(self.root, "shelf/agents/py-reviewer/py-reviewer.md"),
              agent_file("py-reviewer", "Read, Bash, Edit, WebFetch", "haiku"))
        self.add_card("shelf/skills/qa/card.json", card("qa", "skill", "shelf", "shelf/skills/qa/SKILL.md"))
        write(os.path.join(self.root, "shelf/skills/qa/SKILL.md"), "---\nname: qa\n---\nпроверяй\n")
        write(os.path.join(self.root, "shelf/skills/qa/ref.md"), "справка\n")
        self.old_root = registry.ROOT
        registry.ROOT = self.root

    def tearDown(self):
        registry.ROOT = self.old_root
        self.tmp.cleanup()

    def add_card(self, rel, data):
        write(os.path.join(self.root, rel), json.dumps(data, ensure_ascii=False))

    def run_main(self, *args):
        old = sys.argv
        sys.argv = ["registry.py", *args]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                try:
                    code = registry.main()
                except SystemExit as stop:
                    code = stop.code
        finally:
            sys.argv = old
        return code, out.getvalue()

    def claude(self, *parts):
        return os.path.join(self.project, ".claude", *parts)

    # ---------- проверка карточек ----------

    def test_clean_registry_has_no_problems(self):
        self.assertEqual(registry.problems(), [])

    def test_each_broken_card_is_reported(self):
        cases = {
            "нет поля «role»": card("a-one", "skill", "shelf", "agents/critic.md", role=""),
            "недопустимое имя": card("Bad_Name", "skill", "shelf", "agents/critic.md"),
            "kind должен быть": card("a-two", "tool", "shelf", "agents/critic.md"),
            "layer должен быть": card("a-three", "skill", "attic", "agents/critic.md"),
            "неизвестный этап": card("a-four", "skill", "shelf", "agents/critic.md", stages=["код", "магия"]),
            "нет файла": card("a-five", "skill", "shelf", "shelf/none.md"),
            "в файле агента имя": card("a-six", "agent", "shelf", "agents/critic.md"),
        }
        for index, (expect, data) in enumerate(cases.items()):
            with self.subTest(expect):
                rel = f"shelf/x/c{index}/card.json"
                self.add_card(rel, data)
                found = registry.problems()
                os.remove(os.path.join(self.root, rel))
                self.assertTrue(any(expect in p for p in found), found)

    def test_card_without_name_or_path_is_reported_not_crash(self):
        for key in ("name", "path"):
            with self.subTest(key):
                data = card("a-seven", "skill", "shelf", "agents/critic.md")
                del data[key]
                self.add_card("shelf/x/c/card.json", data)
                found = registry.problems()
                self.assertTrue(any(f"нет поля «{key}»" in p for p in found), found)

    def test_check_passes_on_clean_registry(self):
        self.assertEqual(self.run_main("check")[0], 0)

    def test_list_filters(self):
        self.add_card("shelf/skills/plan/card.json",
                      card("plan-kit", "skill", "shelf", "shelf/skills/qa/SKILL.md", stages=["план"]))
        names = lambda out: re.findall(r"^\[[^]]*\] (?:агент|скилл) (\S+)", out, re.M)  # noqa: E731
        self.assertEqual(names(self.run_main("list")[1]), ["critic", "py-reviewer", "plan-kit", "qa"])
        self.assertEqual(names(self.run_main("list", "--stage", "план")[1]), ["plan-kit"])
        self.assertEqual(names(self.run_main("list", "--kind", "skill")[1]), ["plan-kit", "qa"])
        self.assertEqual(names(self.run_main("list", "--layer", "shelf", "--kind", "agent")[1]), ["py-reviewer"])

    def test_list_unknown_filter_value_names_allowed_and_fails(self):
        self.add_card("shelf/skills/plan/card.json",
                      card("plan-kit", "skill", "shelf", "shelf/skills/qa/SKILL.md", stages=["план"]))
        code, out = self.run_main("list", "--stage", "нет-такого")
        self.assertEqual(code, 1)
        for stage in registry.STAGES:
            self.assertIn(stage, out)
        for flag, allowed in (("--kind", ("agent", "skill")), ("--layer", ("core", "shelf"))):
            code, out = self.run_main("list", flag, "нет-такого")
            self.assertEqual(code, 1)
            for value in allowed:
                self.assertIn(value, out)
        code, out = self.run_main("list", "--stage", "план")
        self.assertEqual(code, 0)
        self.assertIn("plan-kit", out)

    def test_duplicate_name(self):
        self.add_card("shelf/skills/qa2/card.json", card("qa", "skill", "shelf", "shelf/skills/qa/SKILL.md"))
        self.assertTrue(any("повторяется" in p for p in registry.problems()))

    def test_agent_without_tools(self):
        write(os.path.join(self.root, "agents/critic.md"), "---\nname: critic\n---\nТы агент.\n")
        self.assertTrue(any("не указаны инструменты" in p for p in registry.problems()))

    def test_core_agent_without_card(self):
        write(os.path.join(self.root, "agents/lonely.md"), agent_file("lonely"))
        self.assertEqual(registry.problems(), ["agents/lonely.md: агент ядра без карточки"])

    def test_build_refuses_with_problems(self):
        write(os.path.join(self.root, "agents/lonely.md"), agent_file("lonely"))
        code, _ = self.run_main("build")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(os.path.join(self.root, "registry.json")))
        self.assertEqual(self.run_main("check")[0], 1)

    # ---------- что берётся из файла агента ----------

    def test_build_takes_tools_from_agent_file(self):
        code, out = self.run_main("build")
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.root, "registry.json")) as handle:
            data = json.load(handle)
        self.assertEqual(data["built"], datetime.date.today().isoformat())
        items = {i["name"]: i for i in data["items"]}
        self.assertEqual(set(items), {"critic", "py-reviewer", "qa"})
        critic, reviewer = items["critic"], items["py-reviewer"]
        self.assertEqual(critic["tools"], ["Read", "Grep", "Glob"])
        self.assertEqual((critic["internet"], critic["writes"], critic["cost"]), (False, False, "дорого"))
        self.assertEqual((reviewer["internet"], reviewer["writes"], reviewer["cost"]), (True, True, "дёшево"))
        self.assertNotIn("_card", critic)
        self.assertNotIn("tools", items["qa"])

    def test_tools_as_list_and_model_missing(self):
        write(os.path.join(self.root, "agents/critic.md"), agent_file("critic", "[Read, NotebookEdit]"))
        item = registry.enrich(registry.find("critic"))
        self.assertEqual(item["tools"], ["Read", "NotebookEdit"])
        self.assertTrue(item["writes"])
        self.assertEqual((item["model"], item["cost"]), ("наследует", "как у главного агента"))

    # ---------- наём ----------

    def test_hire_agent_copies_file_and_records(self):
        code, out = self.run_main("hire", "py-reviewer", "--project", self.project, "--why", "ревью питона")
        self.assertEqual(code, 0, out)
        with open(self.claude("agents", "py-reviewer.md")) as handle:
            self.assertIn("name: py-reviewer", handle.read())
        self.assertEqual(registry.load_brigade(self.project), [
            {"name": "py-reviewer", "kind": "agent", "hired": datetime.date.today().isoformat(),
             "why": "ревью питона"}])

    def test_hire_skill_copies_folder_without_card(self):
        self.run_main("hire", "qa", "--project", self.project)
        self.assertEqual(sorted(os.listdir(self.claude("skills", "qa"))), ["SKILL.md", "ref.md"])

    def test_rehire_does_not_duplicate(self):
        self.run_main("hire", "qa", "--project", self.project)
        code, _ = self.run_main("hire", "qa", "--project", self.project)
        self.assertEqual(code, 0)
        self.assertEqual([r["name"] for r in registry.load_brigade(self.project)], ["qa"])

    def test_hire_does_not_overwrite_foreign_file(self):
        write(self.claude("agents", "py-reviewer.md"), "мой агент\n")
        code, _ = self.run_main("hire", "py-reviewer", "--project", self.project)
        self.assertNotEqual(code, 0)
        with open(self.claude("agents", "py-reviewer.md")) as handle:
            self.assertEqual(handle.read(), "мой агент\n")
        self.assertEqual(registry.load_brigade(self.project), [])

    def test_core_is_not_hired(self):
        code, _ = self.run_main("hire", "critic", "--project", self.project)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.claude()))

    def test_name_escaping_claude_folder_is_refused(self):
        self.add_card("shelf/agents/evil/card.json", card("../../escape", "agent", "shelf", "agents/critic.md"))
        code, _ = self.run_main("hire", "../../escape", "--project", self.project)
        self.assertNotEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.project), "escape.md")))
        self.assertFalse(os.path.exists(self.claude()))

    def test_hire_needs_existing_project(self):
        code, _ = self.run_main("hire", "qa", "--project", os.path.join(self.project, "nope"))
        self.assertNotEqual(code, 0)
        code, _ = self.run_main("hire", "nobody", "--project", self.project)
        self.assertNotEqual(code, 0)

    def test_fire_removes_only_that_hire(self):
        self.run_main("hire", "qa", "--project", self.project)
        self.run_main("hire", "py-reviewer", "--project", self.project)
        code, _ = self.run_main("fire", "qa", "--project", self.project)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.claude("skills", "qa")))
        self.assertTrue(os.path.exists(self.claude("agents", "py-reviewer.md")))
        self.assertEqual([r["name"] for r in registry.load_brigade(self.project)], ["py-reviewer"])
        self.run_main("fire", "py-reviewer", "--project", self.project)
        self.assertFalse(os.path.exists(self.claude("agents", "py-reviewer.md")))
        self.assertEqual(registry.load_brigade(self.project), [])

    def test_broken_brigade_file_reads_as_empty(self):
        write(self.claude("provodnik-brigade.json"), "{сломано")
        self.assertEqual(registry.load_brigade(self.project), [])

    # ---------- текст роли ----------

    def test_brief_states_limits_from_tools(self):
        code, out = self.run_main("brief", "critic")
        self.assertEqual(code, 0)
        self.assertIn("не создавай и не меняй файлы", out)
        self.assertIn("в интернет не ходи", out)
        self.assertIn("Ты агент.", out)
        self.assertNotIn("tools:", out)
        code, out = self.run_main("brief", "py-reviewer")
        self.assertNotIn("Ограничения роли", out)

    def test_brief_of_skill_is_refused(self):
        code, _ = self.run_main("brief", "qa")
        self.assertNotEqual(code, 0)


class RealRegistryTest(unittest.TestCase):
    """Настоящие карточки оболочки."""

    def setUp(self):
        self.old_root = registry.ROOT
        registry.ROOT = REPO

    def tearDown(self):
        registry.ROOT = self.old_root

    def test_real_cards_pass_check(self):
        self.assertEqual(registry.problems(), [])

    def test_committed_registry_json_matches_cards(self):
        with open(os.path.join(REPO, "registry.json")) as handle:
            committed = json.load(handle)["items"]
        built = [registry.enrich(c) for c in registry.cards()]
        self.assertEqual([i["name"] for i in committed], [i["name"] for i in built])
        self.assertEqual(committed, built, "registry.json отстал от карточек: registry.py build")

    def run_list(self, *args):
        return subprocess.run([sys.executable, os.path.join(REPO, "scripts", "registry.py"), "list", *args],
                              capture_output=True, text=True, timeout=60)

    def test_list_option_without_value(self):
        calls = [(flag, [flag]) for flag in ("--stage", "--kind", "--layer")]
        calls.append(("--stage", ["--stage", "--kind", "agent"]))  # вместо значения — другая опция
        for flag, args in calls:
            with self.subTest(args=args):
                done = self.run_list(*args)
                self.assertEqual(done.returncode, 2)
                self.assertNotIn("Traceback", done.stdout + done.stderr)
                self.assertIn(f"{flag} ждёт значение", done.stdout)

    def test_list_known_stage_still_filters(self):
        done = self.run_list("--stage", "код")
        self.assertEqual(done.returncode, 0, done.stderr)
        shown = re.findall(r"^\[(?:ядро |склад)\] \S+ (\S+)", done.stdout, re.M)
        expected = [c["name"] for c in registry.cards() if "код" in c["stages"]]
        self.assertTrue(expected)
        self.assertCountEqual(shown, expected)


if __name__ == "__main__":
    unittest.main()
