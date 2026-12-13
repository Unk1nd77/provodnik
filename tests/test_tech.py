"""Библиотека технологий tech.py: разбор источников, карточки из подменённой сети, связи с книгой
и эталоном, поиск, проверка, вывод разведчика. Сеть не нужна: fetch подменён."""
import contextlib
import datetime
import io
import json
import os
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import tech  # noqa: E402

TODAY = datetime.date.today()
RECENT = (TODAY - datetime.timedelta(days=30)).isoformat()

NET = {
    "https://api.deps.dev/v3/systems/npm/packages/react": {
        "packageKey": {"system": "NPM", "name": "react"},
        "versions": [
            {"versionKey": {"version": "18.0.0"}, "publishedAt": "2022-03-29T00:00:00Z"},
            {"versionKey": {"version": "19.3.0-canary"}, "publishedAt": RECENT + "T00:00:00Z"},
            {"versionKey": {"version": "19.3.0"}, "publishedAt": RECENT + "T00:00:00Z", "isDefault": True},
        ]},
    "https://api.deps.dev/v3/systems/npm/packages/react/versions/19.3.0": {
        "licenses": ["MIT"], "links": [{"label": "HOMEPAGE", "url": "https://react.dev"}],
        "relatedProjects": [{"projectKey": {"id": "github.com/facebook/react"}, "relationType": "SOURCE_REPO"}]},
    "https://api.deps.dev/v3/projects/github.com%2Ffacebook%2Freact": {
        "starsCount": 252494, "description": "The library for web and native user interfaces.",
        "license": "MIT", "scorecard": {"overallScore": 7.1}},
    "https://registry.npmjs.org/react/latest": {"description": "React is a JavaScript library for building user interfaces."},
    "https://hex.pm/api/packages/phoenix": {
        "meta": {"description": "Productive web framework", "licenses": ["MIT"],
                 "links": {"GitHub": "https://github.com/phoenixframework/phoenix"}},
        "releases": [{"version": "1.9.0-rc.0", "inserted_at": RECENT}, {"version": "1.8.18", "inserted_at": RECENT}]},
}


def fake_fetch(url, kind="json", headers=None):
    return NET.get(url)


def card(ident, **over):
    c = tech.blank(ident)
    c["collected"] = "2026-12-13"
    c.update(over)
    return c


class Sources(unittest.TestCase):
    def test_stack_packages_from_now_and_was(self):
        rows = [{"id": "auth-login", "now": ["npm:better-auth 1.7.30", "Django admin (pypi:Django 6.1.4)"],
                 "was": ["npm:lucia", "maven:io.ktor"]},
                {"id": "php", "now": "packagist:laravel/framework v13 или gem:rails 8.1"}]
        got = tech.stack_packages(rows)
        self.assertEqual(got["npm:better-auth"], ["auth-login"])
        self.assertIn("pypi:django", got)
        self.assertIn("npm:lucia", got)
        self.assertIn("composer:laravel/framework", got)   # packagist: — то же, что composer:
        self.assertIn("gem:rails", got)
        self.assertNotIn("maven:io.ktor", got)              # группа, не пакет
        two = tech.stack_packages([{"id": "rag", "was": ["pypi:langchain/llama-index как обёртка"]}])
        self.assertEqual(sorted(two), ["pypi:langchain", "pypi:llama-index"])

    def test_awesome_entries_take_sections_and_skip_resources(self):
        text = ("# Awesome\n## Contents\n- [Web](#web)\n## Web Frameworks\n"
                "- [Gin](https://github.com/gin-gonic/gin) - HTTP web framework.\n"
                "* [Echo](https://github.com/labstack/echo/) — High performance.\n"
                "- [Sponsor](https://github.com/sponsors/x)\n## Tutorials\n"
                "- [Learn](https://github.com/a/learn) - course\n")
        got = tech.awesome_entries(text)
        self.assertEqual([(s, r) for s, _, r, _ in got],
                         [("Web Frameworks", "gin-gonic/gin"), ("Web Frameworks", "labstack/echo")])
        self.assertEqual(got[0][3], "HTTP web framework")
        # magictools ставит значок перед ссылкой
        emoji = tech.awesome_entries("## Engines\n- :free: [Godot](https://github.com/godotengine/godot) - Engine\n")
        self.assertEqual(emoji[0][2], "godotengine/godot")

    def test_domains_by_words(self):
        self.assertIn("backend", tech.domains("HTTP web framework"))
        self.assertIn("embedded", tech.domains("driver for ESP32", base=["cli"]))
        self.assertIn("cli", tech.domains("x", base=["cli"]))

    def test_eol_package_from_purl(self):
        product = {"identifiers": [{"type": "purl", "id": "pkg:github/django/django"},
                                   {"type": "purl", "id": "pkg:pypi/Django"}]}
        self.assertEqual(tech.eol_package(product), "pypi:django")
        scoped = {"identifiers": [{"type": "purl", "id": "pkg:npm/%40adonisjs/core"}]}
        self.assertEqual(tech.eol_package(scoped), "npm:@adonisjs/core")   # «@» в начале — не версия
        self.assertIsNone(tech.eol_package({"identifiers": [{"type": "cpe", "id": "cpe:x"}]}))


