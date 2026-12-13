"""Эталон технологий stack_library.py: карточки из сырых ответов реестров, связи между ними, поиск,
ленивая проверка (отметка разведчика) и её сохранность при пересборке. Сеть не нужна."""
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import stack_library as sl  # noqa: E402

DJANGO_EOL = {
    "title": "Django", "category": "framework", "tags": "python-runtime",
    "releasePolicyLink": "https://www.djangoproject.com/download/",
    "identifiers": [{"purl": "pkg:pypi/django"}, {"purl": "pkg:github/django/django"}, {"cpe": "cpe:/a:x"}],
    "releases": [
        {"releaseCycle": "5.2", "releaseDate": "2025-04-02", "eol": "2028-04-30", "lts": True,
         "latest": "5.2.9", "latestReleaseDate": "2026-12-02"},
        {"releaseCycle": "6.1", "releaseDate": "2026-08-05", "eol": "2027-12-31",
         "latest": "6.1.4", "latestReleaseDate": "2026-12-02"},
        {"releaseCycle": "1.0", "releaseDate": "2008-09-03", "eol": True},
    ],
}
PYPI_DJANGO = {"info": {"name": "Django", "summary": "A high-level Python web framework.", "version": "6.1.4",
                        "license": None, "license_expression": "BSD-3-Clause",
                        "project_urls": {"Source": "https://github.com/django/django"}, "classifiers": []},
               "uploaded": "2026-12-02T10:00:00Z", "downloads": 1000}
PYPI_TOOL = {"info": {"name": "Some_Tool", "summary": "Command-line tool for things", "version": "1.0", "license": "MIT\n" * 40,
                      "project_urls": None, "classifiers": ["Environment :: Console"]},
             "uploaded": None, "downloads": 5}
HEX_PHOENIX = {"name": "phoenix", "html_url": "https://hex.pm/packages/phoenix", "latest_stable_version": "1.8.3",
               "latest_version": "1.9.0-rc.0", "downloads": {"all": 99},
               "releases": [{"version": "1.9.0-rc.0", "inserted_at": "2026-11-01T00:00:00Z"},
                            {"version": "1.8.3", "inserted_at": "2026-10-01T00:00:00Z"}],
               "meta": {"description": "Peace of mind from prototype to production", "licenses": ["MIT"],
                        "links": {"GitHub": "https://github.com/phoenixframework/phoenix"}, "build_tools": ["mix"]}}
HEX_GLEAM = {"name": "wisp", "latest_stable_version": "2.0.0", "downloads": {"all": 1}, "releases": [],
             "meta": {"description": "A practical web framework for Gleam", "licenses": ["Apache-2.0"],
                      "links": {"Repository": "https://github.com/gleam-wisp/wisp"}, "build_tools": ["gleam"]}}
CRATE = {"name": "serde", "description": "A generic serialization/deserialization framework",
         "max_stable_version": "1.0.228", "updated_at": "2026-09-01T00:00:00Z", "released": "2025-09-27",
         "recent_downloads": 10,
         "repository": "https://github.com/serde-rs/serde"}
NPM = {"package": {"name": "@tanstack/react-query", "version": "5.90.0", "description": "Hooks for fetching",
                   "license": "MIT", "date": "2026-11-30T00:00:00Z", "keywords": ["TypeScript"],
                   "links": {"npm": "https://www.npmjs.com/package/@tanstack/react-query",
                             "repository": "git+https://github.com/TanStack/query.git"}},
       "downloads": {"weekly": 5000000}}
AWESOME = """# Awesome Thing

## Contents
- [Web](#web)

## Web Frameworks

*Libraries for HTTP.*

- [gin](https://github.com/gin-gonic/gin) - Gin is a HTTP web framework written in Go.
- [Echo](https://github.com/labstack/echo/) - High performance, minimalist Go web framework.
- [notes](https://example.com/blog) - a blog post, not a repository.

```
- [fake](https://github.com/x/y) - inside a code block
```

### Databases
* [phoenix](https://github.com/phoenixframework/phoenix) [![badge](https://img)](https://ci) — **Productive** framework.
- [tigerbeetle](https://github.com/tigerbeetle/tigerbeetle) - Financial transactions database.

## Serialization
- [serde-rs/serde](https://github.com/serde-rs/serde-mirror) [[serde](https://crates.io/crates/serde)] - 📚 - Serialize anything.
"""


def proxy(answers, calls=None):
    """Подмена proxy.golang.org: {путь после хоста: ответ}; чего нет — 404, исключение в ответах — бросается."""
    def get(url):
        path = url.split("proxy.golang.org/", 1)[1]
        if calls is not None:
            calls.append(path)
        answer = answers.get(path)
        if isinstance(answer, Exception):
            raise answer
        if answer is None:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()
    return get


