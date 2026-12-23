"""Проверка свежести fresh.py: разбор ответов реестров и решения по ним — заброшен, давно без
выпусков, уязвим, отстаёт, заменён по эталону. Сеть подменена: загрузка отдаёт заготовленные
ответы, `gh` — маленький скрипт на PATH. Дата «сегодня» закреплена."""
import datetime
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import fresh  # noqa: E402

TODAY = datetime.date(2026, 12, 12)


def pypi(version="2.0.0", released="2026-10-01T10:00:00.000Z", first="2015-01-01T00:00:00Z",
         classifiers=(), yanked=False, urls=None):
    return {"info": {"version": version, "classifiers": list(classifiers),
                     "project_urls": urls if urls is not None else {"Source": "https://github.com/o/r"}},
            "releases": {"0.1": [{"upload_time_iso_8601": first, "yanked": False}],
                         version: [{"upload_time_iso_8601": released, "yanked": yanked},
                                   {"upload_time_iso_8601": released[:4] + "-01-01T00:00:00Z", "yanked": yanked}]}}


class Net:
    """Заготовленные ответы по адресу; HTTP-код вместо ответа — ошибка реестра."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, body=None):
        self.calls.append((url, body))
        for prefix, answer in self.answers.items():
            if url.startswith(prefix):
                if isinstance(answer, Exception):
                    raise answer
                if isinstance(answer, int):
                    error = urllib.error.HTTPError(url, answer, "err", {}, io.BytesIO())
                    error.close()  # тело ответа не нужно; не закрытое — ResourceWarning у сборщика
                    raise error
                return answer
        raise urllib.error.URLError("нет заготовки для " + url)


class FreshTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.bin)
        self.gh_log = os.path.join(self.tmp.name, "gh.log")
        self.gh("")  # по умолчанию gh отвечает ошибкой: GitHub «недоступен»
        self.saved = (fresh.fetch, fresh.TODAY, os.environ["PATH"])
        fresh.TODAY = TODAY
        os.environ["PATH"] = self.bin + os.pathsep + os.environ["PATH"]

    def tearDown(self):
        fresh.fetch, fresh.TODAY, os.environ["PATH"] = self.saved
        self.tmp.cleanup()

    def gh(self, answer):
        path = os.path.join(self.bin, "gh")
        with open(path, "w") as handle:
            handle.write(f"#!/bin/sh\necho \"$*\" >> '{self.gh_log}'\n"
                         + (f"cat <<'EOF'\n{answer}\nEOF\n" if answer else "exit 1\n"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def check(self, answers, dep=None, rows=()):
        fresh.fetch = Net(answers)
        dep = dep or {"eco": "pypi", "name": "pkg", "version": "2.0"}
        return fresh.inspect(dep, list(rows))

    def osv(self, vulns=()):
        return {"https://api.osv.dev": {"vulns": [{"id": v} for v in vulns]}}

    def pypi_answers(self, **kw):
        return {"https://pypi.org/pypi/pkg/json": pypi(**kw), **self.osv()}

    # ---------- возраст ----------

    def flags_at(self, released):
        return self.check(self.pypi_answers(released=released))["flags"]

    def test_recent_release_has_no_flags(self):
        result = self.check(self.pypi_answers(released="2026-12-01T00:00:00Z"))
        self.assertEqual(result["flags"], [])
        self.assertEqual((result["latest"], result["released"], result["first"], result["months"]),
                         ("2.0.0", "2026-12-01", "2015-01-01", 0))

    def test_old_border_is_twelve_months(self):
        self.assertEqual(self.flags_at("2026-01-31T00:00:00Z"), [])  # 11 мес.
        self.assertEqual(self.flags_at("2025-12-31T00:00:00Z"), ["давно без выпусков: 12 мес."])

    def test_dead_border_is_twenty_four_months(self):
        self.assertEqual(self.flags_at("2025-01-01T00:00:00Z"), ["давно без выпусков: 23 мес."])
        flags = self.flags_at("2024-12-01T00:00:00Z")
        self.assertEqual(flags, ["ЗАБРОШЕН?: выпусков нет 24 мес."])

    def test_released_is_latest_stamp_of_latest_version(self):
        result = self.check(self.pypi_answers(released="2026-11-20T00:00:00Z"))
        self.assertEqual(result["released"], "2026-11-20")

    def test_months_since_bad_stamp(self):
        self.assertIsNone(fresh.months_since(""))
        self.assertIsNone(fresh.months_since("вчера"))
        self.assertEqual(fresh.months_since("2025-12-31"), 12)

    # ---------- пометки автора и GitHub ----------

    def test_inactive_classifier_means_abandoned(self):
        result = self.check(self.pypi_answers(classifiers=["Development Status :: 7 - Inactive"]))
        self.assertEqual(result["flags"], ["ЗАБРОШЕН: автор пометил: развитие остановлено"])

    def test_yanked_latest(self):
        result = self.check(self.pypi_answers(yanked=True))
        self.assertEqual(result["flags"], ["ЗАБРОШЕН: последняя версия отозвана автором"])

    def test_archived_repo_beats_other_reasons(self):
        self.gh('{"archived": true, "pushed_at": "2023-05-01T00:00:00Z", "stargazers_count": 5}')
        result = self.check(self.pypi_answers(released="2020-01-01T00:00:00Z",
                                              urls={"Code": "https://github.com/own-er/re.po.git"}))
        self.assertEqual(result["flags"], ["ЗАБРОШЕН: репозиторий в архиве"])
        self.assertEqual((result["pushed"], result["stars"]), ("2023-05-01", 5))
        with open(self.gh_log) as handle:
            self.assertEqual(handle.read(), "api repos/own-er/re.po --jq {archived, pushed_at, stargazers_count}\n")

    def test_dead_with_last_push(self):
        self.gh('{"archived": false, "pushed_at": "2025-12-01T00:00:00Z", "stargazers_count": 1}')
        flags = self.flags_at("2023-12-01T00:00:00Z")
        self.assertEqual(flags, ["ЗАБРОШЕН?: выпусков нет 36 мес., последняя правка кода 12 мес. назад"])

    def test_no_github_repo_no_gh_call(self):
        self.check(self.pypi_answers(urls={"Home": "https://example.org"}))
        self.assertFalse(os.path.exists(self.gh_log))

    # ---------- уязвимости и отставание ----------

    def test_vulnerable_declared_version(self):
        answers = {**self.pypi_answers(), **self.osv(["GHSA-1", "PYSEC-2", "GHSA-3", "GHSA-4"])}
        result = self.check(answers)
        self.assertEqual(result["vulns"], ["GHSA-1", "PYSEC-2", "GHSA-3", "GHSA-4"])
        self.assertTrue(result["flags"][0].startswith("УЯЗВИМ в объявленной версии 2.0: 4 (GHSA-1, PYSEC-2, GHSA-3) —"))
        url, body = fresh.fetch.calls[-1]
        self.assertEqual(body, {"package": {"name": "pkg", "ecosystem": "PyPI"}, "version": "2.0"})

    def test_no_declared_version_no_osv_query(self):
        result = self.check(self.pypi_answers(), {"eco": "pypi", "name": "pkg", "version": ""})
        self.assertIsNone(result["vulns"])
        self.assertFalse(any("osv" in url for url, _ in fresh.fetch.calls))

    def test_osv_failure_is_not_vulnerable(self):
        answers = {"https://pypi.org/pypi/pkg/json": pypi(), "https://api.osv.dev": urllib.error.URLError("x")}
        result = self.check(answers)
        self.assertIsNone(result["vulns"])
        self.assertEqual(result["flags"], [])

    def test_major_lag(self):
        lag = lambda declared: [f for f in self.check(self.pypi_answers(version="3.1.0"),  # noqa: E731
                                                      {"eco": "pypi", "name": "pkg", "version": declared})["flags"]]
        self.assertEqual(lag("2.9"), ["отстаёт: у нас 2.9, вышла 3.1.0"])
        self.assertEqual(lag("3.0"), [])
        self.assertEqual(lag("0.9"), [])  # 0.x — особый случай, не «отстаёт»
        self.assertEqual(lag("1"), ["отстаёт: у нас 1, вышла 3.1.0"])

    # ---------- ошибки реестра ----------

    def test_not_found(self):
        result = self.check({"https://pypi.org": 404})
        self.assertEqual(result["flags"], ["НЕ НАЙДЕН в реестре"])

    def test_registry_error_and_no_network_are_reported(self):
        self.assertEqual(self.check({"https://pypi.org": 503})["flags"], ["реестр ответил 503"])
        self.assertEqual(self.check({})["flags"], ["не проверено: URLError"])
        self.assertEqual(self.check({"https://pypi.org": ValueError("bad json")})["flags"],
                         ["не проверено: ValueError"])

    # ---------- npm и crates ----------

    def test_npm_deprecated_and_scoped_name(self):
        npm = {"dist-tags": {"latest": "5.0.0"}, "time": {"5.0.0": "2026-11-01T00:00:00Z", "created": "2019-02-02T00:00:00Z"},
               "versions": {"5.0.0": {"deprecated": "use other"}}, "repository": {"url": "git+https://github.com/a/b.git"}}
        result = self.check({"https://registry.npmjs.org/@scope": npm, **self.osv()},
                            {"eco": "npm", "name": "@scope/pkg", "version": "5.0.0"})
        self.assertEqual(result["flags"], ["ЗАБРОШЕН: автор пометил устаревшим: use other"])
        self.assertEqual((result["released"], result["first"]), ("2026-11-01", "2019-02-02"))
        self.assertEqual(fresh.fetch.calls[-1][1]["package"]["ecosystem"], "npm")

    def test_npm_plain_package_repo_as_string(self):
        npm = {"dist-tags": {"latest": "1.0.0"}, "time": {"1.0.0": "2026-11-01T00:00:00Z"},
               "versions": {"1.0.0": {}}, "repository": "https://github.com/c/d"}
        self.gh('{"archived": true}')
        result = self.check({"https://registry.npmjs.org/left": npm, **self.osv()},
                            {"eco": "npm", "name": "left", "version": "1.0.0"})
        self.assertEqual((result["note"], result["repo"]), ("", "https://github.com/c/d"))
        self.assertEqual(result["flags"], ["ЗАБРОШЕН: репозиторий в архиве"])

    def test_npm_repo_as_object(self):
        npm = {"dist-tags": {"latest": "1.0.0"}, "time": {}, "versions": {},
               "repository": {"type": "git", "url": "git+https://github.com/a/b.git"}}
        result = self.check({"https://registry.npmjs.org/left": npm, **self.osv()},
                            {"eco": "npm", "name": "left", "version": ""})
        self.assertEqual(result["repo"], "git+https://github.com/a/b.git")
        with open(self.gh_log) as handle:
            self.assertIn("repos/a/b ", handle.read())

    def test_cargo_without_stable_takes_max(self):
        crate = {"crate": {"max_stable_version": None, "max_version": "0.3.0-beta",
                           "updated_at": "2026-11-05T00:00:00Z", "created_at": "2024-02-03T00:00:00Z",
                           "repository": "https://github.com/t/u"}}
        result = self.check({"https://crates.io/api/v1/crates/x": crate, **self.osv()},
                            {"eco": "cargo", "name": "x", "version": ""})
        self.assertEqual((result["latest"], result["first"], result["repo"]),
                         ("0.3.0-beta", "2024-02-03", "https://github.com/t/u"))

    def test_cargo_prefers_stable(self):
        crate = {"crate": {"max_stable_version": "1.40.0", "max_version": "2.0.0-alpha",
                           "updated_at": "2026-11-05T00:00:00Z", "created_at": "2016-01-01T00:00:00Z",
                           "repository": "https://github.com/t/t"}}
        result = self.check({"https://crates.io/api/v1/crates/tokio": crate, **self.osv()},
                            {"eco": "cargo", "name": "tokio", "version": "1.0"})
        self.assertEqual((result["latest"], result["released"]), ("1.40.0", "2026-11-05"))
        self.assertEqual(result["flags"], [])
        self.assertEqual(fresh.fetch.calls[-1][1]["package"]["ecosystem"], "crates.io")

    # ---------- эталон ----------

    def test_replaced_by_etalon(self):
        rows = [{"job": "токены", "now": ["pypi:pyjwt", "pypi:authlib"], "was": ["pypi:pkg"], "checked": "2026-11-13"}]
        result = self.check(self.pypi_answers(), rows=rows)
        self.assertEqual(result["flags"], ["ЗАМЕНЁН по эталону: для работы «токены» сегодня берут pypi:pyjwt,"
                                           " pypi:authlib (проверено 2026-11-13)"])

    def test_etalon_row_without_was_or_now(self):
        rows = [{"job": "a", "now": ["pypi:other"], "checked": "2026-11-13"},
                {"job": "b", "was": ["pypi:pkg"], "checked": "2026-11-13"}]
        self.assertEqual(fresh.in_etalon("pypi", "pkg", rows)[0], "was")
        self.assertEqual(fresh.in_etalon("pypi", "zzz", rows[1:])[0], None)

    def test_standard_by_etalon(self):
        rows = [{"job": "токены", "now": ["pypi:pkg"], "was": [], "checked": "2026-11-13"}]
        result = self.check(self.pypi_answers(), rows=rows)
        self.assertEqual(result["flags"], [])
        self.assertEqual(result["etalon"], "нынешний стандарт для «токены» (проверено 2026-11-13)")

    def test_etalon_phrase_row_does_not_match_by_substring(self):
        # В эталоне now/was бывает фразой, а не списком (etalon.many). Подстрока имени — не пакет.
        rows = [{"job": "мутанты", "now": "pypi:pkg-extra 3.10.0 и запуск по изменённым", "was": "покрытие",
                 "checked": "2026-12-12"}]
        result = self.check(self.pypi_answers(), rows=rows)
        self.assertNotIn("etalon", result, "pypi:pkg найден в строке, где назван только pypi:pkg-extra")

    def test_real_etalon_replaced_package(self):
        rows = fresh.load_etalon()
        self.assertGreater(len(rows), 0)
        self.assertEqual(fresh.in_etalon("pypi", "python-jose", rows)[0], "was")
        self.assertEqual(fresh.in_etalon("pypi", "pyjwt", rows)[0], "now")
        self.assertEqual(fresh.in_etalon("npm", "pyjwt", rows)[0], None)

    # ---------- выдача для программы ----------

    def test_project_dependencies_keep_their_file(self):
        project = os.path.join(self.tmp.name, "proj")
        os.makedirs(project)
        with open(os.path.join(project, "pyproject.toml"), "w") as handle:
            handle.write('[project]\nname = "x"\ndependencies = ["pkg>=2.0"]\n')
        fresh.fetch = Net(self.pypi_answers())
        old = sys.argv
        sys.argv = ["fresh.py", "--project", project, "--json"]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                self.assertEqual(fresh.main(), 0)
        finally:
            sys.argv = old
        data = json.loads(out.getvalue())
        self.assertEqual([(d["name"], d["declared"], d["where"]) for d in data], [("pkg", "2.0", "pyproject.toml")])

    def test_missing_project_folder_is_one_line_before_network(self):
        missing = os.path.join(self.tmp.name, "нет", "такой")
        fresh.fetch = net = Net({})
        old = sys.argv
        sys.argv = ["fresh.py", "--project", missing]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = fresh.main()
        finally:
            sys.argv = old
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), f"папки нет: {missing}\n")
        self.assertEqual(net.calls, [])

    def test_json_output_for_programs(self):
        fresh.fetch = Net({"https://pypi.org/pypi/my-pkg/json": pypi(version="1.2.0"), **self.osv()})
        old = sys.argv
        sys.argv = ["fresh.py", "pypi:My_Pkg==1.0", "bogus:x", "--json"]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = fresh.main()
        finally:
            sys.argv = old
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())
        self.assertEqual(len(data), 1)
        self.assertEqual({k: data[0][k] for k in ("eco", "name", "declared", "latest", "flags")},
                         {"eco": "pypi", "name": "my-pkg", "declared": "1.0", "latest": "1.2.0", "flags": []})


if __name__ == "__main__":
    unittest.main()