class Collect(unittest.TestCase):
    def setUp(self):
        self.real = tech.fetch
        tech.fetch = fake_fetch

    def tearDown(self):
        tech.fetch = self.real

    def test_package_card_from_depsdev_and_registry(self):
        c, ok = tech.package_card("npm:react")
        self.assertTrue(ok)
        self.assertEqual(c["latest"], {"version": "19.3.0", "date": RECENT})
        self.assertEqual(c["alive"]["releases_12m"], 1)      # предвыпуск не считается
        self.assertEqual(c["alive"]["stars"], 252494)
        self.assertEqual(c["alive"]["scorecard"], 7.1)
        self.assertEqual(c["license"], "MIT")
        self.assertEqual(c["repo"], "github.com/facebook/react")
        self.assertTrue(c["what"].startswith("React is"))     # описание реестра важнее описания репозитория
        self.assertIn("https://react.dev", c["sources"])
        self.assertIsNone(c["checked"])

    def test_hex_from_registry_skips_prerelease(self):
        c, ok = tech.package_card("hex:phoenix")
        self.assertTrue(ok)
        self.assertEqual(c["latest"]["version"], "1.8.18")
        self.assertEqual(c["repo"], "github.com/phoenixframework/phoenix")

    def test_missing_package_and_dead_source_keep_hint(self):
        c, ok = tech.package_card("npm:nope", {"what": "из awesome-списка"})
        self.assertFalse(ok)
        self.assertEqual(c["what"], "из awesome-списка")
        self.assertEqual(tech.problems(c), [])

    def test_resolve_takes_package_only_from_same_repo(self):
        entry = {"repo": "facebook/react"}
        self.assertEqual(tech.resolve(entry, ("npm",))[0], "npm:react")
        self.assertEqual(tech.resolve({"repo": "someone/react"}, ("npm",)), (None, None))

    def test_go_from_mixed_list_needs_tags(self):
        url = "https://api.deps.dev/v3/systems/go/packages/github.com%2Fa%2Fgame"
        NET[url] = {"packageKey": {"name": "github.com/a/game"},
                    "versions": [{"versionKey": {"version": "v0.0.0-20261003172943-e3858432263a"},
                                  "publishedAt": RECENT, "isDefault": True}]}
        NET[url + "/versions/v0.0.0-20261003172943-e3858432263a"] = {}
        try:
            self.assertEqual(tech.resolve({"repo": "a/game"}, ("npm", "go")), (None, None))   # Java-игра, не модуль
            self.assertEqual(tech.resolve({"repo": "a/game"}, ("go",))[0], "go:github.com/a/game")
        finally:
            del NET[url], NET[url + "/versions/v0.0.0-20261003172943-e3858432263a"]

    def test_eol_card(self):
        product = {"name": "postgresql", "label": "PostgreSQL", "category": "database", "tags": ["database"],
                   "identifiers": [], "links": {"html": "https://endoflife.date/postgresql"},
                   "releases": [{"name": "19", "releaseDate": RECENT, "eolFrom": "2031-11-13", "isLts": False,
                                 "latest": {"name": "19.1", "date": RECENT}}]}
        c = tech.eol_card(product, project={})
        self.assertEqual((c["id"], c["kind"]), ("db:postgresql", "database"))
        self.assertEqual(c["eol"], {"cycle": "19", "until": "2031-11-13", "lts": False})
        self.assertEqual(c["latest"]["version"], "19.1")
        self.assertEqual(tech.problems(c), [])


class Links(unittest.TestCase):
    def test_craft_tasks_skills_alternatives(self):
        cards = [card("npm:react"), card("npm:vue"), card("lang:python"), card("db:postgresql"), card("npm:lucia")]
        rows = [{"id": "web-ui", "now": ["npm:react 19", "npm:vue 3"]}]
        craft = [("react", {"npm:react"}), ("python", set()), ("postgres", set())]
        catalog = [{"name": "react-best-practices", "tech": ["react"]}, {"name": "x", "tech": ["react"]},
                   {"name": "python-pro", "tech": ["python"]}]
        tech.link_all(cards, rows, craft, catalog, {("list", "UI"): ["npm:vue", "npm:lucia"]})
        by = {c["id"]: c for c in cards}
        self.assertEqual(by["npm:react"]["links"], {"craft": ["react"], "tasks": ["web-ui"], "skills": 2})
        self.assertEqual(by["npm:react"]["alternatives"], ["npm:vue"])
        self.assertEqual(by["npm:vue"]["alternatives"], ["npm:lucia", "npm:react"])
        self.assertEqual(by["lang:python"]["links"]["craft"], ["python"])
        self.assertEqual(by["db:postgresql"]["links"]["craft"], ["postgres"])
        self.assertEqual(by["npm:vue"]["links"]["craft"], [])

    def test_rebuild_keeps_scout_verdict(self):
        new = card("npm:react", sources=["https://api.deps.dev/x"])
        old = card("npm:react", when="UI в браузере", checked="2026-12-01", sources=["https://react.dev/blog"])
        kept = tech.keep_scout(new, old)
        self.assertEqual((kept["when"], kept["checked"]), ("UI в браузере", "2026-12-01"))
        self.assertEqual(kept["sources"], ["https://api.deps.dev/x", "https://react.dev/blog"])