def no_network(*args, **kwargs):
    raise AssertionError("поход в сеть: %r" % (args,))


def checked(card, date="2026-12-01"):
    card["checked"] = {"date": date, "by": "scout", "sources": ["https://x"], "note": ""}
    return card


class Helpers(unittest.TestCase):
    def test_repo_key_sees_one_repo_in_many_spellings(self):
        for url in ("git+https://github.com/TanStack/query.git", "https://github.com/tanstack/query/",
                    "git@github.com:TanStack/query.git", "https://www.github.com/TanStack/query/tree/main#readme"):
            self.assertEqual(sl.repo_key(url), "github.com/tanstack/query", url)
        self.assertEqual(sl.repo_key(""), "")
        self.assertEqual(sl.repo_key("https://example.com"), "")

    def test_go_module_keeps_case_and_proxy_escapes_it(self):
        self.assertEqual(sl.go_module("https://github.com/Masterminds/squirrel/"), "github.com/Masterminds/squirrel")
        self.assertEqual(sl.go_escape("github.com/Masterminds/squirrel"), "github.com/!masterminds/squirrel")
        self.assertEqual(sl.go_module("https://example.com/a/b"), "")

    def test_kind_from_words(self):
        self.assertEqual(sl.kind_of("django", "A high-level Python web framework"), "framework")
        self.assertEqual(sl.kind_of("x", "Command-line interface for X"), "tool")
        self.assertEqual(sl.kind_of("x", "Embedded key-value database"), "database")
        self.assertEqual(sl.kind_of("pg", "PostgreSQL database driver"), "library")
        self.assertEqual(sl.kind_of("x", "Parse dates"), "library")

    def test_kind_noise_from_names_is_gone(self):
        # ревью PR #11, п. 4: @types/cli-spinner и typing-extensions выходили «tool»
        self.assertEqual(sl.kind_of("@types/cli-spinner", "TypeScript definitions for cli-spinner"), "library")
        self.assertEqual(sl.kind_of("click-cli", "Composable helpers"), "library", "cli в имени — не инструмент")
        ext = dict(PYPI_TOOL, info=dict(PYPI_TOOL["info"], name="typing_extensions",
                                        summary="Backported and Experimental Type Hints"))
        c = sl.pypi_cards([ext])[0]
        self.assertEqual((c["kind"], c["kind_by"]), ("library", "догадка по описанию"),
                         "Environment :: Console — не довод")
        self.assertEqual(sl.eol_cards({"django": DJANGO_EOL})[0]["kind_by"], "endoflife.date")

    def test_prerelease_is_marked(self):
        # ревью PR #11, п. 11: npm отдаёт предвыпуск как latest
        for v in ("19.0.0-rc.1", "6.0.0-next.3", "v0.0.0-20230101000000-abcdef123456", "2.0b1", "3.0rc2", "1.2.dev3"):
            self.assertTrue(sl.prerelease(v), v)
        for v in ("1.0.0", "v1.12.0", "2024.1", "1.0.post1", None):
            self.assertFalse(sl.prerelease(v), v)
        config = {"sources": [{"name": "n", "type": "npm"}]}
        pre = dict(NPM, package=dict(NPM["package"], version="6.0.0-next.3"))
        card = sl.cards_from(config, {"n": {"objects": [pre]}})[0]
        self.assertTrue(card["latest"]["prerelease"])
        self.assertNotIn("prerelease", sl.cards_from(config, {"n": {"objects": [NPM]}})[0]["latest"])

    def test_pypi_names_are_normalized(self):
        self.assertEqual(sl.pypi_id("Typing_Extensions"), "typing-extensions")
        self.assertEqual(sl.pypi_id("zope.interface"), "zope-interface")


