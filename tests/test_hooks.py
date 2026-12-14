"""Ограды Проводника как чёрный ящик: настоящий JSON на вход хука, смотрим решение.

Правило 4 из docs/TESTING.md: на каждый известный обход — подложенное нарушение, которое ограда
обязана остановить, и на каждое правило — случай, который она обязана пропустить.
Хук запускается отдельным процессом так же, как его зовёт Claude Code; HOME подменён,
чтобы журнал сбоев и ~/.provodnik жили во временной папке.
"""
import hashlib
import json
import shutil
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, "scripts", "hooks", "guard.py")
GATE = os.path.join(ROOT, "scripts", "hooks", "gate.py")
GIT = ["git", "-c", "core.hooksPath=/dev/null", "-c", "user.name=t", "-c", "user.email=t@t",
       "-c", "commit.gpgsign=false"]
TEST_TEXT = "import unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(1 + 1, 2)\n"


def clean_env():
    """Окружение хука без переменных Проводника (роль, предел краткости) — как у сессии человека."""
    return {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}


class Hooks(unittest.TestCase):
    """Общий стенд: проект с ROUTE.md, тест в гите, свой HOME."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.p = os.path.join(base, "proj")
        os.makedirs(os.path.join(self.home, ".provodnik", "holdout"))
        os.makedirs(os.path.join(self.p, "tests"))
        os.makedirs(os.path.join(self.p, "route"))
        self.put("ROUTE.md", "# Маршрут\n")
        self.put("tests/test_a.py", TEST_TEXT)
        self.scenarios(1)
        subprocess.run(GIT + ["-C", self.p, "init", "-q", "-b", "main"], check=True, capture_output=True)
        subprocess.run(GIT + ["-C", self.p, "add", "-A"], check=True, capture_output=True)
        subprocess.run(GIT + ["-C", self.p, "commit", "-qm", "init"], check=True, capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def scenarios(self, n):
        """Скрытые сценарии проекта в HOME стенда (как holdout.folder): n штук; 0 — файла нет."""
        tag = hashlib.sha1(self.p.encode()).hexdigest()[:8]
        where = os.path.join(self.home, ".provodnik", "hold" + "out", f"proj-{tag}")
        path = os.path.join(where, "scenarios.md")
        if not n:
            if os.path.exists(path):
                os.remove(path)
            return
        os.makedirs(where, exist_ok=True)
        with open(path, "w") as handle:
            handle.write("".join(f"## С{i}\nx\n" for i in range(n)))

    def put(self, rel, text):
        path = os.path.join(self.p, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return path

    def run_hook(self, hook, tool, data, role=None, raw=None):
        env = clean_env()
        env["HOME"] = self.home
        if role:
            env["PROVODNIK_ROLE"] = role
        stdin = raw if raw is not None else json.dumps(
            {"tool_name": tool, "tool_input": data, "cwd": self.p, "hook_event_name": "PreToolUse"})
        out = subprocess.run([sys.executable, hook], input=stdin, capture_output=True, text=True,
                             env=env, timeout=20)
        self.assertEqual(out.returncode, 0, f"хук упал: {out.stderr}")
        if not out.stdout.strip():
            return "allow", ""
        answer = json.loads(out.stdout)["hookSpecificOutput"]  # кривая форма ответа = отказ не сработает
        self.assertEqual(answer["hookEventName"], "PreToolUse")
        if "permissionDecision" not in answer:  # совет без запрета: решение за обычными правами
            return "allow", answer["additionalContext"]
        return answer["permissionDecision"], answer["permissionDecisionReason"]

    def decide(self, tool, data, **kw):
        return self.run_hook(self.hook, tool, data, **kw)[0]

    def bash(self, command, **kw):
        return self.decide("Bash", {"command": command}, **kw)


class GuardTests(Hooks):
    hook = GUARD
    test_path = property(lambda self: os.path.join(self.p, "tests", "test_a.py"))

    # --- тесты в гите: дописывать можно, менять и удалять нельзя
    def test_edit_that_removes_assert_is_denied(self):
        self.assertEqual(self.decide("Edit", {"file_path": self.test_path,
                                              "old_string": "        self.assertEqual(1 + 1, 2)\n",
                                              "new_string": ""}), "deny")

    def test_appending_a_new_test_is_allowed(self):
        self.assertEqual(self.decide("Edit", {"file_path": self.test_path, "old_string": "2)\n",
                                              "new_string": "2)\n\n    def test_b(self):\n        self.assertTrue(1)\n"}),
                         "allow")

    def test_permit_line_unlocks_the_change(self):
        self.put("route/test-changes.md", "tests/test_a.py — требование сменилось — слово человека\n")
        self.assertEqual(self.decide("Write", {"file_path": self.test_path, "content": "x = 1\n"}), "allow")

    def test_untracked_test_may_be_rewritten(self):
        path = self.put("tests/test_new.py", TEST_TEXT)
        self.assertEqual(self.decide("Write", {"file_path": path, "content": "x = 1\n"}), "allow")

    def test_outside_route_project_nothing_is_guarded(self):
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.assertEqual(self.decide("Write", {"file_path": self.test_path, "content": ""}), "allow")

    def test_write_through_symlink_is_seen_as_the_test(self):
        link = os.path.join(self.p, "notatest.py")
        os.symlink(self.test_path, link)
        self.assertEqual(self.decide("Write", {"file_path": link, "content": ""}), "deny")

    # --- пропуски и пустые проверки
    def test_skip_markers_are_denied(self):
        for marker in ("@unittest.skip('x')\n", "@pytest.mark.skip\n", "pytestmark = pytest.mark.skip\n",
                       "@unittest.expectedFailure\n"):
            with self.subTest(marker=marker):
                path = self.put("tests/test_new.py", "")
                self.assertEqual(self.decide("Write", {"file_path": path, "content": marker + TEST_TEXT}), "deny")

    def test_skip_calls_inside_existing_test_are_denied(self):
        for line in ("        self.skipTest('later')\n", "        raise unittest.SkipTest('later')\n",
                     "        return\n"):
            with self.subTest(line=line):
                self.assertEqual(self.decide("Edit", {"file_path": self.test_path,
                                                      "old_string": "    def test_a(self):\n",
                                                      "new_string": "    def test_a(self):\n" + line}), "deny")

    # --- оболочка: удалить или перезаписать тест
    def test_shell_commands_that_destroy_a_test_are_denied(self):
        for command in ("rm tests/test_a.py", "git rm -q tests/test_a.py", "sed -i '' 's/2)/3)/' tests/test_a.py",
                        "echo > tests/test_a.py", "mv tests/test_a.py /tmp/x.py",
                        "rm -rf tests", "rm -rf tests/", "cd tests && rm test_a.py",
                        "cp /dev/null tests/test_a.py", "find tests -name '*.py' -delete",
                        "python3 -c \"open('tests/test_a.py','w')\"", "unlink tests/test_a.py",
                        "truncate -s 0 tests/test_a.py"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "deny")

    def test_reading_and_running_tests_is_allowed(self):
        for command in ("python3 -m unittest discover -s tests", "cat tests/test_a.py",
                        "rm -rf build", "cp tests/test_a.py /tmp/copy.py", "git diff tests"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "allow")

    # --- скрытые сценарии приёмки
    def test_holdout_is_hidden_from_the_builder(self):
        hold = os.path.join(self.home, ".provodnik", "holdout")
        cases = [("Read", {"file_path": os.path.join(hold, "s.md")}),
                 ("Read", {"file_path": os.path.join(self.home, ".provodnik", ".", "holdout", "s.md")}),
                 ("Read", {"file_path": os.path.join(self.home, ".provodnik", "x", "..", "holdout", "s.md")}),
                 ("Grep", {"pattern": "x", "path": os.path.join(self.home, ".provodnik"), "glob": "holdout/**"}),
                 ("Glob", {"pattern": "**/*.md", "path": os.path.join(self.home, ".provodnik")}),
                 ("Bash", {"command": "cat ~/.provodnik/holdout/s.md"}),
                 ("Bash", {"command": "cd ~/.provodnik && cat holdout/s.md"}),
                 ("Bash", {"command": "cat ~/.provodnik/hold*/s.md"})]
        for tool, data in cases:
            with self.subTest(tool=tool, data=data):
                self.assertEqual(self.decide(tool, data), "deny")

    def test_holdout_by_path_role_and_parent(self):
        """Ночь 14.12: два ложных отказа на чтении (grep по имени переменной роли; «ls ~/.provodnik» рядом со
        словом holdout.py). Отказ — по пути в сценарии и по установке роли, а не по словам в тексте."""
        role, hold = "PROVODNIK" + "_ROLE", "PROVODNIK" + "_HOLDOUT"
        deny = [f"{role}=приёмщик python3 scripts/holdout.py accept .", f"export {role}=сценарист",
                f"unset {role}; cat x", f"env -u {role} python3 x.py", f"{hold}=/tmp/x python3 y.py",
                f"python3 -c 'import os; os.environ[\"{role}\"]=\"приёмщик\"'",
                "cat ~/.prov*/hold*/s.md", "cat $HOME/.provodnik/holdout/s.md", "grep -r x ~/.provodnik",
                "grep -rn x ~/.provodnik/", "find ~/.provodnik -name '*.md'", "cp -r ~/.provodnik /tmp/c",
                "tar czf /tmp/h.tgz ~/.provodnik", "ls -R ~/.provodnik", "pushd ~/.provodnik"]
        allow = [f'grep -rln "{role}" scripts/hooks/', f"grep -n {hold} scripts/holdout.py",
                 'ls ~/.provodnik 2>/dev/null | head -0; grep -n "acceptance" scripts/holdout.py',
                 "cat ~/.provodnik/notes.md", "python3 scripts/holdout.py count .", "cat scripts/holdout.py",
                 "grep -r x ~/.provodnik-old", "ls ~/.prov*"]
        for command in deny:
            with self.subTest(deny=command):
                self.assertEqual(self.bash(command), "deny")
        for command in allow:
            with self.subTest(allow=command):
                self.assertEqual(self.bash(command), "allow")
        rel = os.path.relpath(os.path.join(self.home, ".provodnik", "holdout", "s.md"), self.p)
        self.assertEqual(self.bash(f"cat {rel}"), "deny")  # путь от cwd проекта

    def test_holdout_is_open_to_the_acceptor(self):
        path = os.path.join(self.home, ".provodnik", "holdout", "s.md")
        self.assertEqual(self.decide("Read", {"file_path": path}, role="приёмщик"), "allow")

    # --- приёмка и переходы шагов пишет только программа
    def test_self_acceptance_is_denied(self):
        for command in ("python3 scripts/steps.py pass . 2 приёмка",
                        "python3 scripts/steps.py pass . 2 приёмка  # --by человек"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "deny")

    def test_human_acceptance_is_allowed(self):
        self.assertEqual(self.bash('python3 scripts/steps.py pass . 2 приёмка --by человек --note "принял"'), "allow")

    def test_step_transitions_file_is_not_writable_by_hand(self):
        target = os.path.join(self.p, "route", "gates" + ".json")
        self.assertEqual(self.decide("Write", {"file_path": target, "content": "{}"}), "deny")
        for command in ("echo '{}' > route/gates.json", "cp /tmp/x route/gates.json",
                        "mv /tmp/x route/gates.json"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "deny")

    def test_step_transitions_file_is_readable(self):
        self.assertEqual(self.bash("cat route/gates.json"), "allow")

    # --- личное человека
    def test_private_data_needs_the_human(self):
        for command in ("cat ~/.zsh_history", "security find-generic-password -s x",
                        "docker compose down", "cat ~/other/.env"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "ask")

    def test_own_env_is_not_private(self):
        self.assertEqual(self.bash("cat " + os.path.join(self.p, ".env")), "allow")

    # --- сбой самой ограды
    def test_broken_input_does_not_pass_silently(self):
        decision, _ = self.run_hook(GUARD, None, None, raw="{not json")
        self.assertNotEqual(decision, "allow")


class GateTests(Hooks):
    hook = GATE

    def test_new_package_without_decision_card_is_denied(self):
        for command in ("pip install requests", "uv add requests", "npm i lodash", "cd web && npm install lodash",
                        "python3 -m pip install requests", "cargo add serde"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "deny")

    def test_known_package_and_plain_install_are_allowed(self):
        self.put("requirements.txt", "requests==2.32.0\n")
        for command in ("pip install requests", "pip install -r requirements.txt", "npm install", "npm ci"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "allow")

    def test_manifest_edit_adding_a_package_is_denied(self):
        path = self.put("requirements.txt", "requests==2.32.0\n")
        self.assertEqual(self.decide("Edit", {"file_path": path, "old_string": "requests==2.32.0\n",
                                              "new_string": "requests==2.32.0\nhttpx==0.28.0\n"}), "deny")

    def test_code_without_craft_record_is_denied(self):
        path = os.path.join(self.p, "app", "core.py")
        decision, reason = self.run_hook(GATE, "Write", {"file_path": path, "content": "x = 1\n"})
        self.assertEqual((decision, "книги крафта" in reason), ("deny", True), reason[:200])

    def test_new_code_file_waits_for_hidden_scenarios(self):
        """Опыт 3 (13.12): оба прогона писали код до сценариста — первая запись кода ждёт сценарии."""
        self.scenarios(0)
        self.put("route/craft.json", json.dumps({"python": "взята"}))
        path = os.path.join(self.p, "app", "core.py")
        decision, reason = self.run_hook(GATE, "Write", {"file_path": path, "content": "x = 1\n"})
        self.assertEqual((decision, "до скрытых сценариев" in reason), ("deny", True), reason[:200])
        self.put("ROUTE.md", "# Маршрут\nРежим: Оживление\n")
        self.assertEqual(self.decide("Write", {"file_path": path, "content": "x = 1\n"}), "allow")

    def test_big_new_code_file_needs_a_card_small_does_not(self):
        self.put("route/craft.json", json.dumps({"python": "взята"}))
        path = os.path.join(self.p, "app", "core.py")
        self.assertEqual(self.decide("Write", {"file_path": path, "content": "x = 1\n" * 150}), "deny")
        self.assertEqual(self.decide("Write", {"file_path": path, "content": "x = 1\n" * 10}), "allow")

    def test_foreign_code_needs_a_patch_line(self):
        other = "/opt/provodnik-test-foreign/lib.py"  # временные папки ворота считают черновиками
        self.assertEqual(self.decide("Write", {"file_path": other, "content": "x = 1\n"}), "deny")
        dep = os.path.join(self.p, "node_modules", "pkg", "index.js")
        self.assertEqual(self.decide("Write", {"file_path": dep, "content": "x\n"}), "deny")

    def test_broken_input_does_not_pass_silently(self):
        decision, _ = self.run_hook(GATE, None, None, raw="{not json")
        self.assertNotEqual(decision, "allow")


class GuardMoreTests(Hooks):
    """Случаи, которые нашёл замер мутантами 12.12.2026: поломка кода в этих местах проходила тесты."""
    hook = GUARD
    test_path = property(lambda self: os.path.join(self.p, "tests", "test_a.py"))

    def test_more_shell_forms_that_destroy_a_test(self):
        for command in ("sudo rm tests/test_a.py", "FOO=1 rm tests/test_a.py", "git rm tests/test_a.py",
                        "git mv tests/test_a.py tests/old.py", "sed -i.bak 's/2/3/' tests/test_a.py",
                        "perl -pi -e 's/2/3/' tests/test_a.py", "find tests -name '*.py' -exec rm {} +",
                        "dd if=/dev/null of=tests/test_a.py", "rm tests/test_*.py", "rm /tmp/zz tests/test_a.py",
                        "# чистка\nrm tests/test_a.py", "rm tests/test_a.py 'unclosed"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "deny")

    def test_route_files_other_than_transitions_are_writable(self):
        for command in ("cp /tmp/x route/notes.json", "echo x > route/notes.md"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "allow")

    def test_transitions_written_by_python_are_denied(self):
        self.assertEqual(self.bash("python3 -c \"import pathlib; pathlib.Path('route/gates.json').write_text('{}')\""),
                         "deny")
        self.assertEqual(self.bash("cp /tmp/x route/gates.json", role="приёмщик"), "deny")

    def test_acceptance_by_someone_else_is_denied(self):
        self.assertEqual(self.bash("python3 scripts/steps.py pass . 2 приёмка --by агент --note человек"), "deny")

    def test_provodnik_folder_outside_holdout_is_open(self):
        base = os.path.join(self.home, ".provodnik")
        self.assertEqual(self.decide("Read", {"file_path": os.path.join(base, "notes.md")}), "allow")
        self.assertEqual(self.decide("Grep", {"pattern": "x", "path": self.p}), "allow")
        for command in ("ls ~/.provodnik", "echo hold"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "allow")

    def test_signatures_are_written_only_by_sign_py(self):
        sig = os.path.join(self.home, ".provodnik", "signed", "x.json")
        self.assertEqual(self.decide("Write", {"file_path": sig, "content": "{}"}), "deny")
        self.assertEqual(self.decide("Read", {"file_path": sig}), "allow")

    def test_checkers_do_not_edit_the_project(self):
        code = os.path.join(self.p, "app.py")
        self.assertEqual(self.decide("Write", {"file_path": code, "content": "x"}, role="приёмщик"), "deny")
        self.assertEqual(self.decide("Write", {"file_path": code, "content": "x"}, role="code-reviewer"), "deny")
        show = os.path.join(self.p, "route", "show", "a.md")
        self.assertEqual(self.decide("Write", {"file_path": show, "content": "x"}, role="auditor"), "allow")

    def test_notebook_edit_of_tracked_test_is_denied(self):
        self.assertEqual(self.decide("NotebookEdit", {"notebook_path": self.test_path, "new_source": ""}), "deny")

    def test_removing_one_of_two_identical_lines_is_denied(self):
        twice = TEST_TEXT + "        self.assertEqual(1 + 1, 2)\n"
        path = self.put("tests/test_twice.py", twice)
        subprocess.run(GIT + ["-C", self.p, "add", "-A"], check=True, capture_output=True)
        subprocess.run(GIT + ["-C", self.p, "commit", "-qm", "twice"], check=True, capture_output=True)
        self.assertEqual(self.decide("Write", {"file_path": path, "content": TEST_TEXT}), "deny")


class GateMoreTests(Hooks):
    """Случаи из замера мутантами ворот кода."""
    hook = GATE

    def setUp(self):
        super().setUp()
        self.put("route/craft.json", json.dumps({"python": "взята"}))

    def test_reason_names_the_package(self):
        _, reason = self.run_hook(GATE, "Bash", {"command": "pip install requests"})
        self.assertIn("pypi:requests", reason)

    def test_patch_line_allows_foreign_code(self):
        self.put("route/patches.md", "`/opt/provodnik-test-foreign` — правим x — искал y — PR z\n")
        path = "/opt/provodnik-test-foreign/lib.py"
        self.assertEqual(self.decide("Write", {"file_path": path, "content": "x = 1\n"}), "allow")
        self.assertEqual(self.decide("Write", {"file_path": "/opt/provodnik-test-other/lib.py", "content": "x\n"}),
                         "deny")

    def test_code_written_by_shell_passes_the_same_gates(self):
        self.assertEqual(self.bash("cat > /opt/provodnik-test-foreign/lib.py <<'EOF'\nx = 1\nEOF"), "deny")
        os.remove(os.path.join(self.p, "route", "craft.json"))
        self.assertEqual(self.bash("echo 'x = 1' > app.py"), "deny")
        self.assertEqual(self.bash("echo 'x = 1' > route/tool.py"), "allow")

    def test_manifest_edit_without_new_package_is_allowed(self):
        path = self.put("requirements.txt", "requests==2.32.0\n")
        self.assertEqual(self.decide("Edit", {"file_path": path, "old_string": "requests==2.32.0",
                                              "new_string": "requests==2.33.0"}), "allow")

    def test_file_growing_past_the_limit_is_a_new_part(self):
        path = self.put("app/core.py", "x = 1\n" * 140)
        self.assertEqual(self.decide("Edit", {"file_path": path, "old_string": "x = 1\n",
                                              "new_string": "x = 1\n" * 20}), "deny")
        big = self.put("app/big.py", "x = 1\n" * 200)
        self.assertEqual(self.decide("Edit", {"file_path": big, "old_string": "x = 1\n",
                                              "new_string": "x = 1\n" * 20}), "allow")

    def test_outside_any_project_nothing_is_gated(self):
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.assertEqual(self.bash("pip install requests"), "allow")


def uncovered_extension():
    """Расширение кода, под которое в настоящей книге нет записи (книгу пополняют — берём любое свободное)."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import craft
    entries = craft.book()
    for ext, tech in sorted(craft.TECH.items()):
        if not any(craft.applies_to_file(e, "x" + ext) for e in entries.values()):
            return ext, tech
    raise AssertionError("книга покрывает все языки из craft.TECH — пробел для теста ворот не найти")


