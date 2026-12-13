"""Набор не зависит от роли процесса, в котором его запускают.

Приёмщик и сценарист идут отдельным процессом с переменной роли, и приёмщик гоняет набор тестов. Хук конца хода
в роли молчит (так задумано), поэтому тесты хуков, запущенные из такого процесса, видели «ничего не вернул» и
падали (5 ошибок и 12 падений в test_turn_hooks). Этот модуль на импорте обезвреживает роль:
`unittest discover` импортирует все модули до первого теста, а хуки тесты запускают уже после.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROLE_VARS = ("PROVODNIK_" + "ROLE", "PROVODNIK_" + "HOLDOUT")
for _name in ROLE_VARS:
    os.environ.pop(_name, None)


class RoleIsolationTests(unittest.TestCase):
    def test_role_variables_are_not_inherited_by_hooks_under_test(self):
        for name in ROLE_VARS:
            self.assertNotIn(name, os.environ)

    def test_stop_hook_names_violations_with_role_unset(self):
        home, project = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        self.addCleanup(shutil.rmtree, project, True)
        with open(os.path.join(project, "ROUTE.md"), "w") as handle:
            handle.write("# Тестовый проект\n")
        transcript = os.path.join(project, "t.jsonl")
        rows = [{"type": "user", "message": {"role": "user", "content": "сделай шаг"}, "cwd": project},
                {"type": "assistant", "cwd": project, "message": {"role": "assistant", "content": [
                    {"type": "text", "text": "Готово."}]}}]
        with open(transcript, "w") as handle:
            handle.write("\n".join(json.dumps(r) for r in rows) + "\n")
        env = dict(os.environ, HOME=home)
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "hooks", "stop_check.py")],
                             input=json.dumps({"cwd": project, "transcript_path": transcript}),
                             capture_output=True, text=True, env=env, timeout=30, cwd=home)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("block", out.stdout)


class ShellRepoInsideRoutedFolderTests(unittest.TestCase):
    """Оболочка без маршрута, даже если её папка лежит внутри проекта с ROUTE.md (например, рабочая копия в нём)."""

    def test_write_into_shell_is_allowed_when_a_route_sits_above_it(self):
        outer = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outer, True)
        with open(os.path.join(outer, "ROUTE.md"), "w") as handle:
            handle.write("# Внешний проект\n")
        shell = os.path.join(outer, "shell")
        shutil.copytree(os.path.join(ROOT, "scripts"), os.path.join(shell, "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(shell, "ROUTE.md"), "w") as handle:  # маршрут прямо в корне оболочки
            handle.write("# Чужой маршрут\n")
        target = os.path.join(shell, "scripts", "x_probe.py")
        event = {"tool_name": "Write", "tool_input": {"file_path": target, "content": "x = 1\n"},
                 "cwd": outer, "hook_event_name": "PreToolUse"}
        out = subprocess.run([sys.executable, os.path.join(shell, "scripts", "hooks", "gate.py")],
                             input=json.dumps(event), capture_output=True, text=True, timeout=30,
                             env=dict(os.environ, HOME=outer))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("deny", out.stdout)


if __name__ == "__main__":
    unittest.main()