class Cards(unittest.TestCase):
    def test_endoflife_product_newest_cycle_first_and_packages(self):
        c = sl.eol_cards({"django": DJANGO_EOL})[0]
        self.assertEqual((c["id"], c["kind"], c["ecosystem"], c["lang"]), ("eol:django", "framework", "endoflife", "python"))
        self.assertEqual(c["latest"], {"version": "6.1.4", "date": "2026-12-02"})
        self.assertEqual([x["cycle"] for x in c["support"]["cycles"]], ["6.1", "5.2", "1.0"])
        self.assertTrue(c["support"]["cycles"][1]["lts"])
        self.assertIs(c["support"]["cycles"][2]["eol"], True)
        self.assertEqual(c["packages"], ["pypi:django"])
        self.assertIn("https://endoflife.date/django", c["sources"])
        self.assertIsNone(c["checked"])

    def test_pypi_card(self):
        c, tool = sl.pypi_cards([PYPI_DJANGO, PYPI_TOOL])
        self.assertEqual((c["id"], c["name"], c["kind"], c["license"]), ("pypi:django", "Django", "framework", "BSD-3-Clause"))
        self.assertEqual(c["latest"], {"version": "6.1.4", "date": "2026-12-02"})
        self.assertEqual(c["repo"], "https://github.com/django/django")
        self.assertEqual((tool["id"], tool["kind"], tool["license"]), ("pypi:some-tool", "tool", None))

    def test_hex_takes_stable_version_and_language_from_build_tool(self):
        phoenix, wisp = sl.hex_cards([HEX_PHOENIX, HEX_GLEAM])
        self.assertEqual(phoenix["latest"], {"version": "1.8.3", "date": "2026-10-01"})
        self.assertEqual((phoenix["lang"], phoenix["license"]), ("elixir", "MIT"))
        self.assertEqual((wisp["lang"], wisp["kind"]), ("gleam", "framework"))
        listed = dict(HEX_GLEAM, meta=dict(HEX_GLEAM["meta"], build_tools=None))
        self.assertEqual(sl.hex_cards([listed])[0]["lang"], "gleam", "в списке hex.pm нет build_tools — по описанию")

    def test_crate_and_npm(self):
        crate = sl.crate_cards([CRATE])[0]
        self.assertEqual((crate["id"], crate["lang"], crate["latest"]["version"]), ("cargo:serde", "rust", "1.0.228"))
        self.assertEqual(crate["latest"]["date"], "2025-09-27", "дата выпуска версии, а не updated_at крейта")
        unknown = sl.crate_cards([dict(CRATE, released=None)])[0]
        self.assertIsNone(unknown["latest"]["date"], "дату выпуска не узнали — updated_at вместо неё не пишется")
        detail = {"crate": CRATE, "versions": [{"num": "1.0.229-rc.1", "created_at": "2026-09-01T00:00:00Z"},
                                               {"num": "1.0.228", "created_at": "2025-09-27T16:51:35Z"}]}
        self.assertEqual(sl.crate_released(detail, "1.0.228"), "2025-09-27", "из ответа crates.io о крейте")
        npm = sl.npm_cards([NPM, NPM])
        self.assertEqual(len(npm), 1, "повтор из двух запросов поиска — одна карточка")
        self.assertEqual(sl.npm_cards([NPM], min_weekly=10 ** 7), [], "редкие пакеты отсекаются")
        self.assertEqual((npm[0]["id"], npm[0]["lang"], npm[0]["downloads"]["period"]),
                         ("npm:@tanstack/react-query", "typescript", "неделя"))

    def test_awesome_entries(self):
        entries = sl.awesome_entries(AWESOME)
        names = [e[1] for e in entries]
        self.assertEqual(names, ["gin", "Echo", "notes", "phoenix", "tigerbeetle", "serde-rs/serde"],
                         "оглавление и код не читаются")
        self.assertEqual(entries[0][0], "Web Frameworks")
        self.assertEqual(entries[3], ("Databases", "phoenix", "https://github.com/phoenixframework/phoenix",
                                      "Productive framework.", ""))
        self.assertEqual(entries[5][3:], ("Serialize anything.", "cargo:serde"), "ссылка на реестр — id пакета")

    def test_go_cards_from_list_and_proxy(self):
        entries = sl.awesome_entries(AWESOME)
        cards = sl.go_cards("https://list", entries, {"github.com/gin-gonic/gin": {"Version": "v1.12.0",
                                                                                     "Time": "2026-02-28T10:10:09Z"}})
        by_id = {c["id"]: c for c in cards}
        self.assertEqual(by_id["go:github.com/gin-gonic/gin"]["latest"], {"version": "v1.12.0", "date": "2026-02-28"})
        self.assertIsNone(by_id["go:github.com/labstack/echo"]["latest"], "proxy не ответил — версия неизвестна")
        self.assertIn("https://pkg.go.dev/github.com/gin-gonic/gin", by_id["go:github.com/gin-gonic/gin"]["sources"])
        self.assertNotIn("go:example.com/blog", by_id)

    def test_go_card_names_major_module_path(self):
        entries = [("Database Drivers", "pgx", "https://github.com/jackc/pgx", "PostgreSQL driver", "")]
        info = {"Version": "v5.13.0", "Time": "2026-11-11T18:26:18Z", "Module": "github.com/jackc/pgx/v5"}
        c = sl.go_cards("https://list", entries, {"github.com/jackc/pgx": info})[0]
        self.assertEqual(c["id"], "go:github.com/jackc/pgx", "id карточки — без мажора")
        self.assertEqual(c["latest"], {"version": "v5.13.0", "date": "2026-11-11", "module": "github.com/jackc/pgx/v5"})