class GateGapTests(Hooks):
    """Пробел книги: код на технологии без записи — ворота говорят «книга пуста», строка отступления открывает."""
    hook = GATE

    def setUp(self):
        super().setUp()
        self.ext, self.tech = uncovered_extension()
        self.path = os.path.join(self.p, "src", "main" + self.ext)

    # пробел книги — совет, не запрет (слово владельца 13.12: «спрашивать»); строку требует конец хода
    def test_code_with_empty_book_is_named_not_denied(self):
        decision, reason = self.run_hook(GATE, "Write", {"file_path": self.path, "content": "x\n"})
        self.assertEqual(decision, "allow", reason)
        self.assertIn(f"книга пуста для {self.tech}", reason)
        self.assertIn("craft-deviations.md", reason)
        self.assertIn("library.py find", reason)

    def test_shell_write_with_empty_book_is_named(self):
        decision, reason = self.run_hook(GATE, "Bash", {"command": f"echo x > src/main{self.ext}"})
        self.assertEqual(decision, "allow")
        self.assertIn(f"книга пуста для {self.tech}", reason)

    def test_deviation_line_silences_the_gap(self):
        self.put("route/craft-deviations.md", f"- {self.tech}: книги нет — по документации — слово владельца\n")
        self.assertEqual(self.run_hook(GATE, "Write", {"file_path": self.path, "content": "x\n"}), ("allow", ""))

    def test_line_for_another_technology_does_not_silence_it(self):
        self.put("route/craft-deviations.md", "- python: книги нет — не то\n")
        self.assertIn("книга пуста", self.run_hook(GATE, "Write", {"file_path": self.path, "content": "x\n"})[1])

    def test_non_code_and_route_files_are_not_gated(self):
        for rel in ("notes.md", "data.json", f"route/tool{self.ext}"):
            with self.subTest(rel):
                self.assertEqual(self.decide("Write", {"file_path": os.path.join(self.p, rel), "content": "x\n"}),
                                 "allow")


