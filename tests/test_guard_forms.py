"""Формы команд, которые сторож обязан узнать, — по одной на каждое слово его списков.

Замер мутантами 18.12: guard.py 78 % (563 из 720 @053b72b). Выжили слова списков: ERASE, LAST_IS_TARGET, обёртки
перед командой, опции git со значением, WIDE. Тесты брали одно-два слова из списка, остальные можно было вычеркнуть
молча — и `shred tests/test_a.py` или `git --git-dir .git stash` прошли бы мимо ограды. Здесь каждое слово —
отдельный случай, и рядом случай, который ограда обязана пропустить.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts", "hooks"))
import guard  # noqa: E402


class DestroyedTests(unittest.TestCase):
    """guard.destroyed: какие пути команда удаляет, переносит или перезаписывает."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.realpath(self.tmp.name)
        os.makedirs(os.path.join(self.p, "tests"))
        for name in ("test_a.py", "test_b.py", "helper.py"):
            with open(os.path.join(self.p, "tests", name), "w") as handle:
                handle.write("x = 1\n")
        self.test = os.path.join(self.p, "tests", "test_a.py")

    def tearDown(self):
        self.tmp.cleanup()

    def hits(self, command, cwd=None):
        return guard.destroyed(command, cwd or self.p)

    def test_each_erasing_verb(self):
        for command in ("rm tests/test_a.py", "unlink tests/test_a.py", "shred -u tests/test_a.py",
                        "truncate -s 0 tests/test_a.py", "mv tests/test_a.py /tmp/x", "echo x | tee tests/test_a.py",
                        "/bin/rm -f tests/test_a.py"):
            with self.subTest(command):
                self.assertIn(self.test, self.hits(command))

    def test_copy_and_link_overwrite_only_the_last_argument(self):
        for verb in ("cp", "install", "ln -sf", "rsync -a"):
            with self.subTest(verb):
                self.assertEqual(self.hits(f"{verb} tests/test_a.py tests/test_b.py"),
                                 [os.path.join(self.p, "tests", "test_b.py")])

    def test_copy_into_a_folder_hits_only_the_source_name(self):
        tests = os.path.join(self.p, "tests")
        new = os.path.join(tests, "new.py")
        for verb in ("cp", "install", "ln -s", "rsync -a"):
            for folder in ("tests", "tests/"):
                with self.subTest(verb=verb, folder=folder):
                    self.assertEqual(self.hits(f"{verb} lib/new.py {folder}"), [new])
                    self.assertEqual(self.hits(f"{verb} /x/test_a.py {folder}"), [self.test])
                    self.assertEqual(self.hits(f"{verb} new.py /x/test_a.py {folder}"), [new, self.test])
            with self.subTest(verb=verb, form="цель — файл"):
                self.assertEqual(self.hits(f"{verb} other.py tests/test_a.py"), [self.test])
        self.assertEqual(self.hits("cp new.py fresh/"), [os.path.join(self.p, "fresh", "new.py")])
        self.assertEqual(self.hits("cp test_a.py ."), [os.path.join(self.p, "test_a.py")])
        self.assertEqual(sorted(self.hits("cp tests/test_*.py tests/")),
                         [self.test, os.path.join(tests, "test_b.py")])

    def test_copy_with_an_unknown_name_hits_the_whole_folder(self):
        tests = os.path.join(self.p, "tests")
        for command in ("cp -r lib/ tests", "cp -r lib/. tests", "rsync -a lib/ tests/", "cp $F tests/",
                        "cp $(ls) tests/", "cp {new,test_a}.py tests/", "cp none_*.py tests/",
                        "cp -T lib tests", "cp x.py --target-directory tests", "cp x.py -t tests",
                        "rsync -aR lib/new.py tests/", "rsync -a --files-from list lib tests/",
                        "rsync -a host: tests/", "cp --parents lib/new.py tests/"):
            with self.subTest(command):
                self.assertIn(tests, self.hits(command))

    def test_mask_after_another_command_hits_the_whole_folder(self):
        tests = os.path.join(self.p, "tests")
        for command in ("cp /x/evil.py tests/test_b.py && cp tests/test_*.py tests/",
                        "make; cp tests/test_*.py tests/", "gen | cp tests/test_*.py tests/",
                        "make\ncp tests/test_*.py tests/", "cp /x/evil.py lib/test_a.py & cp lib/*.py tests/"):
            with self.subTest(command):
                self.assertIn(tests, self.hits(command))
        for command in ("cd . && cp tests/test_*.py tests/", "cp tests/test_*.py tests/ 2>&1"):
            with self.subTest(command):
                self.assertNotIn(tests, self.hits(command))
        self.assertEqual(self.hits("make && cp lib/new.py tests/"), [os.path.join(tests, "new.py")])

    def test_no_dereference_matters_only_for_ln(self):
        tests = os.path.join(self.p, "tests")
        for command in ("ln -sfn lib tests", "ln -s --no-dereference lib tests",
                        "ln -s --no-target-directory lib tests", "cp --no-target-directory lib tests"):
            with self.subTest(command):
                self.assertEqual(self.hits(command), [tests])
        self.assertEqual(self.hits("cp --no-dereference new.py tests/"), [os.path.join(tests, "new.py")])

    def test_folder_named_by_option_before_the_file(self):
        new = os.path.join(self.p, "tests", "new.py")
        forms = ("-t tests", "-t tests/", "-ttests", "-ft tests", "--target-directory tests",
                 "--target-directory=tests", "--target=tests")
        for verb in ("cp", "install", "ln -s"):
            for form in forms:
                with self.subTest(verb=verb, form=form):
                    self.assertEqual(self.hits(f"{verb} {form} /x/test_a.py"), [self.test])
                    self.assertEqual(self.hits(f"{verb} {form} lib/new.py /x/test_a.py"), [new, self.test])
                    self.assertEqual(self.hits(f"{verb} {form} lib/new.py"), [new])
        tests = os.path.join(self.p, "tests")
        for command in ("cp -t tests $F", "cp -r -t tests lib/.", "cp --parents -t tests lib/new.py"):
            with self.subTest(command):
                self.assertEqual(self.hits(command), [tests])
        self.assertEqual(self.hits("cp -St other.py tests/test_a.py"), [self.test], "-St — это суффикс, не папка")

    def test_redirection_is_not_the_copy_target(self):
        new = os.path.join(self.p, "tests", "new.py")
        for tail in ("2>&1", ">&2", "2>/dev/null", "< /dev/null", "&"):
            with self.subTest(tail):
                for command, path in (("cp /x/test_a.py tests/", self.test), ("cp -t tests /x/test_a.py", self.test),
                                      ("cp lib/new.py tests/", new)):
                    hit = [h for h in self.hits(f"{command} {tail}") if h != "/dev/null"]
                    self.assertEqual(hit, [path], command)
        self.assertEqual(set(self.hits("cp /x/test_a.py tests/>log")), {self.test, os.path.join(self.p, "log")})
        for redirect in ("> tests/test_a.py", "2>tests/test_a.py", "2> 'tests/test_a.py'", "&>tests/test_a.py"):
            with self.subTest(redirect):
                self.assertIn(self.test, self.hits(f"cp lib/new.py /x/out {redirect}"))
        self.assertIn(os.path.join(self.p, "tests", ">x"), self.hits("cp '>x' tests/"), "в кавычках — это имя файла")

    def test_wrappers_before_the_verb(self):
        for prefix in ("sudo", "command", "exec", "nohup", "time", "A=1", "A=1 B=2 sudo"):
            with self.subTest(prefix):
                self.assertEqual(self.hits(f"{prefix} rm tests/test_a.py"), [self.test])
        self.assertEqual(self.hits("nice rm tests/test_a.py"), [], "nice — не в списке разрушителя")

    def test_git_rm_and_mv(self):
        self.assertEqual(self.hits("git rm -q tests/test_a.py"), [self.test])
        self.assertEqual(self.hits("git mv tests/test_a.py tests/test_c.py"),
                         [self.test, os.path.join(self.p, "tests", "test_c.py")])
        self.assertEqual(self.hits("git add tests/test_a.py"), [])
        self.assertEqual(self.hits("git log tests/test_a.py"), [])

    def test_in_place_edit_skips_the_script(self):
        for command in ("sed -i 's/1/2/' tests/test_a.py", "sed -i.bak 's/1/2/' tests/test_a.py",
                        "perl -pi -e 's/1/2/' tests/test_a.py"):
            with self.subTest(command):
                hit = self.hits(command)
                self.assertIn(self.test, hit)
                self.assertFalse(any("s/1/2/" in h for h in hit), hit)
        self.assertEqual(self.hits("sed 's/1/2/' tests/test_a.py"), [])
        self.assertEqual(self.hits("perl -pe 's/1/2/' tests/test_a.py"), [])

    def test_find_with_delete_or_exec(self):
        tests = os.path.join(self.p, "tests")
        self.assertEqual(self.hits("find tests -name '*.py' -delete"), [tests])
        self.assertEqual(self.hits("find tests -name x -exec rm {} ;"), [tests])
        self.assertEqual(self.hits("find tests -name '*.py'"), [])

    def test_dd_output(self):
        self.assertEqual(self.hits("dd if=/dev/zero of=tests/test_a.py count=1"), [self.test])
        self.assertEqual(self.hits("dd if=tests/test_a.py of=/dev/null"), ["/dev/null"])

    def test_glob_is_expanded(self):
        self.assertEqual(sorted(self.hits("rm tests/test_*.py")),
                         [self.test, os.path.join(self.p, "tests", "test_b.py")])
        self.assertEqual(self.hits("rm tests/nothing_*.py"), [os.path.join(self.p, "tests", "nothing_*.py")])

    def test_cd_moves_the_base(self):
        self.assertEqual(self.hits("cd tests && rm test_a.py"), [self.test])
        with mock.patch.dict(os.environ, {"HOME": self.p}):
            self.assertEqual(self.hits("cd && rm tests/test_a.py", cwd="/"), [self.test])

    def test_redirections(self):
        self.assertEqual(self.hits("echo x > tests/test_a.py"), [self.test])
        self.assertEqual(self.hits("echo x >> 'tests/test_a.py'"), [self.test])
        self.assertEqual(self.hits("make 2> tests/test_a.py"), [])
        self.assertEqual(self.hits("python3 -c \"open('tests/test_a.py', 'w')\""), [self.test])
        self.assertEqual(self.hits("python3 -c \"open('tests/test_a.py', 'r')\""), [])

    def test_both_streams_and_forced_redirections_overwrite(self):
        for command in ("echo x &> tests/test_a.py", "echo x &>tests/test_a.py", "echo x >| tests/test_a.py",
                        "echo x >|tests/test_a.py", "echo x>| 'tests/test_a.py'"):
            with self.subTest(command):
                self.assertEqual(self.hits(command), [self.test])
        for command in ("echo x &>> tests/test_a.py", "echo x >&2"):
            with self.subTest(command):
                self.assertEqual(self.hits(command), [])
        self.assertEqual(self.hits("cp /x/test_a.py tests/ >| log"),
                         [self.test, os.path.join(self.p, "log"), os.path.join(self.p, "log")])
        self.assertEqual(self.hits("echo \\>| tee tests/test_a.py"), [self.test], "\\> — буква, дальше труба")

    def test_python_erasing_calls(self):
        for code in ("import os; os.remove('tests/test_a.py')", "import os; os.unlink('tests/test_a.py')",
                     "import shutil; shutil.rmtree('tests/test_a.py')",
                     "from pathlib import Path; Path('tests/test_a.py').unlink()",
                     "from pathlib import Path; Path('tests/test_a.py').write_text('')"):
            with self.subTest(code):
                self.assertEqual(self.hits(f'python3 -c "{code}"'), [self.test])
        self.assertEqual(self.hits('python3 -c "os.remove(\\"tests/test_a.py\\")"'), [self.test])
        self.assertEqual(self.hits('''python3 -c "import os; os.path.exists('tests/test_a.py')"'''), [])