class GoLatest(unittest.TestCase):
    """Последняя версия модуля Go: @latest без /vN не видит мажоров от v2."""

    def test_incompatible_base_is_replaced_by_newest_major(self):
        calls = []
        get = proxy({"github.com/jackc/pgx/@latest": {"Version": "v3.6.2+incompatible", "Time": "2020-01-24T22:16:15Z"},
                     "github.com/jackc/pgx/@v/list": b"v2.11.0+incompatible\nv3.6.2+incompatible\nv3.4.0+incompatible\n",
                     "github.com/jackc/pgx/v4/@latest": {"Version": "v4.18.3", "Time": "2024-03-09T00:00:00Z"},
                     "github.com/jackc/pgx/v5/@latest": {"Version": "v5.13.0", "Time": "2026-11-11T18:26:18Z"}}, calls)
        info = sl.go_latest_info("github.com/jackc/pgx", get)
        self.assertEqual((info["Version"], info["Module"]), ("v5.13.0", "github.com/jackc/pgx/v5"))
        self.assertEqual(sl.go_version(info), {"version": "v5.13.0", "date": "2026-11-11",
                                               "module": "github.com/jackc/pgx/v5"})
        self.assertIn("github.com/jackc/pgx/v3/@latest", calls, "поиск идёт от старшего мажора списка")
        self.assertNotIn("github.com/jackc/pgx/v2/@latest", calls)
        self.assertEqual(calls[-1], "github.com/jackc/pgx/v%d/@latest" % (5 + sl.GO_MAJOR_GAP), "и останавливается")

    def test_v1_with_go_mod_hides_later_major(self):
        get = proxy({"github.com/go-chi/chi/@latest": {"Version": "v1.5.5", "Time": "2023-09-07T09:35:12Z"},
                     "github.com/go-chi/chi/@v/list": b"v1.5.5\nv4.1.2+incompatible\n",
                     "github.com/go-chi/chi/v5/@latest": {"Version": "v5.5.0", "Time": "2026-10-14T13:20:04Z"}})
        self.assertEqual(sl.go_latest_info("github.com/go-chi/chi", get)["Module"], "github.com/go-chi/chi/v5")

    def test_plain_module_stays_and_prerelease_major_does_not_win(self):
        get = proxy({"github.com/gin-gonic/gin/@latest": {"Version": "v1.12.0", "Time": "2026-02-28T10:10:09Z"},
                     "github.com/gin-gonic/gin/@v/list": b"v1.12.0\nv1.11.0\n",
                     "github.com/gin-gonic/gin/v2/@latest": {"Version": "v2.0.0-beta.1", "Time": "2026-12-01T00:00:00Z"}})
        info = sl.go_latest_info("github.com/gin-gonic/gin", get)
        self.assertEqual(info["Version"], "v1.12.0")
        self.assertNotIn("Module", info)
        self.assertEqual(sl.go_version(info), {"version": "v1.12.0", "date": "2026-02-28"})

    def test_incompatible_without_later_major_is_kept_as_registry_says(self):
        get = proxy({"github.com/a/old/@latest": {"Version": "v2.1.0+incompatible", "Time": "2018-01-01T00:00:00Z"},
                     "github.com/a/old/@v/list": b"v2.1.0+incompatible\n"})
        self.assertEqual(sl.go_latest_info("github.com/a/old", get)["Version"], "v2.1.0+incompatible")

    def test_unknown_module_and_capital_letters(self):
        self.assertIsNone(sl.go_latest_info("github.com/no/such", proxy({})))
        get = proxy({"github.com/!masterminds/squirrel/@latest": {"Version": "v1.5.4", "Time": "2023-01-01T00:00:00Z"}})
        self.assertEqual(sl.go_latest_info("github.com/Masterminds/squirrel", get)["Version"], "v1.5.4")

    def test_network_failure_while_probing_means_no_version(self):
        answers = {"github.com/jackc/pgx/@latest": {"Version": "v3.6.2+incompatible", "Time": "2020-01-24T22:16:15Z"},
                   "github.com/jackc/pgx/@v/list": b"v3.6.2+incompatible\n",
                   "github.com/jackc/pgx/v3/@latest": urllib.error.URLError("timed out")}
        with self.assertRaises(urllib.error.URLError):
            sl.go_latest_info("github.com/jackc/pgx", proxy(answers))
        with mock.patch.object(sl, "http", proxy(answers)):
            self.assertEqual(sl.go_latest("github.com/jackc/pgx"), ("github.com/jackc/pgx", None),
                             "узнать нельзя — версия не пишется, а не v3.6.2+incompatible")
        cards = sl.go_cards("u", [("S", "pgx", "https://github.com/jackc/pgx", "d", "")], {})
        self.assertIsNone(cards[0]["latest"])