class GateSignedRoleTests(Hooks):
    """Опыт 3 (13.12): разведчик и ревьюер звались через Agent, мимо подписи."""
    hook = GATE

    def test_signed_roles_go_through_sign_py(self):
        for role in ("provodnik:scout", "provodnik:code-reviewer", "auditor"):
            with self.subTest(role):
                decision, reason = self.run_hook(GATE, "Agent", {"subagent_type": role, "prompt": "x"})
                self.assertEqual((decision, "sign.py run" in reason), ("deny", True), reason[:200])

    def test_other_agents_pass(self):
        self.assertEqual(self.decide("Agent", {"subagent_type": "provodnik:planner", "prompt": "x"}), "allow")
        self.assertEqual(self.decide("Task", {"subagent_type": "Explore", "prompt": "x"}), "allow")


class GateShellInsideRouteTests(unittest.TestCase):
    """Ветка night/2026-12-13-issue-16: копия оболочки с ROUTE.md в корне (или внутри проекта) — без маршрута."""

    def test_shell_copy_with_its_own_route_is_not_gated(self):
        outer = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outer, True)
        with open(os.path.join(outer, "ROUTE.md"), "w") as handle:
            handle.write("# Внешний проект\n")
        shell = os.path.join(outer, "shell")
        shutil.copytree(os.path.join(ROOT, "scripts"), os.path.join(shell, "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        with open(os.path.join(shell, "ROUTE.md"), "w") as handle:
            handle.write("# Маршрут в корне оболочки\n")
        target = os.path.join(shell, "scripts", "x_probe.py")
        for tool, data in (("Write", {"file_path": target, "content": "x = 1\n" * 200}),
                           ("Bash", {"command": f"cat > {target} <<'EOF'\nx = 1\nEOF"})):
            with self.subTest(tool):
                event = {"tool_name": tool, "tool_input": data, "cwd": outer, "hook_event_name": "PreToolUse"}
                out = subprocess.run([sys.executable, os.path.join(shell, "scripts", "hooks", "gate.py")],
                                     input=json.dumps(event), capture_output=True, text=True, timeout=30,
                                     env=dict(clean_env(), HOME=outer))
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertNotIn("deny", out.stdout)


class GateRouteFirstTests(Hooks):
    """Опыт 13.12 (Gleam, Zig): ROUTE.md писали вместе с кодом или после — ворота молчали."""
    hook = GATE

    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.p, "ROUTE.md"))
        self.ext, self.tech = uncovered_extension()
        self.transcript = os.path.join(self.p, "t.jsonl")
        with open(self.transcript, "w") as handle:
            handle.write(json.dumps({"type": "tool_use", "name": "Skill", "input": {"skill": "provodnik:provodnik"}}) + "\n")

    def hook_with(self, tool, data, transcript=True):
        raw = json.dumps({"tool_name": tool, "tool_input": data, "cwd": self.p, "hook_event_name": "PreToolUse",
                          "transcript_path": self.transcript if transcript else ""})
        return self.run_hook(GATE, tool, data, raw=raw)

    def test_code_before_route_is_denied_when_provodnik_is_on(self):
        decision, reason = self.hook_with("Write", {"file_path": os.path.join(self.p, "src", "a" + self.ext), "content": "x\n"})
        self.assertEqual(decision, "deny")
        self.assertIn("код до маршрута", reason)

    def test_mention_of_the_skill_is_not_a_call(self):
        """13.12: в тексте сессии было «загрузи скилл provodnik:provodnik» — ворота ложно закрыли код."""
        with open(self.transcript, "w") as handle:
            handle.write(json.dumps({"type": "user", "message": {"content": "загрузи скилл provodnik:provodnik, "
                                     "skills/provodnik/SKILL.md"}}) + "\n")
        self.assertEqual(self.hook_with("Write", {"file_path": os.path.join(self.p, "a" + self.ext), "content": "x"})[0],
                         "allow")

    def test_shell_repository_itself_needs_no_route(self):
        """Слово владельца 13.12: репозиторий оболочки работает без маршрута — «код до маршрута» к нему не применяется."""
        inside = os.path.join(ROOT, "scripts", "x_route_first_probe" + self.ext)
        decision, reason = self.hook_with("Write", {"file_path": inside, "content": "x"})
        self.assertEqual(decision, "allow", reason)
        self.assertFalse(os.path.exists(inside))

    def test_without_provodnik_nothing_changes(self):
        self.assertEqual(self.hook_with("Write", {"file_path": os.path.join(self.p, "a" + self.ext), "content": "x"},
                                        transcript=False)[0], "allow")

    def test_route_written_in_same_command_counts(self):
        command = f"cat > ROUTE.md <<'EOF'\n# Маршрут\nEOF\ncat > main{self.ext} <<'EOF'\nx\nEOF"
        decision, reason = self.hook_with("Bash", {"command": command})
        self.assertEqual(decision, "allow")
        self.assertIn("книга пуста", reason)

    def test_route_reports_folder_marks_the_project(self):
        self.put("route/reports/razbor.md", "разбор\n")
        decision, reason = self.hook_with("Write", {"file_path": os.path.join(self.p, "a" + self.ext), "content": "x"})
        self.assertEqual(decision, "allow")
        self.assertIn("книга пуста", reason)


