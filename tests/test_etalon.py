"""Эталон стека etalon.py: строка без двух ссылок и даты не принимается, старое помечается,
find различает «нынешний стандарт» и «уже заменён», put обновляет строку по id."""
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import etalon  # noqa: E402

TODAY = datetime.date.today()


def row(ident="jwt-python", **extra):
    base = {"id": ident, "job": "подписывать токены", "now": ["pypi:pyjwt"], "was": ["pypi:python-jose"],
            "why": "jose заброшен", "checked": TODAY.isoformat(),
            "sources": ["https://a.example/1", "https://b.example/2"]}
    base.update(extra)
    return base


class EtalonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "etalon", "stack.json")
        self.old_path = etalon.PATH
        etalon.PATH = self.path

    def tearDown(self):
        etalon.PATH = self.old_path
        self.tmp.cleanup()

    def save(self, rows):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as handle:
            json.dump({"rows": rows}, handle, ensure_ascii=False)

    def run_main(self, *args, stdin=None):
        old_argv, old_stdin = sys.argv, sys.stdin
        sys.argv = ["etalon.py", *args]
        if stdin is not None:
            sys.stdin = io.StringIO(stdin)
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = etalon.main()
        finally:
            sys.argv, sys.stdin = old_argv, old_stdin
        return code, out.getvalue()

    # ---------- какая строка принимается ----------

    def test_good_row_has_no_problems(self):
        self.assertEqual(etalon.problems(row()), [])

    def test_one_link_is_not_enough(self):
        self.assertTrue(etalon.problems(row(sources=["https://a.example"])))
        self.assertTrue(etalon.problems(row(sources=["https://a.example", "по памяти"])))
        self.assertTrue(etalon.problems(row(sources=None)))

    def test_registry_pages_only_are_not_independent(self):
        # прогон 4, замечание 5: строка на двух страницах PyPI прошла check
        for sources in (["https://pypi.org/project/a/", "https://pypi.org/project/b/"],
                        ["https://www.npmjs.com/package/x", "https://crates.io/crates/y"],
                        ["https://pkg.go.dev/a", "https://www.nuget.org/packages/b"]):
            found = etalon.problems(row(sources=sources))
            self.assertTrue(any("независимого" in p for p in found), sources)
        mixed = ["https://pypi.org/project/a/", "https://docs.example.org/why"]
        self.assertEqual(etalon.problems(row(sources=mixed)), [])
        self.assertFalse(etalon.is_registry("https://notpypi.org/x"))

    def test_check_reports_registry_only_row(self):
        self.save([row(sources=["https://pypi.org/project/a/", "https://pypi.org/project/b/"])])
        code, out = self.run_main("check")
        self.assertEqual(code, 1)
        self.assertIn("нет независимого источника", out)

    def test_date_is_required(self):
        for checked in ("", "вчера", "2026-13-01"):
            self.assertTrue(etalon.problems(row(checked=checked)), checked)
        bare = row()
        del bare["checked"]
        self.assertTrue(etalon.problems(bare))

    def test_required_fields(self):
        self.assertTrue(etalon.problems(row(job="  ")))
        self.assertTrue(etalon.problems(row(why="")))
        self.assertTrue(etalon.problems(row(now=[])))
        self.assertEqual(etalon.problems(row(now="фраза о сервисе")), [])

    def test_missing_keys_are_problems_not_crash(self):
        for key in ("id", "job", "why", "now", "sources"):
            bare = row()
            del bare[key]
            self.assertTrue(etalon.problems(bare), key)

    def test_id_is_latin_with_dashes(self):
        for ident in ("JWT", "jwt python", "jwt_python", "жвт", ""):
            self.assertTrue(etalon.problems(row(ident)), ident)
        self.assertEqual(etalon.problems(row("py315-ml-wheels")), [])

    # ---------- свежесть ----------

    def test_stale_after_90_days(self):
        rows = [row("fresh", checked=(TODAY - datetime.timedelta(days=90)).isoformat()),
                row("old", checked=(TODAY - datetime.timedelta(days=91)).isoformat()),
                row("nodate", checked="")]
        self.save(rows)
        code, out = self.run_main("stale")
        self.assertEqual(code, 0)
        self.assertNotIn("fresh", out)
        self.assertIn("old — проверено", out)
        self.assertIn("nodate — проверено", out)
        self.assertIn("Устарело строк: 2 из 3", out)

    # ---------- check ----------

    def test_check_fails_on_bad_row_and_duplicate(self):
        self.save([row(), row("bad", sources=[])])
        self.assertEqual(self.run_main("check")[0], 1)
        self.save([row(), row()])
        code, out = self.run_main("check")
        self.assertEqual(code, 1)
        self.assertIn("повтор id", out)
        self.save([row(), row("other")])
        self.assertEqual(self.run_main("check")[0], 0)

    def test_package_without_tech_card_is_warning_not_error(self):
        tech_file = os.path.join(self.tmp.name, "tech.jsonl")
        with open(tech_file, "w") as handle:
            handle.write(json.dumps({"id": "npm:jose"}) + "\n")
        rows = [row(now=["npm:jose 6", "pypi:pwdlib 0.4"], was=["npm:jsonwebtoken"])]
        self.assertEqual(etalon.without_card(rows, tech_file),
                         [("npm:jsonwebtoken", [rows[0]["id"]]), ("pypi:pwdlib", [rows[0]["id"]])])
        self.assertEqual(etalon.without_card(rows, os.path.join(self.tmp.name, "нет.jsonl")), [])
        old = etalon.TECH
        etalon.TECH = tech_file
        try:
            self.save(rows)
            code, out = self.run_main("check")
        finally:
            etalon.TECH = old
        self.assertEqual(code, 0)
        self.assertIn("предупреждение: pypi:pwdlib", out)

    def test_broken_file_reads_as_empty(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as handle:
            handle.write("{сломано")
        self.assertEqual(etalon.load(), [])

    # ---------- find ----------

    def test_find_now_and_was(self):
        self.save([row()])
        code, out = self.run_main("find", "pypi:pyjwt")
        self.assertIn("НЫНЕШНИЙ СТАНДАРТ", out)
        self.assertNotIn("УЖЕ ЗАМЕНЁН", out)
        code, out = self.run_main("find", "pypi:python-jose")
        self.assertIn("УЖЕ ЗАМЕНЁН", out)
        self.assertNotIn("НЫНЕШНИЙ", out)

    def test_find_unknown_and_prefix_is_not_a_hit(self):
        self.save([row()])
        for name in ("pypi:jwt", "pypi:pyjwt2", "npm:pyjw"):
            code, out = self.run_main("find", name)
            self.assertIn("в эталоне нет", out, name)

    def test_find_word_in_phrase_row(self):
        self.save([row("rss", now="feedparser 6.0.14 на Python 3.15", was="свой разбор")])
        code, out = self.run_main("find", "pypi:feedparser")
        self.assertIn("НЫНЕШНИЙ СТАНДАРТ", out)

    def test_find_package_written_with_eco_in_phrase_row(self):
        # Пакеты в эталоне пишутся как pypi:имя — и внутри фразы тоже (строка mutation-testing-python).
        # Найдено: `etalon.py find pypi:mutmut` отвечает «в эталоне нет».
        self.save([row("mutation", now="pypi:mutmut 3.10.0 (2026-12-02), запуск по изменённым файлам",
                       was="покрытие строк")])
        code, out = self.run_main("find", "pypi:mutmut")
        self.assertIn("НЫНЕШНИЙ СТАНДАРТ", out,
                      "строка с «pypi:mutmut» во фразе now не найдена по pypi:mutmut")

    # ---------- put ----------

    def test_put_adds_and_updates_by_id(self):
        self.save([row(), row("other")])
        newer = row(why="обновлено")
        code, out = self.run_main("put", json.dumps(newer, ensure_ascii=False))
        self.assertEqual(code, 0, out)
        rows = etalon.load()
        self.assertEqual([r["id"] for r in rows], ["jwt-python", "other"])
        self.assertEqual(rows[0]["why"], "обновлено")
        with open(self.path) as handle:
            self.assertIn("подписывать токены", handle.read())  # файл в гите читается глазами
        code, out = self.run_main("put", stdin=json.dumps([row("a-new"), row("b-new")]))
        self.assertEqual(code, 0, out)
        self.assertEqual([r["id"] for r in etalon.load()], ["a-new", "b-new", "jwt-python", "other"])

    def test_put_rejects_whole_batch_with_one_bad_row(self):
        self.save([row()])
        with open(self.path) as handle:
            before = handle.read()
        code, out = self.run_main("put", json.dumps([row("good-one"), row("bad-one", sources=["https://x"])]))
        self.assertEqual(code, 1)
        self.assertIn("Ничего не записано", out)
        with open(self.path) as handle:
            self.assertEqual(handle.read(), before)

    def test_put_rejects_not_json(self):
        code, out = self.run_main("put", "не json")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.path))

    def test_put_creates_missing_folder(self):
        code, out = self.run_main("put", json.dumps(row()))
        self.assertEqual(code, 0, out)
        self.assertEqual(etalon.load()[0]["id"], "jwt-python")

    def test_list_filters_by_word(self):
        self.save([row(), row("other", job="очередь задач", now=["pypi:procrastinate"])])
        code, out = self.run_main("list", "Очередь")
        self.assertIn("other", out)
        self.assertNotIn("jwt-python", out)
        self.assertIn("Строк: 1 из 2", out)