class Link(unittest.TestCase):
    def test_programs_and_games_are_not_technologies(self):
        # ревью PR #11, п. 5: в github.jsonl были программы, игры, примеры
        lists = [{"url": "u", "lang": "rust", "entries": [
            ("Applications", "alacritty", "https://github.com/alacritty/alacritty", "A terminal", ""),
            ("Games", "veloren", "https://github.com/veloren/veloren", "A game", ""),
            ("Applications", "serde", "https://github.com/serde-rs/serde", "x", ""),
            ("Parsing", "nom", "https://github.com/rust-bakery/nom", "Parser combinators", "")]}]
        out = {c["id"]: c for c in sl.link(sl.crate_cards([CRATE]), lists)}
        self.assertEqual(sorted(out), ["cargo:serde", "gh:rust-bakery/nom"])
        self.assertIn("Applications", out["cargo:serde"]["domains"], "пакету из реестра раздел добавляется всё равно")

    def test_support_goes_to_package_and_lists_add_domains_or_cards(self):
        cards = (sl.eol_cards({"django": DJANGO_EOL}) + sl.pypi_cards([PYPI_DJANGO]) + sl.hex_cards([HEX_PHOENIX]) +
                 sl.crate_cards([CRATE]))
        lists = [{"url": "https://awesome", "lang": "elixir", "entries": sl.awesome_entries(AWESOME)}]
        out = {c["id"]: c for c in sl.link(sl.unique(cards), lists)}
        self.assertEqual(out["pypi:django"]["support"]["product"], "eol:django")
        self.assertIn("https://endoflife.date/django", out["pypi:django"]["sources"])
        self.assertIn("Databases", out["hex:phoenix"]["domains"], "запись списка нашла пакет по репозиторию")
        tb = out["gh:tigerbeetle/tigerbeetle"]
        self.assertEqual((tb["ecosystem"], tb["lang"], tb["kind"], tb["latest"]), ("github", "elixir", "database", None))
        self.assertNotIn("gh:blog", " ".join(out))
        self.assertIn("Serialization", out["cargo:serde"]["domains"], "по ссылке на crates.io, хотя репозиторий другой")
        self.assertNotIn("gh:serde-rs/serde-mirror", out)

    def test_rebuild_keeps_scout_marks(self):
        old = [checked(sl.pypi_cards([PYPI_DJANGO])[0]), checked(sl.crate_cards([CRATE])[0])]
        new = sl.pypi_cards([PYPI_DJANGO])
        lost = sl.carry(new, old, "2026-12-13")
        self.assertEqual(new[0]["checked"]["by"], "scout")
        self.assertEqual(new[0]["collected"], "2026-12-13")
        self.assertEqual(lost, ["cargo:serde"], "отметка, которой больше некуда лечь, названа")


class Lazy(unittest.TestCase):
    def test_status(self):
        c = sl.pypi_cards([PYPI_DJANGO])[0]
        self.assertEqual(sl.status(c, "2026-12-13"), "не проверено")
        checked(c, "2026-12-01")
        self.assertEqual(sl.status(c, "2026-12-13"), "проверено")
        self.assertEqual(sl.status(c, "2027-06-01"), "устарело")

    def test_mark_needs_who_and_a_link(self):
        cards = sl.pypi_cards([PYPI_DJANGO])
        with self.assertRaises(ValueError):
            sl.mark(cards, "pypi:django", "", ["https://pypi.org/project/Django/"])
        with self.assertRaises(ValueError):
            sl.mark(cards, "pypi:django", "scout", ["по памяти"])
        with self.assertRaises(KeyError):
            sl.mark(cards, "pypi:nope", "scout", ["https://x"])
        c = sl.mark(cards, "pypi:django", "scout", ["https://pypi.org/project/Django/"], "6.1.4 верно", "2026-12-13")
        self.assertEqual(c["checked"], {"date": "2026-12-13", "by": "scout", "note": "6.1.4 верно",
                                        "sources": ["https://pypi.org/project/Django/"]})

    def test_mark_refuses_future_and_unreadable_date(self):
        cards = sl.pypi_cards([PYPI_DJANGO])
        with mock.patch.object(sl, "today", lambda: "2026-12-13"):
            for bad in ("2026-12-14", "2999-01-01", "вчера"):
                with self.assertRaises(ValueError, msg=bad):
                    sl.mark(cards, "pypi:django", "scout", ["https://x"], "", bad)
            self.assertIsNone(cards[0]["checked"], "негодная дата отметку не ставит")
            sl.mark(cards, "pypi:django", "scout", ["https://x"], "", "2026-12-13")
            self.assertEqual(cards[0]["checked"]["date"], "2026-12-13", "сегодня — можно")


