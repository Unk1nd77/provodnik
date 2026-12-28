"""Карточки решений decisions.py: поля, вердикты, подпись, что покрыто, большие новые части, наследство.

Карточки пишутся по форме skills/provodnik/templates/decision.md (это наш формат, не чужой).
Подписи sign.py живут во временной папке.
"""
import builtins
import contextlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)
import decisions  # noqa: E402
import sign  # noqa: E402


@contextlib.contextmanager
def unreadable(*paths):
    """Файл, который нельзя прочитать. Не chmod 0: root (облако, контейнеры) читает и такие — тест зависел
    бы от того, кто его запускает (правило 9; найдено облачным пилотом В1)."""
    real, locked = builtins.open, {os.path.realpath(p) for p in paths}

    def guarded(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and os.path.realpath(file) in locked:
            raise PermissionError(13, "Permission denied", file)
        return real(file, *args, **kwargs)

    with mock.patch("builtins.open", guarded):
        yield

OLD = "2026-12-01"  # до даты подписей: подпись не нужна


def card(verdict="взять готовое", covers="pypi:requests", checked=OLD, removes="ничего", links=2, seen=2,
         rakes=1, extra=""):
    rows = "".join(f"| Вариант {i} | 1.{i} | да | https://example.org/{i} |\n" for i in range(seen))
    rake = "".join(f"| грабли {i} | обходим | https://example.org/r{i} |\n" for i in range(rakes))
    refs = " ".join(f"https://source.example/{i}" for i in range(links))
    return (f"# Решение 001: работа\n\nРабота: ходить в сеть\nВердикт: {verdict}\nВыбрано: requests 2.32\n"
            f"Покрывает: {covers}\nПроверено: {checked}\nУбираем: {removes}\nЦена: 0\n{extra}\n"
            f"## Что смотрел\n\n| Вариант | Версия | Берём? | Источник |\n|---|---|---|---|\n{rows}\n"
            f"## Чужие грабли\n\n| На чём | Что мы | Источник |\n|---|---|---|\n{rake}\n"
            f"## Как это устроено у других\n\n{refs}\n")


class Cards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.p = os.path.join(os.path.realpath(self.tmp.name), "proj")
        os.makedirs(self.p)
        self.saved = sign.SIGNED
        sign.SIGNED = os.path.join(os.path.realpath(self.tmp.name), "signed")

    def tearDown(self):
        sign.SIGNED = self.saved
        self.tmp.cleanup()

    def put(self, rel, text):
        path = os.path.join(self.p, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            handle.write(text)
        return rel

    def commit_old(self):
        """Карточки проекта были в git до даты подписей: без такой истории подпись нужна любой карточке."""
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_DATE=f"{OLD}T12:00:00", GIT_COMMITTER_DATE=f"{OLD}T12:00:00")
        for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "старое", "--allow-empty"]):
            subprocess.run(["git", "-C", self.p, "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                           check=True, capture_output=True, env=env, timeout=60)

    def problems(self, text):
        self.put("route/decisions/001-x.md", text)
        self.commit_old()
        cards = [c for c in decisions.load(self.p) if c["file"].endswith("001-x.md")]
        return cards[0]["problems"]


class FieldsTest(Cards):
    def test_good_card(self):
        self.put("route/decisions/001-x.md", card(covers="pypi:requests; `src/net/`, —"))
        self.commit_old()
        loaded, = decisions.load(self.p)
        self.assertEqual(loaded["problems"], [])
        self.assertEqual(loaded["covers"], ["pypi:requests", "src/net/"])
        self.assertEqual((loaded["job"], loaded["checked"], loaded["removes"]), ("ходить в сеть", OLD, "ничего"))

    def test_field_forms(self):
        text = "**Вердикт:** писать своё\nработа: мелкая\n  Убираем: старое\nПокрывает: \n"
        self.assertEqual(decisions.field(text, "Вердикт"), "писать своё")
        self.assertEqual(decisions.field(text, "Работа"), "мелкая")
        self.assertEqual(decisions.field(text, "Убираем"), "")  # с отступом — не поле
        self.assertEqual(decisions.field(text, "Покрывает"), "")

    def test_empty_fields_without_trailing_space_are_problems(self):
        """Строка «Убираем:» без значения и без пробела читается как значение «:» — и карточка годна."""
        text = card().replace("Покрывает: pypi:requests", "Покрывает:").replace("Убираем: ничего", "Убираем:")
        found = " ".join(self.problems(text))
        self.assertIn("пустая строка «Покрывает»", found)
        self.assertIn("нет строки «Убираем»", found)

    def test_verdicts_are_normalized(self):
        for written, verdict in (("Писать свое", "писать своё"), ("взять готовое — потому что есть", "взять готовое"),
                                 ("Взять и подогнать", "взять и подогнать")):
            self.put("route/decisions/001-x.md", card(verdict=written))
            self.assertEqual(decisions.load(self.p)[0]["verdict"], verdict)
        self.assertIn("вердикт должен быть одним из", self.problems(card(verdict="подумать"))[0])
        self.assertEqual(decisions.load(self.p)[0]["verdict"], "подумать")  # непонятный вердикт виден как есть

    def test_exactly_two_links_and_five_letters_are_enough(self):
        self.assertEqual(self.problems(card(links=0, seen=2, rakes=0, verdict="не решена",
                                            extra="Почему не решена: трудно")), [])
        text = "Работа: x\nВердикт: по слову пользователя\nПокрывает: npm:a\nСлова пользователя: «да!»\n"
        self.assertEqual(self.problems(text), [])

    def test_unreadable_and_broken_cards(self):
        self.put("route/decisions/000-a.md", card())
        self.put("route/decisions/001-x.md", card())
        with open(os.path.join(self.p, "route", "decisions", "001-x.md"), "ab") as handle:
            handle.write(b"\xff\xfe")
        with unreadable(os.path.join(self.p, "route", "decisions", "000-a.md")):
            loaded = decisions.load(self.p)
        self.assertEqual([c["file"] for c in loaded], [os.path.join("route", "decisions", "001-x.md")])

    def test_each_missing_part_is_named(self):
        cases = {"пустая строка «Покрывает»": card(covers="—"),
                 "нет даты «Проверено»": card(checked="вчера"),
                 "меньше двух ссылок": card(links=0, seen=1, rakes=0),
                 "меньше двух вариантов": card(seen=1),
                 "«Чужие грабли» пуста": card(rakes=0),
                 "нет строки «Убираем»": card(removes="")}
        for problem, text in cases.items():
            with self.subTest(problem=problem):
                self.assertTrue(any(problem in p for p in self.problems(text)), self.problems(text))
        self.assertEqual(self.problems(card(links=0, seen=2, rakes=0, verdict="не решена",
                                            extra="Почему не решена: трудно — https://x.example/1")), [])

    def test_template_placeholder_rows_do_not_count(self):
        text = card(seen=0, rakes=0).replace("|---|---|---|---|\n", "|---|---|---|---|\n| … | … | … | … |\n| — | — | — | — |\n")
        found = self.problems(text)
        self.assertTrue(any("меньше двух вариантов" in p for p in found))

    def test_unsolved_needs_a_reason_from_the_list(self):
        self.assertIn("«Почему не решена»", " ".join(self.problems(card(verdict="не решена", rakes=0,
                                                                         extra="Почему не решена: лень"))))
        self.assertEqual(self.problems(card(verdict="не решена", rakes=0,
                                            extra="Почему не решена: Решают иначе — ссылка")), [])

    def test_from_memory_sources_are_guesses(self):
        text = card().replace("| да | https://example.org/1 |", "| да | по памяти |")
        self.assertIn("«по памяти / не проверено»", " ".join(self.problems(text)))
        text = card().replace("| обходим | https://example.org/r0 |", "| обходим | Не проверено |")
        self.assertIn("«по памяти / не проверено»", " ".join(self.problems(text)))

    def test_users_word_needs_the_words_only(self):
        text = "Работа: x\nВердикт: по слову пользователя\nПокрывает: npm:left-pad\n"
        self.assertIn("«Слова пользователя»", self.problems(text + "Слова пользователя: «да»\n")[0])
        self.assertEqual(self.problems(text + "Слова пользователя: «берём его, я так решил»\n"), [])


class SignatureTest(Cards):
    def test_new_card_must_be_signed_and_unchanged(self):
        rel = self.put("route/decisions/001-x.md", card(checked=sign.SINCE))
        self.assertIn("не подписана разведчиком", decisions.load(self.p)[0]["problems"][0])
        sign.stamp(self.p, rel, "scout", "pass")
        self.assertEqual(decisions.load(self.p)[0]["problems"], [])
        self.put(rel, card(checked=sign.SINCE) + "\nдописано строителем\n")
        self.assertEqual(len(decisions.load(self.p)[0]["problems"]), 1)

    def test_old_cards_and_users_word_need_no_signature(self):
        self.put("route/decisions/001-x.md", card(checked="2026-12-04"))
        self.put("route/decisions/002-y.md", "Вердикт: по слову пользователя\nПокрывает: npm:x\nПроверено: 2026-12-10\n"
                                             "Слова пользователя: «ставим x»\n")
        self.commit_old()
        self.assertEqual([c["problems"] for c in decisions.load(self.p)], [[], []])

    def test_without_git_checked_field_does_not_excuse_from_signature(self):
        rel = self.put("route/decisions/001-x.md", card(checked="2026-12-04"))
        problem, = decisions.load(self.p)[0]["problems"]
        self.assertIn("не подписана разведчиком", problem)
        sign.stamp(self.p, rel, "scout", "pass")
        self.assertEqual(decisions.load(self.p)[0]["problems"], [])

    def test_silent_git_does_not_excuse_from_signature(self):
        self.put("route/decisions/001-x.md", card(checked="2026-12-04"))
        self.commit_old()
        self.assertEqual(decisions.load(self.p)[0]["problems"], [])
        for error in (subprocess.TimeoutExpired("git", 5), FileNotFoundError("git")):
            with self.subTest(error=type(error).__name__), mock.patch("subprocess.run", side_effect=error):
                problem, = decisions.load(self.p)[0]["problems"]
                self.assertIn("не подписана разведчиком", problem)

    def test_git_history_not_checked_field_decides_who_needs_signature(self):
        """Дату «Проверено» пишет сам строитель: задним числом подпись не обойти."""
        def git(*args, date=None):
            env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            if date:
                env.update(GIT_AUTHOR_DATE=f"{date}T12:00:00", GIT_COMMITTER_DATE=f"{date}T12:00:00")
            subprocess.run(["git", "-C", self.p, "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                           check=True, capture_output=True, env=env, timeout=60)

        git("init", "-q")
        rel = self.put("route/decisions/001-выбор.md", card(checked="2026-12-04"))
        problem, = decisions.load(self.p)[0]["problems"]  # не закоммичена
        self.assertIn("не подписана разведчиком", problem)
        git("add", rel)
        git("commit", "-qm", "карточка", date="2026-12-04")
        self.assertEqual(decisions.load(self.p)[0]["problems"], [])
        # первый коммит решает: поздняя правка старую карточку новой не делает
        self.put(rel, card(checked="2026-12-04") + "\nуточнение\n")
        git("commit", "-qam", "правка", date=sign.SINCE)
        self.assertEqual(decisions.load(self.p)[0]["problems"], [])
        late = self.put("route/decisions/002-поздняя.md", card(checked="2026-12-04"))
        git("add", late)
        git("commit", "-qm", "поздняя", date=sign.SINCE)
        self.assertEqual([len(c["problems"]) for c in decisions.load(self.p)], [0, 1])


class CoveredTest(Cards):
    def cards(self, covers, problems=()):
        return [{"covers": covers, "problems": list(problems)}]

    def test_by_key(self):
        cards = self.cards(["PyPI:Requests"])
        self.assertTrue(decisions.covered(cards, key="pypi:requests"))
        self.assertFalse(decisions.covered(cards, key="pypi:requests-oauth"))
        self.assertFalse(decisions.covered(self.cards(["pypi:requests"], ["плохая"]), key="pypi:requests"))
        self.assertFalse(decisions.covered(cards))
        both = self.cards(["pypi:other"], ["плохая"]) + cards
        self.assertTrue(decisions.covered(both, key="pypi:requests"))  # негодная карточка не обрывает поиск

    def test_by_path(self):
        cards = self.cards(["src/net/", "lib/*.py", "app.py", "npm:src"])
        self.assertTrue(decisions.covered(cards, path="src/net/client.py"))
        self.assertTrue(decisions.covered(cards, path="lib/a.py"))
        self.assertTrue(decisions.covered(cards, path="app.py"))
        self.assertFalse(decisions.covered(cards, path="src/network/client.py"))  # src/net — не src/network
        self.assertFalse(decisions.covered(cards, path="src/a.py"))  # «npm:src» — ключ, а не путь
        self.assertFalse(decisions.covered(cards, path="app.pyc"))

    def test_craft_entry_is_a_decision(self):
        self.put("route/craft.json", json.dumps({"python": {"date": OLD}, "нет-такой": {}}))
        crafted = [c for c in decisions.load(self.p) if c["file"].startswith("craft:")]
        self.assertEqual([c["file"] for c in crafted], ["craft:python"])
        self.assertTrue(decisions.covered(crafted, key="pypi:pytest"))


class BigPartTest(unittest.TestCase):
    def test_hundred_fifty_lines_of_our_code(self):
        self.assertTrue(decisions.is_big_new_part("src/app.py", "x\n" * 149))
        self.assertFalse(decisions.is_big_new_part("src/app.py", "x\n" * 148))
        self.assertTrue(decisions.is_big_new_part("web/App.TSX", "x\n" * 149))

    def test_not_code_or_not_ours(self):
        big = "x\n" * 400
        for path in ("README.md", "data.json", "tests/test_app.py", "src/__tests__/a.ts", "a.test.ts",
                     "src/app_test.go", "test_x.py", "docs/x.py", "route/x.py", "scripts/x.py", "types.d.ts",
                     "vite.config.ts", "node_modules/a/b.js", "vendor/lib.go", "migrations/001.py"):
            self.assertFalse(decisions.is_big_new_part(path, big), path)
        for path in ("src/contest.py", "latest/x.py", "src/testing_tools.py"):
            self.assertTrue(decisions.is_big_new_part(path, big), path)


class UncoveredTest(Cards):
    def test_deps_and_files_without_cards_and_inheritance(self):
        self.put("requirements.txt", "requests\nflask\nold-lib\n")
        self.put("src/big.py", "x\n" * 200)
        self.put("src/net/client.py", "x\n" * 200)
        self.put("src/small.py", "x\n")
        self.put("node_modules/pkg/index.js", "x\n" * 500)
        self.put("old/legacy.py", "x\n" * 500)
        self.put("route/decisions/001-x.md", card(covers="pypi:requests, src/net/"))
        self.put("route/baseline.json", json.dumps({"deps": ["pypi:old-lib"], "files": ["old/legacy.py"]}))
        with open(os.path.join(self.p, "logo.png"), "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\n\xff\xd8" * 50)  # двоичный файл не роняет обход
        self.put("src/locked.py", "x\n" * 200)
        self.commit_old()
        with unreadable(os.path.join(self.p, "src", "locked.py")):
            self.assertEqual(decisions.uncovered(self.p), (["pypi:flask"], [os.path.join("src", "big.py")]))
        self.assertEqual(decisions.uncovered(self.p, [])[0], ["pypi:requests", "pypi:flask"])  # даны карточки — диск не читается

    def test_broken_baseline_is_empty(self):
        self.put("route/baseline.json", "{битый")
        self.assertEqual(decisions.baseline(self.p), {"deps": set(), "files": set()})

    def run_cli(self, *args):
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "decisions.py"), *args, self.p],
                              capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, HOME=os.path.realpath(self.tmp.name)))

    def test_baseline_is_written_once(self):
        self.put("requirements.txt", "flask\n")
        self.assertEqual(self.run_cli("baseline").returncode, 0)
        with open(os.path.join(self.p, "route", "baseline.json")) as handle:
            self.assertEqual(json.load(handle)["deps"], ["pypi:flask"])
        self.put("requirements.txt", "flask\nnew-lib\n")
        self.assertEqual(self.run_cli("baseline").returncode, 1)  # второй раз новое не сойдёт за наследство
        with open(os.path.join(self.p, "route", "baseline.json")) as handle:
            self.assertEqual(json.load(handle)["deps"], ["pypi:flask"])
        self.assertEqual(self.run_cli("check").returncode, 1)

    def test_check_passes_when_everything_is_covered(self):
        self.put("requirements.txt", "requests\n")
        self.put("route/decisions/001-x.md", card())
        self.commit_old()
        self.assertEqual(self.run_cli("check").returncode, 0)
        self.put("route/decisions/002-y.md", card(verdict="подумать", covers="pypi:other"))
        self.assertEqual(self.run_cli("check").returncode, 1)

    def test_missing_folder_is_an_error_not_a_clean_project(self):
        ghost = os.path.join(self.p, "нет-такой-папки")
        for command in ("list", "check", "baseline"):
            done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "decisions.py"), command, ghost],
                                  capture_output=True, text=True, timeout=60,
                                  env=dict(os.environ, HOME=os.path.realpath(self.tmp.name)))
            self.assertEqual(done.returncode, 1, command)
            self.assertIn("Папки нет", done.stdout)
            self.assertNotIn("Больших файлов", done.stdout)
        self.assertFalse(os.path.exists(ghost))  # baseline не создаёт папку по опечатке

    def test_baseline_on_missing_folder_creates_nothing_and_exits_1(self):
        ghost = os.path.join(self.p, "опечатка")
        done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "decisions.py"), "baseline", ghost],
                              capture_output=True, text=True, timeout=60,
                              env=dict(os.environ, HOME=os.path.realpath(self.tmp.name)))
        self.assertEqual(done.returncode, 1)
        self.assertIn("Папки нет", done.stdout)
        self.assertFalse(os.path.exists(ghost))  # ни папки, ни route/baseline.json
        self.assertFalse(os.path.exists(os.path.join(ghost, "route", "baseline.json")))

    def test_empty_existing_folder_is_clean_as_before(self):
        done = self.run_cli("check")
        self.assertEqual(done.returncode, 0)
        self.assertIn("Больших файлов с кодом без карточки: 0", done.stdout)


if __name__ == "__main__":
    unittest.main()