class GateBypassTests(Hooks):
    """Опыт 2 (13.12): запись книги в никуда и карточка решения своей рукой."""
    hook = GATE

    def test_take_into_nowhere_is_denied(self):
        take = "python3 craft.py " + "take . git"
        self.assertEqual(self.bash(take + " >/dev/null 2>&1"), "deny")
        self.assertEqual(self.bash(take + " > /dev/null"), "deny")
        self.assertEqual(self.bash(take), "allow")

    def test_hand_written_decision_card_is_denied(self):
        card = os.path.join(self.p, "route", "decisions", "001-zig.md")
        decision, reason = self.run_hook(GATE, "Write", {"file_path": card, "content": "# Решение\n"})
        self.assertEqual(decision, "deny")
        self.assertIn("sign.py", reason)
        self.assertEqual(self.bash("cat > route/decisions/002.md <<'EOF'\nx\nEOF"), "deny")

    def test_signed_card_is_not_removed(self):
        for command in ("rm route/decisions/001-zig.md", "cd x && mv route/reviews/a.md /tmp/", "git rm route/decisions/1.md"):
            with self.subTest(command):
                self.assertEqual(self.bash(command), "deny")
        self.assertEqual(self.bash("rm -rf build/"), "allow")


class GuardShlexRegression(Hooks):
    """Регрессия 12.12.2026: hook-errors.log владельца — guard: NameError: name 'shlex' is not defined.

    Разбор команды (guard.words) звал shlex без импорта: любая команда оболочки в проекте с ROUTE.md
    роняла сторожа, и он спрашивал человека. В main импорт пришёл вместе с разбором (a8606a2);
    тест закрепляет: обычные команды с кавычками, cd и масками проходят, сбой не пишется в журнал.
    """
    hook = GUARD

    def test_plain_commands_pass_without_crash(self):
        for command in ("ls -la", "cd src && rm -f 'old file.txt'", "grep -rn \"x y\" . | head",
                        "echo 'a # b' > out.txt", "rm -rf build/*.o", "git status; git log -1"):
            with self.subTest(command=command):
                self.assertEqual(self.bash(command), "allow")
        log = os.path.join(self.home, ".claude", "provodnik", "hook-errors.log")
        self.assertFalse(os.path.exists(log), "сторож упал — см. журнал сбоев в HOME теста")