class Refresh(unittest.TestCase):
    """refresh: реестр не ответил — понятное сообщение и код не 0, карточка не тронута, трассы нет."""

    def card(self, eco, id_, name):
        return sl.new_card(id_, name, "library", eco, None, "d", ["https://x"],
                           latest={"version": "1.0.0", "date": "2020-01-01"})

    def failures(self):
        gone = urllib.error.HTTPError("https://x", 404, "Not Found", {}, None)
        return [
            ("pypi:django", "pypi", "Django", {"get_json": mock.Mock(side_effect=gone)}),  # pypi_project → None
            ("npm:react", "npm", "react", {"get_json": mock.Mock(side_effect=urllib.error.URLError("no route"))}),
            ("npm:react", "npm", "react", {"get_json": mock.Mock(return_value={})}),  # ответ без версии
            ("cargo:serde", "cargo", "serde", {"get_json": mock.Mock(side_effect=TimeoutError())}),
            ("cargo:serde", "cargo", "serde", {"get_json": mock.Mock(return_value={"errors": []})}),
            ("hex:phoenix", "hex", "phoenix", {"get_json": mock.Mock(side_effect=ValueError("не JSON"))}),
            ("go:github.com/a/b", "go", "b", {"http": mock.Mock(side_effect=gone)}),  # proxy модуля не знает
            ("go:github.com/a/b", "go", "b", {"http": mock.Mock(side_effect=ConnectionResetError())}),
            ("eol:python", "endoflife", "Python", {"http": mock.Mock(return_value=b"no front matter")}),
            ("eol:python", "endoflife", "Python", {"http": mock.Mock(side_effect=gone)}),
        ]

    def test_registry_failure_is_one_error_and_card_is_untouched(self):
        for id_, eco, name, patches in self.failures():
            c = self.card(eco, id_, name)
            before = json.dumps(c, sort_keys=True)
            with mock.patch.multiple(sl, **patches), self.assertRaises(sl.RegistryError, msg=id_):
                sl.refresh_card(c)
            self.assertEqual(json.dumps(c, sort_keys=True), before, id_)

    def test_cli_says_registry_did_not_answer_and_saves_nothing(self):
        for id_, eco, name, patches in self.failures():
            out = io.StringIO()
            with mock.patch.object(sl, "load", lambda: [self.card(eco, id_, name)]), \
                    mock.patch.object(sl, "save", no_network), mock.patch.multiple(sl, **patches), redirect_stdout(out):
                code = sl.main(["refresh", id_])
            self.assertEqual(code, 1, id_)
            self.assertIn("реестр не ответил", out.getvalue(), id_)
            self.assertNotIn("Traceback", out.getvalue(), id_)

    def test_card_without_registry_is_not_a_registry_failure(self):
        with self.assertRaises(ValueError):
            sl.refresh_card(self.card("github", "gh:a/b", "b"))

    def test_refresh_reads_version_and_release_date(self):
        crate = {"crate": {"max_stable_version": "1.0.228", "updated_at": "2026-09-01T00:00:00Z"},
                 "versions": [{"num": "1.0.228", "created_at": "2025-09-27T16:51:35Z"}]}
        c = self.card("cargo", "cargo:serde", "serde")
        with mock.patch.object(sl, "get_json", lambda url: crate), mock.patch.object(sl, "today", lambda: "2026-12-13"):
            before, after = sl.refresh_card(c)
        self.assertEqual((before["version"], after), ("1.0.0", {"version": "1.0.228", "date": "2025-09-27"}))
        self.assertEqual((c["latest"], c["collected"]), (after, "2026-12-13"))
        g = self.card("go", "go:github.com/jackc/pgx", "pgx")
        get = proxy({"github.com/jackc/pgx/@latest": {"Version": "v3.6.2+incompatible", "Time": "2020-01-24T22:16:15Z"},
                     "github.com/jackc/pgx/v5/@latest": {"Version": "v5.13.0", "Time": "2026-11-11T18:26:18Z"}})
        with mock.patch.object(sl, "http", get):
            sl.refresh_card(g)
        self.assertEqual(g["latest"], {"version": "v5.13.0", "date": "2026-11-11", "module": "github.com/jackc/pgx/v5"})