class GitCallTests(unittest.TestCase):
    """Обёртки перед git и опции git со значением: вызов git узнаётся при любой из них."""

    def test_each_wrapper_option_with_a_value(self):
        for wrapper, options in guard.WRAPPER_VALUE_OPTS.items():
            for option in options:
                with self.subTest(wrapper=wrapper, option=option):
                    self.assertEqual(guard.shared_index(f"{wrapper} {option} v git stash", ROOT), "git stash")
        self.assertEqual(sorted(guard.WRAPPER_VALUE_OPTS),
                         ["env", "nice", "sudo", "xargs"])
        self.assertEqual(guard.WRAPPER_VALUE_OPTS["sudo"], ("-u", "-g", "-C", "-h", "-p"))
        self.assertEqual(guard.WRAPPER_VALUE_OPTS["env"], ("-u", "-C", "-S"))
        self.assertEqual(guard.WRAPPER_VALUE_OPTS["nice"], ("-n",))
        self.assertEqual(guard.WRAPPER_VALUE_OPTS["xargs"], ("-n", "-I", "-P", "-L", "-s", "-E", "-d", "-a"))

    def test_each_wrapper(self):
        for wrapper in ("env", "sudo", "command", "time", "nice", "xargs", "nohup", "exec"):
            with self.subTest(wrapper):
                self.assertEqual(guard.git_calls([wrapper, "git", "stash"]), [["stash"]])
                self.assertEqual(guard.git_calls([wrapper, "-x", "git", "stash"]), [["stash"]])
        self.assertEqual(guard.git_calls(["echo", "git", "stash"]), [])

    def test_git_options_with_a_value(self):
        for option in ("-C .", "-c a=b", "--git-dir .git", "--work-tree .", "--namespace n"):
            with self.subTest(option):
                self.assertEqual(guard.shared_index(f"git {option} stash", ROOT), "git stash")
        self.assertIsNone(guard.shared_index("git -C /nowhere/else stash", ROOT))

    def test_substitution_calls(self):
        self.assertEqual(guard.git_calls(["X=$(git", "stash", "create)"]), [["stash", "create"]])
        self.assertEqual(guard.git_calls(["echo", "`git", "stash`"]), [["stash"]])