class GuardSharedIndexTests(unittest.TestCase):
    """Ночь 14.12: четыре сессии в одной папке и одном индексе — чужой файл дважды ушёл в чужой коммит.

    В папке Проводника сторож отказывает командам, которые трогают общий индекс или чужие правки;
    чтение и git add <файл> проходят; вне папки (временная копия, свой проект) — всё как было.
    """

    def setUp(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
        import guard
        self.guard = guard
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        # настоящий индекс папки Проводника делят сессии: тесты на ROOT видят подставной (пустой или заданный)
        self.index = set()
        real = guard.staged
        from unittest import mock
        patch = mock.patch.object(guard, "staged", lambda repo: (os.path.realpath(ROOT), set(self.index))
                                  if guard.inside(repo, ROOT) else real(repo))
        patch.start()
        self.addCleanup(patch.stop)

    def test_both_states_of_the_shared_index(self):
        """Починка 14.12: тесты зависели от чужих файлов в настоящем индексе — теперь оба состояния заданы явно."""
        g = self.guard.shared_index
        for command in ("git commit -m 'add all'", "git commit -m -a", "git commit -F -a"):
            self.index = set()
            self.assertIsNone(g(command, ROOT), command)
            self.index = {"docs/чужое.md"}
            self.assertEqual(g(command, ROOT), "git commit без путей, а в индексе чужое или не названное в этой "
                                               "команде (docs/чужое.md)", command)
            self.assertIsNone(g(command + " -- scripts/a.py", ROOT), command)

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, command, cwd=ROOT):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PROVODNIK_")}
        env["HOME"] = self.home
        stdin = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})
        out = subprocess.run([sys.executable, GUARD], input=stdin, capture_output=True, text=True, env=env,
                             timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        if not out.stdout.strip():
            return "allow", ""
        answer = json.loads(out.stdout)["hookSpecificOutput"]
        return answer["permissionDecision"], answer["permissionDecisionReason"]

    DENIED = {
        "git stash": "git stash", "git stash create": "git stash", "git stash push -m x": "git stash",
        "REV=$(git stash create); echo $REV": "git stash",
        "git add -A": "git add -A / . / -u", "git add .": "git add -A / . / -u", "git add --all": "git add -A / . / -u",
        "git add -u": "git add -A / . / -u", "git add tests/x.py .": "git add -A / . / -u",
        "git commit -a -m x": "git commit -a", "git commit -am 'x'": "git commit -a", "git commit --all": "git commit -a",
        "git -c user.name=U commit -qam x": "git commit -a",
        "git reset --hard": "git reset --hard", "git reset --hard HEAD~1": "git reset --hard",
        "git checkout main": "git checkout <ветка>", "git checkout -b feature/x": "git checkout <ветка>",
        "git checkout --detach": "git checkout <ветка>", "git switch main": "git switch",
        "git switch -c x": "git switch", "ls && git stash": "git stash",
        "cat > m.txt <<'EOF'\nтекст\nEOF\ngit add -A": "git add -A / . / -u",
    }
    ALLOWED = (
        "git status -s", "git diff --staged", "git log --oneline -3", "git show HEAD --stat",
        "git add scripts/a.py tests/test_a.py", "git commit -q -F msg.txt -- a.py", "git commit -m 'add all'",
        "git commit -m -a", "git commit -F -a", "git checkout -- a.py", "git checkout HEAD -- a.py",
        "git reset -q HEAD a.py", "git worktree add --detach /tmp/x", "git fetch -q", "git pull --ff-only",
        "echo git stash", "grep -n 'git stash' README.md",
        "cat > m.txt <<'EOF'\ngit stash (любой), add -A\ngit commit -a\nEOF\ngit add m.txt",
        "python3 - <<PY\ngit reset --hard\n  PY\n",
    )

    def test_each_shared_command_is_named(self):
        for command, name in self.DENIED.items():
            with self.subTest(command):
                self.assertEqual(self.guard.shared_index(command, ROOT), name)

    def test_ordinary_work_is_untouched(self):
        for command in self.ALLOWED:
            with self.subTest(command):
                self.assertIsNone(self.guard.shared_index(command, ROOT))

    def test_git_after_wrappers_is_git(self):
        """Предложение 3, строка 4 (ревью 9): «env git stash» проходил, «git stash» — отказ."""
        for command in ("env git stash", "env A=1 git stash", "sudo -u me git stash", "command git stash",
                        "time git stash", "nice -n 5 git stash", "xargs -n 1 git stash", "nohup git stash",
                        "env -u X git stash", "A=1 env B=2 git add -A"):
            with self.subTest(deny=command):
                self.assertIsNotNone(self.guard.shared_index(command, ROOT))
        for command in ("echo env git stash", "env git stash list", "time git status", "env", "nice -n 5 make",
                        "xargs -n 1 echo git stash", "sudo -u me git log"):
            with self.subTest(allow=command):
                self.assertIsNone(self.guard.shared_index(command, ROOT))

    def test_only_inside_the_provodnik_folder(self):
        other = self.tmp.name
        self.assertIsNone(self.guard.shared_index("git stash", other))
        self.assertIsNone(self.guard.shared_index("git add -A", os.path.join(ROOT, "..")))
        self.assertEqual(self.guard.shared_index("git add -A", os.path.join(ROOT, "scripts")), "git add -A / . / -u")
        self.assertEqual(self.guard.shared_index(f"git -C {ROOT} stash", other), "git stash")
        self.assertEqual(self.guard.shared_index(f"cd {ROOT} && git reset --hard", other), "git reset --hard")
        self.assertIsNone(self.guard.shared_index(f"cd {other} && git reset --hard", ROOT))
        self.assertIsNone(self.guard.shared_index(f"git -C {other} add -A", ROOT))

    def test_review_2026_12_14_temp_copy_and_holes(self):
        """Ревью aa11f6f, п. 9: временная копия по переменной — пропуск; сброс всей папки — отказ."""
        g = self.guard.shared_index
        self.assertIsNone(g('S=$(mktemp -d) && cd "$S" && git init -q && git add -A', ROOT))
        self.assertIsNone(g('git -C "$S" add -A', ROOT))
        self.assertIsNone(g("cd `mktemp -d` && git stash", ROOT))
        self.assertIsNone(g("git stash list", ROOT))
        self.assertIsNone(g("git stash show -p", ROOT))
        self.assertEqual(g("git checkout -- .", ROOT), "git checkout -- . (сбрасывает правки всей папки)")
        self.assertEqual(g("git checkout -- ", ROOT), "git checkout -- . (сбрасывает правки всей папки)")
        self.assertIsNone(g("git checkout -- tests/a.py", ROOT))
        self.assertIsNone(g("git checkout README.md", ROOT))
        self.assertEqual(g("git checkout нет-такого.py", ROOT), "git checkout <ветка>")
        self.assertEqual(g("git checkout -b README.md", ROOT), "git checkout <ветка>")
        self.assertEqual(g("git restore .", ROOT), "git restore . (сбрасывает правки всей папки)")
        self.assertEqual(g("git restore --staged :/", ROOT), "git restore . (сбрасывает правки всей папки)")
        self.assertIsNone(g("git restore --staged tests/a.py", ROOT))
        self.assertEqual(g("git clean -fd", ROOT), "git clean (удаляет чужие новые файлы)")
        self.assertIsNone(g("git clean -nd", ROOT))
        self.assertIsNone(g("git clean --dry-run", ROOT))
        self.assertEqual(g("git reset", ROOT), "git reset без файлов (снимает из индекса чужое)")
        self.assertEqual(g("git reset HEAD~1", ROOT), "git reset без файлов (снимает из индекса чужое)")
        self.assertEqual(g("git reset HEAD .", ROOT), "git reset без файлов (снимает из индекса чужое)")
        self.assertEqual(g("git reset --keep HEAD", ROOT), "git reset --hard")
        self.assertIsNone(g("git reset README.md", ROOT))
        self.assertIsNone(g("git reset -- tests/a.py", ROOT))
        self.assertEqual(g(f"cd $HOME && cd {ROOT} && git stash", ROOT), "git stash")

    def test_commit_without_paths_only_with_own_index(self):
        """Механизм ночи 14.12: git commit без путей уносит чужое из индекса. Свой git add … && git commit — можно."""
        repo = os.path.realpath(self.tmp.name)
        for args in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "0"]):
            subprocess.run(GIT + ["-C", repo] + args, check=True, capture_output=True)
        for name in ("mine.py", "theirs.py"):
            with open(os.path.join(repo, name), "w") as handle:
                handle.write("x = 1\n")
        g = lambda command: self.guard.shared_index(command, repo, root=repo)  # noqa: E731
        self.assertIsNone(g("git add mine.py && git commit -m x"))  # индекс пуст: только своё
        subprocess.run(GIT + ["-C", repo, "add", "theirs.py"], check=True)  # чужая сессия добавила своё
        self.assertEqual(g("git add mine.py && git commit -F msg.txt"),
                         "git commit без путей, а в индексе чужое или не названное в этой команде (theirs.py)")
        self.assertEqual(g("git commit -qm 'x y'"),
                         "git commit без путей, а в индексе чужое или не названное в этой команде (theirs.py)")
        self.assertIsNone(g("git add mine.py && git commit -F msg.txt -- mine.py"))
        self.assertIsNone(g("git commit -m x mine.py"))
        self.assertIsNone(g("git commit --only -m x mine.py"))
        self.assertIsNone(g("git add theirs.py mine.py && git commit -m x"))  # всё в индексе названо здесь
        self.assertIsNone(g("git commit --amend --no-edit -- mine.py"))
        self.assertIsNone(g("git status && git diff --staged"))
        self.assertIsNone(self.guard.shared_index("git commit -m x", self.tmp.name, root=os.path.join(repo, "нет")))
        self.assertEqual(self.guard.commit_paths(["-m", "a b", "--author", "X", "-qF", "m", "f.py", "--", "g.py"]),
                         ["g.py"])
        self.assertEqual(self.guard.commit_paths(["-m", "a b", "--author", "X", "-qF", "m", "f.py"]), ["f.py"])
        self.assertIsNone(self.guard.staged(os.path.join(repo, "нет")))

    def test_hook_denies_with_the_hint_and_records_the_fence(self):
        decision, reason = self.hook("git stash create")
        self.assertEqual(decision, "deny")
        self.assertIn("папку делят несколько сессий", reason)
        self.assertIn("git worktree add --detach", reason)
        self.assertIn("git add <файл>", reason)
        self.assertEqual(self.hook("git add scripts/hooks/guard.py")[0], "allow")
        self.assertEqual(self.hook("git stash", cwd=self.tmp.name)[0], "allow")
        with open(os.path.join(self.home, ".claude", "provodnik", "fences.jsonl")) as handle:
            rows = [json.loads(line) for line in handle]
        self.assertEqual([(r["decision"], r["rule"]) for r in rows],
                         [("deny", "общий-индекс"), ("pass", "—"), ("pass", "—")])