class Find(unittest.TestCase):
    def setUp(self):
        cards = (sl.eol_cards({"django": DJANGO_EOL}) + sl.pypi_cards([PYPI_DJANGO, PYPI_TOOL]) +
                 sl.hex_cards([HEX_PHOENIX, HEX_GLEAM]) + sl.crate_cards([CRATE]) + sl.npm_cards([NPM]))
        self.cards = sl.link(cards, [{"url": "u", "lang": "elixir", "entries": sl.awesome_entries(AWESOME)}])

    def test_name_beats_description_and_filters(self):
        ids = [c["id"] for c in sl.find(self.cards, "django")]
        self.assertEqual(set(ids[:2]), {"eol:django", "pypi:django"})
        self.assertEqual([c["id"] for c in sl.find(self.cards, "web framework", lang="gleam")], ["hex:wisp"])
        self.assertEqual([c["id"] for c in sl.find(self.cards, "", kind="database")], ["gh:tigerbeetle/tigerbeetle"])

    def test_domain_from_list_is_searchable(self):
        self.assertIn("hex:phoenix", [c["id"] for c in sl.find(self.cards, "databases")])

    def test_partial_match_and_unchecked_note(self):
        found, notes = sl.search(self.cards, "gleam zzzz", now="2026-12-13")
        self.assertEqual([c["id"] for c in found], ["hex:wisp"])
        self.assertTrue(any("zzzz" in n for n in notes))
        self.assertTrue(any("разведчик" in n for n in notes), "непроверенная выдача зовёт разведчика")

    def test_empty_says_call_scout_and_filter_falls_back(self):
        found, notes = sl.search(self.cards, "qwertyuiop")
        self.assertEqual(found, [])
        self.assertIn("разведчика", notes[-1])
        found, notes = sl.search(self.cards, "serde", lang="go")
        self.assertEqual([c["id"] for c in found], ["cargo:serde"])
        self.assertIn("без них", notes[0])

    def test_checked_state_filter(self):
        checked(next(c for c in self.cards if c["id"] == "cargo:serde"))
        ids = [c["id"] for c in sl.find(self.cards, "", state="проверено", now="2026-12-13")]
        self.assertEqual(ids, ["cargo:serde"])


class Files(unittest.TestCase):
    def test_save_by_ecosystem_and_load_back(self):
        cards = sl.pypi_cards([PYPI_DJANGO]) + sl.crate_cards([CRATE])
        with tempfile.TemporaryDirectory() as folder:
            open(os.path.join(folder, "gone.jsonl"), "w").close()
            sl.save(cards, folder)
            self.assertEqual(sorted(os.listdir(folder)), ["cargo.jsonl", "pypi.jsonl"])
            self.assertEqual(sorted(c["id"] for c in sl.load(folder)), ["cargo:serde", "pypi:django"])

    def test_cards_from_config_without_network(self):
        config = {"sources": [{"name": "eol", "type": "endoflife"}, {"name": "py", "type": "pypi"},
                              {"name": "ag", "type": "awesome", "go": True, "url": "https://ag"},
                              {"name": "ax", "type": "awesome", "lang": "zig", "url": "https://ax"}]}
        raws = {"eol": {"products": {"django": DJANGO_EOL}}, "py": {"projects": [PYPI_DJANGO]},
                "ag": {"entries": sl.awesome_entries(AWESOME), "latest": {}},
                "ax": {"entries": [("Tools", "zls", "https://github.com/zigtools/zls", "Language server", "")]}}
        out = {c["id"]: c for c in sl.cards_from(config, raws)}
        self.assertIn("go:github.com/gin-gonic/gin", out)
        self.assertEqual(out["gh:zigtools/zls"]["lang"], "zig")
        self.assertEqual(out["pypi:django"]["support"]["product"], "eol:django")