class SharedFormsTests(unittest.TestCase):
    """Каждое слово «вся папка» и каждая опция, которая сбрасывает чужие правки."""

    def test_wide_paths(self):
        for path in (".", "./", ":/", "'*'", ":"):
            with self.subTest(path):
                self.assertEqual(guard.shared_index(f"git add {path}", ROOT), "git add -A / . / -u")
                self.assertEqual(guard.shared_index(f"git restore -- {path}", ROOT),
                                 "git restore . (сбрасывает правки всей папки)")
        self.assertEqual(guard.shared_index("git add --update", ROOT), "git add -A / . / -u")
        self.assertIsNone(guard.shared_index("git add docs/x.md", ROOT))
        self.assertIsNone(guard.shared_index("git restore -- docs/x.md", ROOT))
        self.assertEqual(guard.shared_index("git restore", ROOT), "git restore . (сбрасывает правки всей папки)")
        self.assertIsNone(guard.shared_index("git restore --staged docs/x.md", ROOT))

    def test_reset_forms(self):
        for option in ("--hard", "--keep", "--merge"):
            with self.subTest(option):
                self.assertEqual(guard.shared_index(f"git reset {option}", ROOT), "git reset --hard")
        self.assertEqual(guard.shared_index("git reset", ROOT), "git reset без файлов (снимает из индекса чужое)")
        self.assertEqual(guard.shared_index("git reset -- .", ROOT),
                         "git reset без файлов (снимает из индекса чужое)")
        self.assertIsNone(guard.shared_index("git reset -q -- docs/x.md", ROOT))
        self.assertIsNone(guard.shared_index("git reset HEAD README.md", ROOT))

    def test_clean_needs_dry_run(self):
        for command in ("git clean -n", "git clean --dry-run", "git clean -fdn", "git clean -nd"):
            with self.subTest(allow=command):
                self.assertIsNone(guard.shared_index(command, ROOT))
        for command in ("git clean -fd", "git clean -f", "git clean --force"):
            with self.subTest(deny=command):
                self.assertEqual(guard.shared_index(command, ROOT), "git clean (удаляет чужие новые файлы)")

    def test_checkout_forms(self):
        for command in ("git checkout -B x", "git checkout -b x README.md", "git checkout nowhere-branch"):
            with self.subTest(deny=command):
                self.assertEqual(guard.shared_index(command, ROOT), "git checkout <ветка>")
        self.assertEqual(guard.shared_index("git checkout -- .", ROOT),
                         "git checkout -- . (сбрасывает правки всей папки)")
        self.assertIsNone(guard.shared_index("git checkout README.md", ROOT))

    def test_stash_reading_is_allowed(self):
        self.assertIsNone(guard.shared_index("git stash list", ROOT))
        self.assertIsNone(guard.shared_index("git stash show", ROOT))
        self.assertEqual(guard.shared_index("git stash pop", ROOT), "git stash")


