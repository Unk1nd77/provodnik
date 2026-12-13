"""Эталон технологий stack_library.py: карточки из сырых ответов реестров, связи между ними, поиск,
ленивая проверка (отметка разведчика) и её сохранность при пересборке. Сеть не нужна."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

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
PYPI_TOOL = {"info": {"name": "Some_Tool", "summary": "Does things", "version": "1.0", "license": "MIT\n" * 40,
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
         "max_stable_version": "1.0.228", "updated_at": "2026-09-01T00:00:00Z", "recent_downloads": 10,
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
        self.assertEqual(sl.kind_of("A high-level Python web framework"), "framework")
        self.assertEqual(sl.kind_of("Command-line interface for X"), "tool")
        self.assertEqual(sl.kind_of("Embedded key-value database"), "database")
        self.assertEqual(sl.kind_of("PostgreSQL database driver"), "library")
        self.assertEqual(sl.kind_of("Parse dates"), "library")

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


class Link(unittest.TestCase):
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


class Shipped(unittest.TestCase):
    """Сам эталон в репозитории: тысячи карточек, у каждой поля на месте, отметки разведчика годны."""

    def setUp(self):
        self.cards = sl.load()

    def test_thousands_of_cards_with_fields(self):
        self.assertGreater(len(self.cards), 3000)
        ids = [c["id"] for c in self.cards]
        self.assertEqual(len(ids), len(set(ids)), "id повторяются")
        fields = {"id", "name", "kind", "ecosystem", "lang", "description", "domains", "latest", "support",
                  "license", "repo", "downloads", "sources", "collected", "checked"}
        for c in self.cards:
            self.assertTrue(fields <= set(c), c["id"])
            self.assertIn(c["kind"], sl.KINDS, c["id"])
            self.assertTrue(c["id"].startswith(c["id"].split(":")[0] + ":") and ":" in c["id"], c["id"])
            self.assertTrue(c["sources"], c["id"])
            if c["checked"]:
                self.assertTrue(c["checked"]["by"] and c["checked"]["sources"], c["id"])

    def test_known_technologies_are_there(self):
        ids = {c["id"] for c in self.cards}
        for expected in ("eol:python", "eol:postgresql", "pypi:django", "npm:react", "cargo:serde",
                         "hex:phoenix", "go:github.com/gin-gonic/gin"):
            self.assertIn(expected, ids)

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