class Check(unittest.TestCase):
    def test_good_and_bad(self):
        good = [card("npm:react", alternatives=["npm:vue"]), card("npm:vue")]
        self.assertEqual(tech.check_all(good, set(), set()), [])
        bad = [card("react"), card("npm:vue", kind="thing", checked="вчера"),
               card("npm:x", alternatives=["npm:nope"], links={"craft": ["zzz"], "tasks": ["t"], "skills": 0}),
               card("npm:x")]
        problems = [p for _, p in tech.check_all(bad, set(), set())]
        text = "\n".join(problems)
        for word in ("id —", "kind —", "checked —", "alternatives: нет карточки npm:nope", "нет записи книги zzz",
                     "нет строки эталона t", "повтор id", "не по порядку"):
            self.assertIn(word, text)

    def test_checked_without_when(self):
        self.assertTrue(tech.problems(card("npm:a", checked="2026-12-01")))


class Find(unittest.TestCase):
    CARDS = [card("npm:react", name="React", what="Library for web user interfaces", domain=["web", "frontend"]),
             card("npm:preact", name="Preact", what="Fast 3kB React alternative", domain=["web"]),
             card("cargo:axum", name="axum", what="Web framework on tokio", kind="framework", domain=["backend"])]

    def test_name_first_then_text(self):
        ids = [c["id"] for c in tech.find(self.CARDS, "react")]
        self.assertEqual(ids, ["npm:react", "npm:preact"])

    def test_filters_and_words(self):
        self.assertEqual([c["id"] for c in tech.find(self.CARDS, "web", kind="framework")], ["cargo:axum"])
        self.assertEqual([c["id"] for c in tech.find(self.CARDS, "", domain="backend")], ["cargo:axum"])
        self.assertEqual(tech.find(self.CARDS, "zig"), [])


class Commands(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = tech.PATH
        tech.PATH = os.path.join(self.tmp.name, "tech.jsonl")
        tech.save([card("npm:react", name="React", what="UI library")])

    def tearDown(self):
        tech.PATH = self.old
        self.tmp.cleanup()

    def run_cmd(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tech.main(list(args))
        return code, out.getvalue()

    def test_find_empty_calls_scout(self):
        code, out = self.run_cmd("find", "gleam")
        self.assertEqual(code, 0)
        self.assertIn("зови разведчика: tech.py stub", out)

    def test_stub_then_verify(self):
        self.assertEqual(self.run_cmd("stub", "hex:Gleam_Http", "--what", "HTTP types")[0], 0)
        self.assertEqual(self.run_cmd("stub", "hex:gleam_http")[0], 1)          # уже есть
        self.assertEqual(self.run_cmd("stub", "nonsense")[0], 1)                # id без префикса
        self.assertEqual(self.run_cmd("verify", "hex:gleam_http", "--when", "x")[0], 1)   # без ссылки
        code, _ = self.run_cmd("verify", "hex:gleam_http", "--when", "HTTP на Gleam", "--not-when", "не BEAM",
                               "--source", "https://hex.pm/packages/gleam_http")
        self.assertEqual(code, 0)
        c = {x["id"]: x for x in tech.load()}["hex:gleam_http"]
        self.assertEqual((c["checked"], c["when"], c["not_when"]), (TODAY.isoformat(), "HTTP на Gleam", "не BEAM"))
        self.assertIn("https://hex.pm/packages/gleam_http", c["sources"])
        _, out = self.run_cmd("stale")
        self.assertIn("npm:react", out)
        self.assertNotIn("hex:gleam_http", out)

    def test_show(self):
        code, out = self.run_cmd("show", "npm:react")
        self.assertEqual(code, 0)
        self.assertIn("проверено разведчиком: нет", out)
        self.assertEqual(self.run_cmd("show", "npm:nope")[0], 1)


class RealFile(unittest.TestCase):
    def test_committed_library_is_whole(self):
        if not os.path.exists(tech.PATH):
            self.skipTest("etalon/tech.jsonl ещё не собран")
        cards = tech.load()
        craft_ids = {rid for rid, _ in tech.craft_entries()}
        stack_ids = {r.get("id") for r in tech.load_stack()}
        self.assertEqual(tech.check_all(cards, stack_ids, craft_ids), [])


if __name__ == "__main__":
    unittest.main()
