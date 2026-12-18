"""Ворота: две дыры из пачки 5 (18.12), закрытые днём, — «было открыто → отказ» и законный случай рядом.

Строка 6: слово «искал / нашёл» в route/patches.md открывало правку любого кода вне проекта.
Строка 7: код, скопированный в проект (cp, mv, install, curl -o, wget -O) или записанный через >|, 1>, &>,
проходил мимо ворот «код до скрытых сценариев»; cat > — отказ.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_hooks  # noqa: E402

sys.path.insert(0, os.path.join(test_hooks.ROOT, "scripts", "hooks"))
import gate  # noqa: E402

FOREIGN = "/opt/provodnik-test-foreign/lib.py"  # временные папки ворота считают черновиками


class PatchLineTests(test_hooks.Hooks):
    hook = test_hooks.GATE

    def write(self, path=FOREIGN):
        return self.decide("Write", {"file_path": path, "content": "x = 1\n"})

    def test_words_in_a_patch_line_do_not_open_foreign_code(self):
        for line in ("- `vendor/x` — правим a — искал / нашёл — форк",
                     "- `node_modules/y` — правим ~ иногда — patch-package",
                     "- `/` — всё", "- `~` — всё", "- `~/` — всё", "- `/opt` — всё",
                     "- /opt/provodnik-test-foreign — без кавычек",
                     "- `" + os.path.dirname(os.path.expanduser("~")) + "` — родитель домашней"):
            with self.subTest(line):
                self.put("route/patches.md", line + "\n")
                self.assertEqual(self.write(), "deny")

    def test_named_folder_still_opens_its_code(self):
        for line in ("`/opt/provodnik-test-foreign` — правим x — искал y — PR z",
                     "\"/opt/provodnik-test-foreign/\" — правим x — искал / нашёл — форк",
                     "'/opt/provodnik-test-foreign' — правим x — искал y — PR z"):
            with self.subTest(line):
                self.put("route/patches.md", line + "\n")
                self.assertEqual(self.write(), "allow")
                self.assertEqual(self.write("/opt/provodnik-test-other/lib.py"), "deny")

    def test_dependency_inside_the_project(self):
        dep = os.path.join(self.p, "node_modules", "pkg", "index.js")
        self.put("route/patches.md", "- `node_modules/pkg` — правим x — искал y — patch-package\n")
        foreign = "правка чужого кода"  # дальше по своему коду идут обычные ворота (книга крафта)
        self.assertNotIn(foreign, self.run_hook(self.hook, "Write", {"file_path": dep, "content": "x\n"})[1])
        other = os.path.join(self.p, "node_modules", "other", "index.js")
        self.assertIn(foreign, self.run_hook(self.hook, "Write", {"file_path": other, "content": "x\n"})[1])

    def test_patch_paths(self):
        home = "/w/proj"
        self.assertEqual(gate.patch_paths("`vendor/x` — искал / нашёл", home), [os.path.join(home, "vendor/x")])
        self.assertEqual(gate.patch_paths("`/a/b/` и `/` и `/c`", home), ["/a/b"])
        self.assertEqual(gate.patch_paths("и/или, ~ и /", home), [])


class CopiedCodeTests(test_hooks.Hooks):
    """Проект со сценариями = 0: новый файл кода — отказ «код до скрытых сценариев», каким бы путём он ни лёг."""
    hook = test_hooks.GATE

    def setUp(self):
        super().setUp()
        self.scenarios(0)

    def test_every_way_to_lay_new_code_is_gated(self):
        for command in ("cp /tmp/draft.py src_new.py", "mv /tmp/draft.py src_new.py",
                        "install -m 644 /tmp/draft.py src_new.py", "sudo cp /tmp/draft.py ./src_new.py",
                        "mkdir -p src && cp /tmp/src_new.py src/", "cp -t src /tmp/src_new.py",
                        "curl -s -o src_new.py http://localhost/x", "curl --output=src_new.py http://localhost/x",
                        "wget -q -O src_new.py http://localhost/x",
                        "echo 'x = 1' >| src_new.py", "echo 'x = 1' 1> src_new.py", "echo 'x = 1' &> src_new.py",
                        "cat > src_new.py <<'EOF'\nx = 1\nEOF"):
            with self.subTest(command):
                decision, reason = self.run_hook(self.hook, "Bash", {"command": command})
                self.assertEqual(decision, "deny")
                self.assertIn("код до скрытых сценариев", reason)

    def test_copies_that_are_not_new_code_pass(self):
        for command in ("cp /tmp/notes.md docs.md", "cp ROUTE.md /tmp/route-copy.md", "curl -s http://localhost/x",
                        "make 2>&1 | tail -3", "echo x >&2", "cp -r /tmp/dir", "ls > /tmp/list.txt"):
            with self.subTest(command):
                self.assertEqual(self.bash(command), "allow")

    def test_copied_to(self):
        self.assertEqual(gate.copied_to("cp a.py b.py && mv c.md d.md", self.p), ["b.py", "d.md"])
        self.assertEqual(gate.copied_to("cp a.py x.py tests/", self.p), ["tests/a.py", "tests/x.py"])
        self.assertEqual(gate.copied_to("cp a.py tests", self.p), ["tests/a.py"])
        self.assertEqual(gate.copied_to("A=1 nice cp a.py b.py", self.p), ["b.py"])
        self.assertEqual(gate.copied_to("cp a.py", self.p), [])
        self.assertEqual(gate.copied_to("wget --output-document=a.js u; curl -o b.ts u", self.p), ["a.js", "b.ts"])
        self.assertEqual(gate.copied_to("echo cp a.py b.py", self.p), [])

    def test_review_2026_12_18_redirects_and_target_folder(self):
        """Ревью security-reviewer 18.12: хвост перенаправления выдавался за цель, склеенный -t терялся."""
        for command in ("cp /tmp/a.py src/b.py 2>/dev/null", "cp /tmp/a.py src/b.py 2> /dev/null",
                        "cp /tmp/a.py src/b.py &> log.txt", "cp /tmp/a.py src/b.py 2>&1", "cp /tmp/a.py src/b.py >out.txt",
                        "cp /tmp/a.py src/b.py < /dev/null"):
            with self.subTest(command):
                self.assertEqual(gate.copied_to(command, self.p), ["src/b.py"])
        self.assertEqual(gate.copied_to("cp -rt src /tmp/b.py", self.p), ["src/b.py"])
        self.assertEqual(gate.copied_to("cp --target-directory=src /tmp/b.py", self.p), ["src/b.py"])
        decision, reason = self.run_hook(self.hook, "Bash", {"command": "cp /tmp/draft.py src_new.py 2>/dev/null"})
        self.assertEqual(decision, "deny")
        self.assertIn("код до скрытых сценариев", reason)


if __name__ == "__main__":
    unittest.main()
