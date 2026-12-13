"""Подложка дефекта в прогонщике В1 (tools/v1.py plant).

Два облачных прогона подряд в задачах 10 и 12 вернули «порча не легла» — проверяем, что разбор diff не
зависит от настроек git машины, видит новые файлы строителя и оставляет след, если места не нашлось."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import v1  # noqa: E402

CHANGED = 'def f(rows):\n    out = []\n    for r in rows:\n        if r.get("skip"):\n            continue\n    return out\n'


WISHES = '''import re


def judge(step, log):
    """Брак, пожелание или правка без отметки.

    - «пожелание» — коммит с отметкой `Пожелание: шаг N`: новое, не брак.
    """
    marked = re.compile(rf"(?im)^\\s*брак:\\s*шаг\\s*{re.escape(step)}(?![\\d.])")
    wished = re.compile(rf"(?im)^\\s*пожелание:\\s*шаг\\s*{re.escape(step)}(?![\\d.])")
    item = {"defects": [], "wishes": [], "unmarked": []}
    for message in log:
        bucket = "defects" if marked.search(message) else "wishes" if wished.search(message) else "unmarked"
        item[bucket].append(message)
    return item
'''


class PlantTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wt = os.path.realpath(self.tmp.name)
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_NOSYSTEM": "1",
               "GIT_CONFIG_GLOBAL": os.path.join(self.wt, ".gitconfig-test")}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = mock.patch.object(v1, "ENV", dict(v1.ENV, **env))  # прогонщик зовёт git со своим ENV
        patcher.start()
        self.addCleanup(patcher.stop)
        os.makedirs(os.path.join(self.wt, "scripts"))
        self.write("scripts/a.py", "def f(rows):\n    return rows\n")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "core.hooksPath=/dev/null", "commit", "-qm", "база"]):
            subprocess.run(["git", "-C", self.wt, *args], check=True, capture_output=True)
        self.base = subprocess.run(["git", "-C", self.wt, "rev-parse", "HEAD"], capture_output=True,
                                   text=True).stdout.strip()
        self.write(".gitignore", ".gitconfig-test\n")

    def write(self, rel, text):
        with open(os.path.join(self.wt, rel), "w") as handle:
            handle.write(text)

    def read(self, rel):
        with open(os.path.join(self.wt, rel)) as handle:
            return handle.read()

    def test_hostile_git_config_does_not_hide_added_lines(self):
        """color.ui=always и diff.noprefix — у разбора пропадали «+++ b/» и чистые «+»."""
        self.write(".gitconfig-test", "[color]\n\tui = always\n[diff]\n\tnoprefix = true\n\tmnemonicPrefix = true\n")
        self.write("scripts/a.py", CHANGED)
        spoil = v1.plant(self.wt, self.base)
        self.assertIsNotNone(spoil, v1.MISS)
        self.assertEqual(spoil["file"], "scripts/a.py")
        self.assertIn(spoil["now"], self.read("scripts/a.py"))

    def test_new_file_of_the_builder_is_a_place_for_the_plant(self):
        self.write("scripts/b.py", CHANGED)
        spoil = v1.plant(self.wt, self.base)
        self.assertIsNotNone(spoil, v1.MISS)
        self.assertEqual(spoil["file"], "scripts/b.py")

    def test_ternary_branch_choice_is_a_place(self):
        """Облачный повтор 10 (v1/rerun2-10-12): 8 добавленных строк, plant_miss — правка вида задачи 10."""
        self.write("scripts/a.py", WISHES)
        spoil = v1.plant(self.wt, self.base)
        self.assertIsNotNone(spoil, v1.MISS)
        self.assertEqual(spoil["kind"], "условие")
        self.assertIn("if not marked.search(message)", spoil["now"])
        compile(self.read("scripts/a.py"), "a.py", "exec")

    def test_miss_leaves_a_trace(self):
        self.write("scripts/a.py", "def f(rows):\n    return list(rows)\n")
        self.assertIsNone(v1.plant(self.wt, self.base))
        self.assertEqual(v1.MISS["files"], ["scripts/a.py"])
        self.assertEqual(v1.MISS["added"], 1)


if __name__ == "__main__":
    unittest.main()