class CommitPathTests(unittest.TestCase):
    """guard.commit_paths: значения опций коммита — не пути; commit_all: -a в склейке флагов."""

    def test_each_option_value_is_not_a_path(self):
        for option in sorted(guard.COMMIT_VALUES):
            with self.subTest(option):
                self.assertEqual(guard.commit_paths([option, "value", "a.py"]), ["a.py"])
        self.assertEqual(len(guard.COMMIT_VALUES), 16)
        for option in ("--message", "--file", "--author", "--date", "--cleanup", "--fixup", "--squash",
                       "--trailer", "--template", "--reuse-message", "--reedit-message"):
            self.assertIn(option, guard.COMMIT_VALUES)

    def test_short_flags(self):
        self.assertEqual(guard.commit_paths(["-qm", "msg", "a.py"]), ["a.py"])
        self.assertEqual(guard.commit_paths(["-q", "a.py"]), ["a.py"])
        self.assertEqual(guard.commit_paths(["--amend", "a.py"]), ["a.py"])
        self.assertEqual(guard.commit_paths(["-m", "x", "--", "-a.py"]), ["-a.py"])
        self.assertEqual(guard.commit_paths(["-m", "x"]), [])

    def test_commit_all(self):
        for args in (["-a"], ["--all"], ["-am", "x"], ["-qa"], ["-m", "x", "-a"]):
            with self.subTest(args):
                self.assertTrue(guard.commit_all(args))
        for args in (["-m", "-a"], ["-F", "-a"], ["-C", "-a"], ["-c", "-a"], ["-t", "-a"], ["-qm", "-a"], []):
            with self.subTest(args):
                self.assertFalse(guard.commit_all(args))


if __name__ == "__main__":
    unittest.main()
