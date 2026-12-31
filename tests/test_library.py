"""Каталог library.py: какие файлы библиотек считаются скиллами, агентами и инструкциями, как читается
заголовок, как склеиваются копии и как агент находит нужное. Сеть не нужна."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import library  # noqa: E402

SOURCE = {"repo": "acme/skills", "tier": "curated", "commit": "abc", "license": "MIT"}


class KindOf(unittest.TestCase):
    def test_skill_agent_instruction(self):
        self.assertEqual(library.kind_of("skills/pdf/SKILL.md"), "skill")
        self.assertEqual(library.kind_of("plugins/x/agents/reviewer.md"), "agent")
        self.assertEqual(library.kind_of("agents/planner.agent.md"), "agent")
        self.assertEqual(library.kind_of("instructions/go.instructions.md"), "instruction")

    def test_copies_for_other_tools_and_translations_are_skipped(self):
        # ECC держит переводы в docs/ja-JP, сборники — копии для Gemini и Cursor в скрытых папках
        self.assertIsNone(library.kind_of("docs/ja-JP/skills/pdf/SKILL.md"))
        self.assertIsNone(library.kind_of(".gemini/skills/pdf/SKILL.md"))
        self.assertIsNone(library.kind_of("template/SKILL.md"))

    def test_other_markdown_is_not_a_card(self):
        self.assertIsNone(library.kind_of("agents/README.md"))
        self.assertIsNone(library.kind_of("skills/pdf/reference.md"))
        self.assertIsNone(library.kind_of("docs/agents-guide.md"))


class Frontmatter(unittest.TestCase):
    def test_plain_and_quoted(self):
        head = library.frontmatter('---\nname: pdf\ndescription: "Read PDFs: forms"\n---\nbody')
        self.assertEqual(head, {"name": "pdf", "description": "Read PDFs: forms"})

    def test_folded_block_and_nested_keys(self):
        text = "---\nname: x\ndescription: >-\n  Line one\n  line two\nmetadata:\n  author: me\n---\n"
        head = library.frontmatter(text)
        self.assertEqual(head["description"], "Line one line two")
        self.assertNotIn("author", head)
        self.assertEqual(head["metadata"], "")

    def test_no_header_falls_back_to_first_text_line(self):
        self.assertEqual(library.frontmatter("# Title\nText"), {})
        c = library.card(SOURCE, "agents/helper.md", "b1", "# Helper\n\nHelps with Rust code.\n")
        self.assertEqual((c["name"], c["description"]), ("helper", "Helps with Rust code."))


class Tags(unittest.TestCase):
    def test_stage_and_tech(self):
        c = library.card(SOURCE, "skills/x/SKILL.md", "b",
                         "---\nname: fastapi-security\ndescription: Security review of FastAPI services\n---\n")
        self.assertIn("безопасность", c["stages"])
        self.assertIn("ревью", c["stages"])
        self.assertIn("python", c["tech"])

    def test_coauthoring_is_not_security(self):
        # «doc-coauthoring» от Anthropic попадал в безопасность по подстроке «auth»
        self.assertNotIn("безопасность", library.tags("co-authoring documents", library.STAGE_WORDS))
        self.assertNotIn("безопасность", library.tags("coauthoring docs", library.STAGE_WORDS))
        self.assertIn("безопасность", library.tags("OAuth login and auth sessions", library.STAGE_WORDS))

    def test_go_word_is_not_golang(self):
        self.assertNotIn("go", library.tags("how to go to the market", library.TECH_WORDS))
        self.assertIn("go", library.tags("idiomatic go code", library.TECH_WORDS))
        self.assertIn("go", library.tags("golang services", library.TECH_WORDS))


def make(repo, tier, path, blob, name, description="d"):
    return library.card({"repo": repo, "tier": tier, "commit": "c"}, path, blob,
                        "---\nname: %s\ndescription: %s\n---\n" % (name, description))


class Merge(unittest.TestCase):
    def test_same_blob_in_two_libraries_keeps_higher_tier(self):
        kept = library.merge([make("big/dump", "raw", "a/b/pdf/SKILL.md", "B1", "pdf"),
                              make("anthropics/skills", "official", "skills/pdf/SKILL.md", "B1", "pdf")])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["repo"], "anthropics/skills")
        self.assertEqual(kept[0]["copies"], ["big/dump:a/b/pdf/SKILL.md"])

    def test_same_name_in_one_library_is_one_card(self):
        kept = library.merge([make("r/x", "curated", "skills/tdd/SKILL.md", "B1", "tdd"),
                              make("r/x", "curated", "pi/core/skills/tdd/SKILL.md", "B2", "tdd")])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["path"], "skills/tdd/SKILL.md")

    def test_same_name_in_two_libraries_stays_as_alternatives(self):
        kept = library.merge([make("a/one", "curated", "skills/tdd/SKILL.md", "B1", "tdd"),
                              make("b/two", "curated", "skills/tdd/SKILL.md", "B2", "tdd")])
        self.assertEqual(len(kept), 2)
        self.assertEqual(kept[0]["same_name"], [kept[1]["id"]])
        self.assertEqual(len({c["id"] for c in kept}), 2)


class IndexLinks(unittest.TestCase):
    README = ("### Official Skills by\n"
              "- **[stripe/payments](https://x/stripe)** - Accept payments with Stripe\n"
              "- **[anthropics/pdf](https://x/pdf)** - Extract text\n"
              "### Community Skills\n"
              "- **[bob/telegram-bot](https://x/tg)** - Build Telegram bots\n"
              "not a list line\n")

    def test_links_not_known_as_files(self):
        links = library.index_links(self.README, {"pdf"})
        self.assertEqual([c["id"] for c in links], ["stripe/payments", "bob/telegram-bot"])
        self.assertEqual([c["tier"] for c in links], ["official", "link"])
        self.assertIn("payments", links[0]["tech"])

    def test_subheadings_inside_company_section_keep_it_official(self):
        # кусок README VoltAgent: у Microsoft внутри свёртки свои «### Core Skills», «### .NET Skills»;
        # раньше они сбрасывали раздел, и OpenAI, Flutter, Auth0 и др. ниже получали tier «link»
        readme = ("### Official Skills by\n\n"
                  "<details>\n"
                  '<summary><h3 style="display:inline">Skills by Microsoft</h3></summary>\n\n'
                  "### Core Skills\n\n"
                  "- **[microsoft/copilot-sdk](https://x/ms1)** - Build applications powered by GitHub Copilot SDK\n\n"
                  "### .NET Skills\n\n"
                  "- **[microsoft/azure-identity-dotnet](https://x/ms2)** - Microsoft Entra ID authentication\n\n"
                  "</details>\n\n"
                  "<details>\n"
                  '<summary><h3 style="display:inline">Skills by OpenAI</h3></summary>\n\n'
                  "- **[openai/playwright](https://x/oa)** - Automate real browsers from the terminal\n\n"
                  "</details>\n\n\n"
                  "### Community Skills\n\n"
                  "<details>\n"
                  '<summary><h3 style="display:inline">Vector Databases</h3></summary>\n\n'
                  "- **[qdrant/skills](https://x/q)** - Agent skills for Qdrant vector search\n\n"
                  "</details>\n")
        links = library.index_links(readme, set())
        self.assertEqual([(c["id"], c["tier"]) for c in links],
                         [("microsoft/copilot-sdk", "official"), ("microsoft/azure-identity-dotnet", "official"),
                          ("openai/playwright", "official"), ("qdrant/skills", "link")])


class Find(unittest.TestCase):
    CARDS = [
        make("a/raw", "raw", "s/1/SKILL.md", "1", "telegram-bot", "Build a Telegram bot in Python"),
        make("anthropics/skills", "official", "s/2/SKILL.md", "2", "bot-helper", "Telegram bot patterns"),
        make("b/c", "curated", "s/3/SKILL.md", "3", "rust-review", "Review Rust code"),
    ]

    def test_all_words_must_match_and_name_ranks_first(self):
        ids = [c["name"] for c in library.find(self.CARDS, "telegram bot")]
        self.assertEqual(ids, ["telegram-bot", "bot-helper"])
        # нет карточки со всеми словами — берутся те, где слов больше всего (опыт 13.12: «gleam http sqlite» давал 0)
        self.assertEqual(len(library.find(self.CARDS, "telegram rust")), 3)
        self.assertEqual([c["name"] for c in library.find(self.CARDS, "telegram bot python")], ["telegram-bot"])

    def test_filters(self):
        self.assertEqual([c["name"] for c in library.find(self.CARDS, "", tech="rust")], ["rust-review"])
        self.assertEqual([c["name"] for c in library.find(self.CARDS, "bot", tier="official")], ["bot-helper"])
        self.assertEqual(library.find(self.CARDS, "bot", stage="безопасность"), [])

    def test_word_prefix_not_inside_other_word(self):
        cards = [make("a/b", "curated", "s/SKILL.md", "9", "x", "Covers testing")]
        self.assertEqual(len(library.find(cards, "test")), 1)
        self.assertEqual(library.find(cards, "sting"), [])

    def test_search_drops_filter_and_names_missing_words(self):
        found, notes = library.search(self.CARDS, "rust", stage="безопасность")
        self.assertEqual([c["name"] for c in found], ["rust-review"])
        self.assertIn("без него", notes[0])
        found, notes = library.search(self.CARDS, "rust gleam")
        self.assertTrue(any("gleam" in n for n in notes))

    def test_empty_search_sends_to_scout(self):
        found, notes = library.search(self.CARDS, "zig")
        self.assertEqual(found, [])
        self.assertIn("разведчика", notes[-1])

    def test_go_is_not_tagged_from_plain_english(self):
        self.assertNotIn("go", library.tags("Use it for any embedded project, go step by step", library.TECH_WORDS))
        self.assertIn("embedded", library.tags("ESP32 firmware", library.TECH_WORDS))
        self.assertIn("go", library.tags("Idiomatic Go code and goroutines", library.TECH_WORDS))

    def test_name_match_starts_a_word(self):
        cards = [make("a/b", "curated", "s/1/SKILL.md", "8", "manim-video", "Manim explainers"),
                 make("a/c", "curated", "s/2/SKILL.md", "7", "nim-lang", "Nim language")]
        self.assertEqual([c["name"] for c in library.find(cards, "nim")], ["nim-lang"])


class FindLimit(unittest.TestCase):
    def run_find(self, limit):
        return subprocess.run([sys.executable, os.path.join(REPO, "scripts", "library.py"), "find", "x", "-n", limit],
                              capture_output=True, encoding="utf-8", env=dict(os.environ, PYTHONIOENCODING="utf-8"))

    def test_bad_limit_is_a_line_and_code_2(self):
        for limit in ("abc", "0", "-1"):
            with self.subTest(limit=limit):
                done = self.run_find(limit)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("-n ждёт число карточек больше нуля", done.stdout)
                self.assertNotIn("Traceback", done.stdout + done.stderr)

    def test_number_limits_the_cards(self):
        done = self.run_find("5")
        self.assertEqual(done.returncode, 0, done.stderr)
        cards = [line for line in done.stdout.splitlines() if not line.startswith("! ")]
        self.assertTrue(0 < len(cards) <= 5, done.stdout)

    def test_huge_number_is_not_a_traceback(self):
        done = self.run_find("9" * 5000)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assertEqual(done.stdout, self.run_find("999999999").stdout)


class Mark(unittest.TestCase):
    def cards(self):
        return [make("a/x", "curated", "s/1/SKILL.md", "1", "tdd"),
                make("b/y", "curated", "s/2/SKILL.md", "2", "review"),
                make("c/z", "curated", "s/3/SKILL.md", "3", "other")]

    def test_etalon_wins_over_shelf_and_rest_is_unchecked(self):
        cards = self.cards()
        missing = library.mark(cards, {"a/tdd"}, {"a/tdd", "b/review"})
        self.assertEqual(missing, [])
        self.assertEqual([c["status"] for c in cards], ["эталон", "на складе", "не проверен"])

    def test_unknown_ids_are_reported(self):
        self.assertEqual(library.mark(self.cards(), {"a/tdd", "nope/x"}, {"gone/y"}), ["gone/y", "nope/x"])

    def test_remark_resets_old_status(self):
        cards = self.cards()
        library.mark(cards, {"a/tdd"}, set())
        library.mark(cards, set(), set())
        self.assertEqual({c["status"] for c in cards}, {"не проверен"})

    def test_marks_reads_topics_agents_and_shelf_cards(self):
        with tempfile.TemporaryDirectory() as tmp:
            etalons = os.path.join(tmp, "etalon-skills.json")
            with open(etalons, "w") as handle:
                json.dump({"topics": {"ревью": {"etalon": "a/tdd", "agent": {"id": "b/review"}},
                                      "план": {"etalon": "a/tdd", "agent": None, "also": ["d/pair"]}}}, handle)
            for name, card in (("one", {"catalog": "c/other"}), ("two", {"name": "без каталога"})):
                os.makedirs(os.path.join(tmp, "shelf", "skills", name))
                with open(os.path.join(tmp, "shelf", "skills", name, "card.json"), "w") as handle:
                    json.dump(card, handle)
            etalon_ids, shelf_ids = library.marks(etalons, os.path.join(tmp, "shelf"))
        self.assertEqual(etalon_ids, {"a/tdd", "b/review", "d/pair"})
        self.assertEqual(shelf_ids, {"c/other"})


if __name__ == "__main__":
    unittest.main()