def solution(ident="reddit-access", **extra):
    base = {"id": ident, "task": "посты Reddit без договора", "project": "новости",
            "worked": [], "failed": ["json 403"], "checked": TODAY.isoformat(),
            "refs": ["commit:4e40dc9"]}
    base.update(extra)
    return base


class SolutionsTest(unittest.TestCase):
    """Эталон решений: решение без исхода или без ссылки на коммит/прогон не принимается,
    одна и та же работа не лежит в обоих эталонах."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = etalon.PATH, etalon.SOLUTIONS
        etalon.PATH = os.path.join(self.tmp.name, "etalon", "stack.json")
        etalon.SOLUTIONS = os.path.join(self.tmp.name, "etalon", "solutions.json")

    def tearDown(self):
        etalon.PATH, etalon.SOLUTIONS = self.old
        self.tmp.cleanup()

    def save(self, path, rows):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as handle:
            json.dump({"rows": rows}, handle, ensure_ascii=False)

    def run_main(self, *args):
        old_argv = sys.argv
        sys.argv = ["etalon.py", *args]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = etalon.main()
        finally:
            sys.argv = old_argv
        return code, out.getvalue()

    def test_good_solution_has_no_problems(self):
        self.assertEqual(etalon.solution_problems(solution()), [])
        self.assertEqual(etalon.solution_problems(solution(worked="одна фраза", failed=None)), [])
        self.assertEqual(etalon.solution_problems(solution(refs=["run:docs/runs/run-4.md"])), [])
        self.assertEqual(etalon.solution_problems(solution(refs=["https://x.example/run"])), [])

    def test_outcome_is_required(self):
        self.assertTrue(etalon.solution_problems(solution(worked=[], failed=[])))
        self.assertTrue(etalon.solution_problems(solution(worked="", failed=None)))

    def test_refs_are_required_and_must_point_somewhere(self):
        for refs in ([], None, "commit:4e40dc9", ["по памяти"], ["commit:zzzzzzz"], ["commit:4e40"],
                     ["commit:4e40dc9", "прогон вчера"]):
            self.assertTrue(etalon.solution_problems(solution(refs=refs)), refs)

    def test_required_fields(self):
        for key in ("task", "project"):
            self.assertTrue(etalon.solution_problems(solution(**{key: " "})), key)
        self.assertTrue(etalon.solution_problems(solution(checked="вчера")))
        self.assertTrue(etalon.solution_problems(solution(id="Reddit Access")))
        self.assertTrue(etalon.solution_problems(solution(sources=["https://a.example", "по памяти"])))
        bare = solution()
        del bare["task"], bare["refs"]
        self.assertTrue(etalon.solution_problems(bare))

    def test_check_covers_solutions_file(self):
        self.save(etalon.PATH, [row()])
        self.save(etalon.SOLUTIONS, [solution()])
        self.assertEqual(self.run_main("check")[0], 0)
        self.save(etalon.SOLUTIONS, [solution(refs=[])])
        code, out = self.run_main("check")
        self.assertEqual(code, 1)
        self.assertIn("решение:", out)

    def test_check_catches_duplicates_and_same_id_in_both(self):
        self.save(etalon.PATH, [row()])
        self.save(etalon.SOLUTIONS, [solution(), solution()])
        code, out = self.run_main("check")
        self.assertEqual(code, 1)
        self.assertIn("повтор id в решениях", out)
        self.save(etalon.SOLUTIONS, [solution("jwt-python")])
        code, out = self.run_main("check")
        self.assertEqual(code, 1)
        self.assertIn("и в stack.json, и в solutions.json", out)

    def test_missing_solutions_file_is_not_an_error(self):
        self.save(etalon.PATH, [row()])
        self.assertEqual(etalon.load_solutions(), [])
        self.assertEqual(self.run_main("check")[0], 0)

    def test_solve_writes_solutions_not_stack(self):
        self.save(etalon.PATH, [row()])
        code, _ = self.run_main("solve", json.dumps(solution()))
        self.assertEqual(code, 0)
        self.assertEqual([r["id"] for r in etalon.load_solutions()], ["reddit-access"])
        self.assertEqual([r["id"] for r in etalon.load()], ["jwt-python"])
        code, _ = self.run_main("solve", json.dumps(solution(failed=["robots Disallow"])))
        self.assertEqual(etalon.load_solutions()[0]["failed"], ["robots Disallow"])

    def test_solve_rejects_stack_row_and_bad_input(self):
        code, out = self.run_main("solve", json.dumps(row()))
        self.assertEqual(code, 1)
        self.assertIn("Ничего не записано", out)
        self.assertEqual(self.run_main("solve", "[1, 2]")[0], 1)
        self.assertEqual(self.run_main("solve", "{сломано")[0], 1)
        self.assertFalse(os.path.exists(etalon.SOLUTIONS))

    def test_put_does_not_accept_solution_row(self):
        self.assertEqual(self.run_main("put", json.dumps(solution()))[0], 1)

    def test_solved_filters_by_word(self):
        self.save(etalon.SOLUTIONS, [solution(), solution("gdelt", task="русские СМИ из GDELT")])
        code, out = self.run_main("solved", "gdelt")
        self.assertEqual(code, 0)
        self.assertIn("Решений: 1 из 2", out)


class RealEtalonTest(unittest.TestCase):
    """Настоящие данные etalon/stack.json — на копии, чтобы put их не тронул."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "stack.json")
        shutil.copyfile(os.path.join(REPO, "etalon", "stack.json"), self.path)
        self.old_path = etalon.PATH
        etalon.PATH = self.path

    def tearDown(self):
        etalon.PATH = self.old_path
        self.tmp.cleanup()

    def test_real_data_passes_check(self):
        rows = etalon.load()
        self.assertGreater(len(rows), 0)
        bad = [(r.get("id"), p) for r in rows for p in etalon.problems(r)]
        self.assertEqual(bad, [])
        ids = [r["id"] for r in rows]
        self.assertEqual(len(ids), len(set(ids)))

    def test_real_solutions_pass_check(self):
        solved = etalon.load(os.path.join(REPO, "etalon", "solutions.json"))
        self.assertGreater(len(solved), 0)
        self.assertEqual(etalon.check_all(etalon.load(), solved), [])

    def test_real_solution_refs_exist_in_git(self):
        """Ссылка commit:<хеш> в эталоне решений ведёт на настоящий коммит, run:<путь> — на файл."""
        import subprocess
        solved = etalon.load(os.path.join(REPO, "etalon", "solutions.json"))
        if not os.path.isdir(os.path.join(REPO, ".git")):
            self.skipTest("нет git-истории")
        for item in solved:
            for ref in item["refs"]:
                if ref.startswith("commit:"):
                    found = subprocess.run(["git", "-C", REPO, "cat-file", "-e", ref[7:] + "^{commit}"],
                                           capture_output=True)
                    self.assertEqual(found.returncode, 0, f"{item['id']}: нет коммита {ref}")
                elif ref.startswith("run:"):
                    self.assertTrue(os.path.exists(os.path.join(REPO, ref[4:])), f"{item['id']}: нет {ref}")

    def test_put_of_existing_row_keeps_real_data(self):
        rows = etalon.load()
        old_argv = sys.argv
        sys.argv = ["etalon.py", "put", json.dumps(rows[0], ensure_ascii=False)]
        try:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(etalon.main(), 0)
        finally:
            sys.argv = old_argv
        self.assertEqual(etalon.load(), sorted(rows, key=lambda r: r["id"]))


if __name__ == "__main__":
    unittest.main()