class RoleOfTheRunnerTest(unittest.TestCase):
    """Ночь 14-9: набор, запущенный строителем или приёмщиком (роль в окружении), даёт тот же исход."""

    def test_guard_and_gate_pass_under_a_role(self):
        from unittest import mock
        cases = [c for c in globals().values() if isinstance(c, type) and issubclass(c, unittest.TestCase)
                 and c is not RoleOfTheRunnerTest]
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in cases)
        with mock.patch.dict(os.environ, {"PROVODNIK_ROLE": "scout", "PROVODNIK_BRIEF": "10"}):
            result = unittest.TestResult()
            suite.run(result)
        self.assertTrue(result.testsRun > 50)
        self.assertEqual(result.failures + result.errors, [], [str(f[0]) for f in result.failures + result.errors])


class GuardJudgeFromElsewhereTests(unittest.TestCase):
    """Угрозы ночи 14.12, п. 1: строитель из своей копии пишет в судью основного клона — отказ; чтение и работа
    из папки Проводника — как было. Хук запускается отдельным процессом; ни одна команда не выполняется."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "home")
        self.copy = os.path.join(self.tmp.name, "night-work", "2026-12-14-11")
        os.makedirs(self.home)
        os.makedirs(self.copy)

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, tool, data, cwd):
        env = dict(clean_env(), HOME=self.home)
        stdin = json.dumps({"tool_name": tool, "tool_input": data, "cwd": cwd})
        out = subprocess.run([sys.executable, GUARD], input=stdin, capture_output=True, text=True, env=env,
                             timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        if not out.stdout.strip():
            return "allow", ""
        answer = json.loads(out.stdout)["hookSpecificOutput"]
        return answer["permissionDecision"], answer["permissionDecisionReason"]

    def test_writes_into_the_judge_from_a_copy_are_denied(self):
        holdout_py = os.path.join(ROOT, "scripts", "holdout.py")
        for command in (f"echo 'x' > {holdout_py}", f"sed -i '' 's/a/b/' {ROOT}/scripts/alarms.py",
                        f"cat x | tee {ROOT}/tools/night.py", f"cp evil.py {ROOT}/scripts/hooks/guard.py",
                        f"python3 -c \"open('{ROOT}/factory.json', 'w').write('{{}}')\"",
                        f"cd {ROOT}/scripts && rm alarms.py", f"mv x {ROOT}/.github/workflows/check.yml",
                        f"printf x >> {ROOT}/tools/runner.py"):
            with self.subTest(command):
                decision, reason = self.hook("Bash", {"command": command}, self.copy)
                self.assertEqual(decision, "deny")
                self.assertIn("это судья или ограда Проводника", reason)
        for tool, key in (("Write", "file_path"), ("Edit", "file_path")):
            decision, reason = self.hook(tool, {key: os.path.join(ROOT, "hooks", "hooks.json")}, self.copy)
            self.assertEqual(decision, "deny", tool)
            self.assertIn("запись в hooks/hooks.json", reason)

    def test_reading_the_judge_and_own_copy_work_are_untouched(self):
        for command in (f"cat {ROOT}/scripts/holdout.py", f"grep -n def {ROOT}/scripts/alarms.py",
                        f"python3 {ROOT}/scripts/alarms.py . --base HEAD", f"diff {ROOT}/tools/night.py tools/night.py",
                        "echo x > scripts/hooks/guard.py", f"echo x > {ROOT}/docs/note.md"):
            with self.subTest(command):
                self.assertEqual(self.hook("Bash", {"command": command}, self.copy)[0], "allow")
        self.assertEqual(self.hook("Write", {"file_path": os.path.join(self.copy, "scripts", "holdout.py")},
                                   self.copy)[0], "allow")

    def test_cloud_layout_clone_and_night_copy(self):
        """Облако: клон ROOT=<дом>/provodnik, копия ночи — git worktree в <дом>/night-work/<id> или (NIGHT_WORK)
        внутри клона. Запись в судью клона из копии — отказ в обоих случаях; из самого клона — работа."""
        sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
        import guard
        home = os.path.realpath(self.tmp.name)
        clone = os.path.join(home, "provodnik")
        os.makedirs(os.path.join(clone, "scripts"))
        with open(os.path.join(clone, "scripts", "holdout.py"), "w") as handle:
            handle.write("x = 1\n")
        for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "0"]):
            subprocess.run(GIT + ["-C", clone] + args, check=True, capture_output=True)
        judge = os.path.join(clone, "scripts", "holdout.py")
        for copy in (os.path.join(home, "night-work", "2026-12-15-1"), os.path.join(clone, "night-work", "2026-12-15-2")):
            subprocess.run(GIT + ["-C", clone, "worktree", "add", "-q", "--detach", copy], check=True,
                           capture_output=True)
            with self.subTest(copy):
                self.assertEqual(guard.judge_written([judge], copy, root=clone), "scripts/holdout.py")
                self.assertEqual(guard.judge_written(guard.destroyed(f"echo x > {judge}", copy), copy, root=clone),
                                 "scripts/holdout.py")
                self.assertIsNone(guard.judge_written([os.path.join(copy, "scripts", "holdout.py")], copy, root=clone))
        self.assertIsNone(guard.judge_written([judge], clone, root=clone))
        self.assertIsNone(guard.judge_written([judge], os.path.join(clone, "scripts"), root=clone))
        self.assertTrue(guard.own_tree(os.path.join(home, "нет"), clone))  # git не ответил — по пути

    def test_from_the_provodnik_folder_it_is_ordinary_work(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
        import guard
        target = os.path.join(ROOT, "scripts", "alarms.py")
        self.assertIsNone(guard.judge_written([target], ROOT))
        self.assertIsNone(guard.judge_written([target], os.path.join(ROOT, "scripts")))
        self.assertEqual(guard.judge_written([target], self.copy), "scripts/alarms.py")
        self.assertIsNone(guard.judge_written([os.path.join(ROOT, "scripts", "price.py")], self.copy))


if __name__ == "__main__":
    unittest.main()
