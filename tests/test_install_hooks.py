"""install_hooks.py: хуки Проводника в settings.json без плагина — чужое не трогает, не дублирует."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import install_hooks  # noqa: E402

OTHER = {"type": "command", "command": "echo чужой"}


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "claude", "settings.json")

    def tearDown(self):
        self.tmp.cleanup()

    def read(self):
        with open(self.path) as handle:
            return json.load(handle)

    def write(self, data):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as handle:
            handle.write(data if isinstance(data, str) else json.dumps(data))

    def commands(self, data):
        return [h["command"] for groups in data.get("hooks", {}).values() for g in groups for h in g["hooks"]]

    def test_fresh_install_has_absolute_paths_that_exist(self):
        install_hooks.install(self.path)
        commands = self.commands(self.read())
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as handle:
            expected = sum(len(g["hooks"]) for gs in json.load(handle)["hooks"].values() for g in gs)
        self.assertEqual(len(commands), expected)
        for command in commands:
            self.assertNotIn("${CLAUDE_PLUGIN_ROOT}", command)
            script = command.split('"')[1]
            self.assertTrue(os.path.isfile(script), script)

    def test_other_settings_and_hooks_stay_and_rerun_does_not_duplicate(self):
        self.write({"model": "opus", "hooks": {"Stop": [{"hooks": [OTHER]}], "Notification": [{"hooks": [OTHER]}]}})
        install_hooks.install(self.path)
        once = self.read()
        install_hooks.install(self.path)
        self.assertEqual(self.read(), once)
        self.assertEqual(once["model"], "opus")
        self.assertEqual(self.commands(once).count("echo чужой"), 2)

    def test_remove_leaves_only_foreign(self):
        self.write({"hooks": {"Stop": [{"hooks": [OTHER]}]}})
        install_hooks.install(self.path)
        install_hooks.install(self.path, remove=True)
        self.assertEqual(self.read(), {"hooks": {"Stop": [{"hooks": [OTHER]}]}})
        install_hooks.install(self.path, remove=True)
        self.assertEqual(self.read(), {"hooks": {"Stop": [{"hooks": [OTHER]}]}})

    def test_broken_settings_are_not_overwritten(self):
        self.write("{битый")
        out = io.StringIO()
        with redirect_stdout(out):
            code = install_hooks.main(["--settings", self.path])
        self.assertEqual(code, 1)
        with open(self.path) as handle:
            self.assertEqual(handle.read(), "{битый")

    def test_installed_guard_really_runs(self):
        """Правило 20: хук запускается так, как его вызовет Claude Code, — командой из настроек."""
        install_hooks.install(self.path)
        guard = next(c for c in self.commands(self.read()) if "guard.py" in c)
        event = {"tool_name": "Read", "tool_input": {"file_path": "/tmp/x"}, "cwd": self.tmp.name}
        env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}  # как у сессии человека
        out = subprocess.run(guard, shell=True, input=json.dumps(event), capture_output=True, text=True,
                             timeout=30, env=env)
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_unknown_option_touches_nothing(self):
        """Опечатка в --remove не должна ставить хуки."""
        script = os.path.join(ROOT, "scripts", "install_hooks.py")
        settings = os.path.join(self.tmp.name, ".claude", "settings.json")
        env = {**os.environ, "HOME": self.tmp.name}

        def run(*args):
            return subprocess.run([sys.executable, script, *args], capture_output=True, text=True,
                                  timeout=30, env=env)

        out = run("--remvoe")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertEqual(out.stdout, "неизвестная опция: --remvoe; есть --settings, --remove\n")
        self.assertFalse(os.path.exists(settings))
        self.assertEqual(run().returncode, 0)
        with open(settings) as handle:
            installed = handle.read()
        self.assertIn("hooks", json.loads(installed))
        self.assertEqual(run("--remove", "--remvoe").returncode, 2)
        with open(settings) as handle:
            self.assertEqual(handle.read(), installed)
        self.assertEqual(run("--remove").returncode, 0)
        with open(settings) as handle:
            self.assertEqual(json.load(handle), {})


if __name__ == "__main__":
    unittest.main()