class Build(unittest.TestCase):
    """build --offline: только кэш. Пустой кэш — понятная ошибка, а не поход в сеть."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.tech = os.path.join(self.folder.name, "tech")
        os.makedirs(self.tech)
        self.sources = os.path.join(self.tech, "sources.json")
        with open(self.sources, "w", encoding="utf-8") as handle:
            json.dump({"sources": [{"name": "py", "type": "pypi"}, {"name": "rs", "type": "crates"}]}, handle)
        patches = {"CACHE": os.path.join(self.folder.name, "cache"), "SOURCES": self.sources,
                   "FETCH": {k: no_network for k in sl.FETCH}, "http": no_network, "get_json": no_network,
                   "load": lambda: [],
                   "save": lambda cards: self.saved.append(cards)}
        self.saved = []
        patcher = mock.patch.multiple(sl, **patches)
        patcher.start()
        self.addCleanup(patcher.stop)

    def cache(self, name, raw):
        os.makedirs(os.path.join(sl.CACHE, "raw"), exist_ok=True)
        with open(os.path.join(sl.CACHE, "raw", name + ".json"), "w", encoding="utf-8") as handle:
            json.dump(raw, handle)

    def test_offline_with_empty_cache_is_an_error_without_network(self):
        with self.assertRaises(SystemExit) as caught:
            sl.build(offline=True)
        text = str(caught.exception.code)
        self.assertIn("--offline", text)
        self.assertIn("py, rs", text, "названы все источники, которых нет в кэше")
        self.assertEqual(self.saved, [], "эталон не переписан")
        self.cache("py", {"projects": [PYPI_DJANGO]})
        with self.assertRaises(SystemExit) as caught:
            sl.build(only=["py"], offline=True)
        self.assertIn("rs", str(caught.exception.code))
        self.assertNotIn("py,", str(caught.exception.code))

    def test_raw_of_offline_never_fetches(self):
        with self.assertRaises(SystemExit) as caught:
            sl.raw_of({"name": "py", "type": "pypi"}, False, offline=True)
        self.assertIn("py", str(caught.exception.code))

    def test_offline_builds_from_full_cache(self):
        self.cache("py", {"projects": [PYPI_DJANGO]})
        self.cache("rs", {"crates": [CRATE]})
        with redirect_stdout(io.StringIO()):
            cards = sl.build(offline=True)
        self.assertEqual(sorted(c["id"] for c in cards), ["cargo:serde", "pypi:django"])
        self.assertEqual(len(self.saved), 1)

    def test_npm_threshold_comes_from_sources_only(self):
        rare = dict(NPM, package=dict(NPM["package"], name="rare"), downloads={"weekly": 50000})
        answer = {"objects": [NPM, rare]}
        with mock.patch.object(sl, "get_json", lambda url: answer), mock.patch.object(sl.time, "sleep", lambda s: None):
            kept = sl.fetch_npm({"queries": ["q"], "depth": 250, "min_weekly": 100000})["objects"]
            self.assertEqual([o["package"]["name"] for o in kept], ["@tanstack/react-query"])
            self.assertEqual(len(sl.fetch_npm({"queries": ["q"], "depth": 250})["objects"]), 2,
                             "порога в коде нет: без min_weekly проходит всё")
        with open(sl.__file__, encoding="utf-8") as handle:
            self.assertNotIn(">= 10000", handle.read())


class Shipped(unittest.TestCase):
    """Сам эталон в репозитории: тысячи карточек, у каждой поля на месте, отметки разведчика годны."""

    def setUp(self):
        self.cards = sl.load()

    def test_thousands_of_cards_with_fields(self):
        self.assertGreater(len(self.cards), 3000)
        ids = [c["id"] for c in self.cards]
        self.assertEqual(len(ids), len(set(ids)), "id повторяются")
        fields = {"id", "name", "kind", "ecosystem", "lang", "description", "domains", "latest", "support",
                  "license", "repo", "downloads", "sources", "collected", "checked", "kind_by"}
        prefix = {"endoflife": "eol", "github": "gh", "npm": "npm", "pypi": "pypi", "cargo": "cargo", "hex": "hex", "go": "go"}
        for c in self.cards:
            self.assertTrue(fields <= set(c), c["id"])
            self.assertIn(c["kind"], sl.KINDS, c["id"])
            self.assertIn(c["ecosystem"], prefix, c["id"])
            self.assertTrue(c["id"].startswith(prefix[c["ecosystem"]] + ":"), "id %s не от экосистемы %s" % (c["id"], c["ecosystem"]))
            self.assertTrue(c["id"].split(":", 1)[1], c["id"])
            self.assertTrue(c["sources"], c["id"])
            if c["checked"]:
                self.assertTrue(c["checked"]["by"] and c["checked"]["sources"], c["id"])

    def test_known_technologies_are_there(self):
        ids = {c["id"] for c in self.cards}
        for expected in ("eol:python", "eol:postgresql", "pypi:django", "npm:react", "cargo:serde",
                         "hex:phoenix", "go:github.com/gin-gonic/gin"):
            self.assertIn(expected, ids)

    def test_go_majors_are_not_stuck_before_modules(self):
        by_id = {c["id"]: c for c in self.cards}
        for id_, major in (("go:github.com/jackc/pgx", 5), ("go:github.com/labstack/echo", 4),
                           ("go:github.com/redis/go-redis", 9), ("go:github.com/go-playground/validator", 10)):
            latest = by_id[id_]["latest"]
            self.assertGreaterEqual(int(latest["version"][1:].split(".")[0]), major, id_)
            self.assertNotIn("+incompatible", latest["version"], id_)
            self.assertTrue(latest["module"].startswith(id_[3:] + "/v"), id_)
        for c in self.cards:
            module = (c.get("latest") or {}).get("module")
            if module:
                self.assertEqual((c["ecosystem"], module.rsplit("/v", 1)[0]), ("go", c["id"][3:]), c["id"])
                self.assertTrue(c["latest"]["version"].startswith("v" + module.rsplit("/v", 1)[1] + "."), c["id"])

    def test_find_n_must_be_a_number(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(sl.main(["find", "gleam", "-n", "abc"]), 2)
            self.assertEqual(sl.main(["find", "gleam", "-n", "0"]), 2)
        self.assertIn("-n ждёт число", out.getvalue())

    def test_cli(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(sl.main(["find", "gleam", "web", "-n", "3"]), 0)
            self.assertEqual(sl.main(["show", "eol:python"]), 0)
            self.assertEqual(sl.main(["show", "npm:нет-такого"]), 1)
        text = out.getvalue()
        self.assertIn('"status"', text)
        self.assertIn("разведчика", text)


if __name__ == "__main__":
    unittest.main()
