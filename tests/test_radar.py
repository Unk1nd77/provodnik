"""Радар radar.py: разбор лент (телеграм, HN, Reddit, Stack Overflow, GitHub), граница срока,
отсев рекламы, запас тем без повторов. Сеть подменена заготовленными страницами, `gh` — скрипт
на PATH, «сейчас» закреплено, данные — во временной папке вместо ~/.claude."""
import datetime
import gc
import gzip
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "scripts"))
import radar  # noqa: E402

NOW = datetime.datetime(2026, 12, 12, 12, 0, tzinfo=datetime.timezone.utc)


def tg_post(ident, stamp, text, views="1.2K"):
    return (f'<div class="tgme_widget_message_wrap js-widget_message_wrap">'
            f'<div class="tgme_widget_message js-widget_message" data-post="chan/{ident}">'
            f'<div class="tgme_widget_message_text js-message_text" dir="auto">{text}</div>'
            f'<div class="tgme_widget_message_footer compact js-message_footer">'
            f'<span class="tgme_widget_message_views">{views}</span>'
            f'<a class="tgme_widget_message_date" href="https://t.me/chan/{ident}">'
            f'<time datetime="{stamp}" class="time">08:00</time></a></div></div></div>')


def tg_page(posts, before=None):
    more = (f'<a class="tme_messages_more js-messages_more" data-before="{before}" '
            f'href="/s/chan?before={before}"></a>' if before else "")
    return "<html><body><section>" + more + "".join(posts) + "</section></body></html>"


class Net:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url, accept="*/*"):
        self.calls.append(url)
        for prefix, page in self.pages.items():
            if url.startswith(prefix):
                if isinstance(page, Exception):
                    raise page
                return page
        raise OSError("нет заготовки для " + url)


class RadarTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "radar")
        self.bin = os.path.join(self.tmp.name, "bin")
        os.makedirs(self.bin)
        self.gh(None)
        self.saved = (radar.DATA, radar.NOW, radar.fetch, os.environ["PATH"], os.environ.get("HOME"))
        radar.DATA, radar.NOW = self.data, NOW
        os.environ["PATH"] = self.bin + os.pathsep + os.environ["PATH"]
        os.environ["HOME"] = self.tmp.name
        self.sleep = mock.patch("time.sleep")
        self.sleep.start()

    def tearDown(self):
        self.sleep.stop()
        radar.DATA, radar.NOW, radar.fetch, os.environ["PATH"], home = self.saved
        if home is not None:
            os.environ["HOME"] = home
        self.tmp.cleanup()

    def gh(self, answer):
        path = os.path.join(self.bin, "gh")
        with open(path, "w") as handle:
            handle.write("#!/bin/sh\n" + (f"cat <<'EOF'\n{answer}\nEOF\n" if answer else "exit 1\n"))
        os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)

    def net(self, pages):
        radar.fetch = Net(pages)
        return radar.fetch

    def run_main(self, *args):
        old = sys.argv
        sys.argv = ["radar.py", *args]
        out = io.StringIO()
        try:
            with redirect_stdout(out):
                code = radar.main()
        finally:
            sys.argv = old
        return code, out.getvalue()

    def raw(self, source, rows):
        os.makedirs(os.path.join(self.data, "raw"), exist_ok=True)
        with open(radar.file_of(source), "w") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    # ---------- телеграм ----------

    def test_tg_takes_posts_inside_period_and_follows_pages(self):
        net = self.net({
            "https://t.me/s/chan?before=100": tg_page([
                tg_post(98, "2026-11-01T08:00:00+00:00", "старое"),
                tg_post(99, "2026-11-12T12:00:00+00:00", "ровно на границе")], before=97),
            "https://t.me/s/chan": tg_page([
                tg_post(100, "2026-12-01T08:00:00+00:00", "первое"),
                tg_post(101, "2026-12-10T08:00:00+00:00",
                        'Новое <a href="https://ex.com/a">тут</a> и <a href="https://t.me/x/1">там</a><br/>строка &amp; ещё',
                        views="987")], before=100)})
        rows = {r["id"]: r for r in radar.pull_tg("chan", 30)}
        self.assertEqual(sorted(rows), ["chan/100", "chan/101", "chan/99"])
        self.assertEqual(net.calls, ["https://t.me/s/chan", "https://t.me/s/chan?before=100"])
        post = rows["chan/101"]
        self.assertEqual(post["text"], "Новое тут и там\nстрока & ещё")
        self.assertEqual(post["links"], ["https://ex.com/a"])
        self.assertEqual((post["source"], post["date"], post["score"]), ("tg:chan", "2026-12-10", 987))

    def test_tg_odd_blocks_do_not_stop_reading(self):
        service = ('<div class="tgme_widget_message_wrap"><div class="tgme_widget_message service_message" '
                   'data-post="chan/7"><div class="tgme_widget_message_text">канал создан</div></div></div>')
        no_text = tg_post(8, "2026-12-11T08:00:00+00:00", "").replace(
            '<div class="tgme_widget_message_text js-message_text" dir="auto"></div>', "")
        no_views = tg_post(9, "2026-12-11T09:00:00+00:00", "текст").replace(
            '<span class="tgme_widget_message_views">1.2K</span>', "")
        self.net({"https://t.me/s/chan": tg_page([service, no_text, no_views])})
        rows = {r["id"]: r for r in radar.pull_tg("chan", 30)}
        self.assertEqual(sorted(rows), ["chan/8", "chan/9"])
        self.assertEqual((rows["chan/8"]["text"], rows["chan/9"]["score"]), ("", 0))

    def test_tg_stops_without_next_page(self):
        net = self.net({"https://t.me/s/chan": tg_page([tg_post(5, "2026-12-11T08:00:00+00:00", "x")])})
        self.assertEqual(len(radar.pull_tg("chan", 30)), 1)
        self.assertEqual(len(net.calls), 1)

    def test_views_numbers(self):
        cases = {"987": 987, "1.2K": 1200, "1,5K": 1500, "3M": 3000000, "": 0, "нет": 0}
        for text, value in cases.items():
            self.assertEqual(radar.number(text), value, text)

    # ---------- отсев ----------

    def test_usable_length_borders(self):
        tg = {"source": "tg:c"}
        self.assertFalse(radar.usable({**tg, "text": "я" * 199}))
        self.assertTrue(radar.usable({**tg, "text": "я" * 200}))
        self.assertFalse(radar.usable({"source": "hn:", "text": "я" * 14}))
        self.assertTrue(radar.usable({"source": "hn:", "text": "я" * 15}))

    def test_ads_are_dropped(self):
        for text in ("Скидка 50% на курс", "Вебинар в четверг", "#реклама новый сервис", "Giveaway time!",
                     "Подписывайтесь на канал", "erid: 2Vtzq"):
            self.assertFalse(radar.usable({"source": "hn:", "text": text + " " + "слово " * 40}), text)
        self.assertTrue(radar.usable({"source": "hn:", "text": "Ruff 0.9 вышел с новым форматтером"}))

    def test_cursor_editor_is_not_an_ad(self):
        # Найдено: «курс[а-я]* » из отсева рекламы ловит «Курсор» — пост о редакторе Cursor пропадает молча.
        text = "Курсор научился рефакторингу целых модулей"
        self.assertTrue(radar.usable({"source": "hn:", "text": text}), "пост о Cursor отсеян как реклама")

    def test_stored_respects_period_except_github(self):
        self.raw("hn:", [{"source": "hn:", "id": "1", "date": "2026-11-12", "text": "a"},
                         {"source": "hn:", "id": "2", "date": "2026-11-11", "text": "b"}])
        self.raw("gh:ai", [{"source": "gh:ai", "id": "o/r", "date": "2025-01-01", "text": "c"}])
        self.assertEqual(sorted(r["id"] for r in radar.stored(30)), ["1", "o/r"])
        self.assertEqual(len(list(radar.stored())), 3)

    # ---------- остальные источники ----------

    def test_hn_pages_until_last(self):
        hit = lambda i, url=True: {"objectID": i, "created_at": "2026-12-01T00:00:00Z", "title": f"t{i}",  # noqa: E731
                                   "points": 300, **({"url": f"https://x/{i}"} if url else {})}
        pages = iter([{"hits": [hit(1), hit(2, False)], "nbPages": 2}, {"hits": [hit(3)], "nbPages": 2}])
        urls = []
        radar.fetch = lambda url, accept="*/*": urls.append(url) or json.dumps(next(pages))
        rows = radar.pull_hn("", 30)
        self.assertEqual([r["id"] for r in rows], ["1", "2", "3"])
        since = int((NOW - datetime.timedelta(days=30)).timestamp())
        self.assertIn(f"created_at_i%3E{since}%2Cpoints%3E200", urls[0])
        self.assertEqual((rows[0]["source"], rows[0]["date"]), ("hn:", "2026-12-01"))
        self.assertEqual((rows[1]["links"], rows[0]["score"]), ([], 300))

    def test_hn_reads_at_most_three_pages(self):
        urls = []
        radar.fetch = lambda url, accept="*/*": urls.append(url) or json.dumps({"hits": [], "nbPages": 10})
        radar.pull_hn("", 30)
        self.assertEqual(len(urls), 3)

    def test_reddit_feed(self):
        feed = ('<feed>\n<entry>\n<id>t3_a</id>\n<updated>2026-12-05T10:00:00+00:00</updated>\n'
                '<link href="https://www.reddit.com/r/py/a"/>\n<title>Заголовок &amp;\nсуть</title>\n'
                '<content type="html">&lt;p&gt;Текст поста&lt;/p&gt; submitted by\n&lt;a&gt;/u/x&lt;/a&gt;</content>\n</entry>\n'
                '<entry><id>t3_b</id><published>2026-12-06T10:00:00+00:00</published><title>Второй</title></entry></feed>')
        self.net({"https://www.reddit.com/r/py/": feed})
        rows = radar.pull_reddit("py", 30)
        self.assertEqual([(r["id"], r["date"]) for r in rows], [("t3_a", "2026-12-05"), ("t3_b", "2026-12-06")])
        self.assertEqual(rows[0]["text"], "Заголовок &\nсуть\nТекст поста")
        self.assertEqual(rows[0]["source"], "reddit:py")
        self.assertEqual(rows[0]["links"], ["https://www.reddit.com/r/py/a"])
        self.assertEqual(rows[1]["text"], "Второй")

    def test_stackoverflow_gzip_answer(self):
        body = {"items": [{"question_id": 7, "creation_date": 1765000000, "title": "Why &quot;x&quot;?",
                           "tags": ["python", "uv"], "link": "https://so/q/7", "score": 4}]}

        class Answer(io.BytesIO):
            def __enter__(self):
                return self

        with mock.patch("urllib.request.urlopen", return_value=Answer(gzip.compress(json.dumps(body).encode()))) as opened:
            rows = radar.pull_so("python", 30)
        since = int((NOW - datetime.timedelta(days=30)).timestamp())
        self.assertIn(f"fromdate={since}", opened.call_args[0][0].full_url)
        self.assertEqual(rows[0]["source"], "so:python")
        self.assertEqual(rows[0]["text"], 'Why "x"? [метки: python, uv]')
        self.assertEqual((rows[0]["id"], rows[0]["score"], rows[0]["date"]), ("7", 4, "2025-12-06"))
        with mock.patch("urllib.request.urlopen", return_value=Answer(json.dumps(body).encode())):
            self.assertEqual(len(radar.pull_so("python", 30)), 1)

    def test_github_falls_back_to_api_when_gh_fails(self):
        repo = {"full_name": "o/r", "created_at": "2026-10-01T00:00:00Z", "description": None, "language": "Rust",
                "topics": ["ai"], "html_url": "https://github.com/o/r", "stargazers_count": 900}
        net = self.net({"https://api.github.com/search/repositories": json.dumps({"items": [repo]})})
        rows = radar.pull_gh("ai", 30)
        self.assertEqual(len(net.calls), 1)
        self.assertIn("created%3A%3E2026-06-15+stars%3A%3E300+topic%3Aai", net.calls[0])  # не меньше 180 дней
        self.assertEqual((rows[0]["source"], rows[0]["id"], rows[0]["date"]), ("gh:ai", "o/r", "2026-10-01"))
        self.assertEqual(rows[0]["text"], "o/r —  [Rust; темы: ai]")
        self.gh(json.dumps({"items": [repo]}))
        net = self.net({})
        self.assertEqual(radar.pull_gh("ai", 30)[0]["score"], 900)
        self.assertEqual(net.calls, [])

    # ---------- сбор ----------

    def test_pull_failing_source_does_not_stop_others(self):
        self.net({"https://t.me/s/bad": OSError("сеть"),
                  "https://t.me/s/chan": tg_page([tg_post(1, "2026-12-11T08:00:00+00:00", "пост")])})
        code, out = self.run_main("pull", "tg:bad", "tg:chan")
        self.assertEqual(code, 0)
        self.assertIn("не читается", out)
        self.assertFalse(os.path.exists(radar.file_of("tg:bad")))
        self.assertEqual([r["id"] for r in radar.stored()], ["chan/1"])

    # ---------- для модели и запас ----------

    def test_digest_splits_and_replaces_old_files(self):
        os.makedirs(self.data)
        with open(os.path.join(self.data, "digest-9.md"), "w") as handle:
            handle.write("старое")
        text = "слово " * 70  # 420 знаков, у hn обрезается до 400
        self.raw("hn:", [{"source": "hn:", "id": str(i), "date": "2026-12-01", "text": text, "score": 1}
                         for i in range(200)] + [{"source": "hn:", "id": "ad", "date": "2026-12-01",
                                                  "text": "вебинар " + text, "score": 1}])
        self.raw("tg:c", [{"source": "tg:c", "id": "c/1", "date": "2026-12-01", "text": "т" * 1000, "score": 1}])
        self.run_main("digest")
        names = sorted(n for n in os.listdir(self.data) if n.startswith("digest-"))
        self.assertEqual(names, ["digest-1.md", "digest-2.md"])
        joined = ""
        for name in names:
            with open(os.path.join(self.data, name)) as handle:
                part = handle.read()
            self.assertLessEqual(len(part), radar.CHUNK)
            joined += part
        self.assertEqual(joined.count("### hn: |"), 200)
        self.assertNotIn("| ad |", joined)
        self.assertIn("\n" + "т" * 900 + "\n", joined)  # телеграм — до 900 знаков, остальное — до 400
        self.assertNotIn("т" * 901, joined)
        self.assertIn("\n" + text[:400] + "\n", joined)

    def topics(self, name, rows):
        os.makedirs(self.data, exist_ok=True)
        with open(os.path.join(self.data, name), "w") as handle:
            json.dump(rows, handle, ensure_ascii=False)

    def store(self):
        with open(os.path.join(self.data, "store.jsonl")) as handle:
            return [json.loads(line) for line in handle]

    def test_keep_adds_once_and_keeps_first_seen(self):
        self.raw("hn:", [{"source": "hn:", "id": "5", "date": "2026-12-03", "text": "t"}])
        self.topics("topics-1.json", [{"source": "hn:", "id": 5, "key": " UV ", "claim": "быстро"},
                                      {"source": "tg:c", "id": "c/1", "key": "uv", "claim": "тоже"}])
        self.run_main("keep")
        rows = self.store()
        self.assertEqual([(r["key"], r["date"], r["seen"]) for r in rows],
                         [("uv", "2026-12-03", "2026-12-12"), ("uv", "2026-12-12", "2026-12-12")])
        radar.NOW = NOW + datetime.timedelta(days=5)
        self.run_main("keep")
        again = self.store()
        self.assertEqual(again, rows)

    def test_match_marks_independent_sources(self):
        self.topics("topics-1.json", [{"source": "hn:", "id": 1, "key": "uv", "claim": "Fast installer"},
                                      {"source": "tg:c", "id": 2, "key": "uv", "claim": "быстрый"},
                                      {"source": "tg:c", "id": 3, "key": "rye", "claim": "installer"}])
        self.run_main("keep")
        _, out = self.run_main("match", "INSTALLER", "быстрый")
        self.assertIn("uv  [названо с разных сторон; упоминаний в запасе 2]", out)
        self.assertIn("rye  [один источник — НЕ ПРОВЕРЕНО; упоминаний в запасе 1]", out)
        self.assertLess(out.index("uv  ["), out.index("rye  ["))
        _, out = self.run_main("match", "ничего")
        self.assertIn("ничего нет", out)

    def test_match_ranks_by_best_score_and_one_kind(self):
        self.topics("topics-1.json", [{"source": "tg:a", "id": 1, "key": "many", "claim": "installer"},
                                      {"source": "tg:b", "id": 2, "key": "many", "claim": "installer"},
                                      {"source": "tg:c", "id": 3, "key": "many", "claim": "installer"},
                                      {"source": "hn:", "id": 4, "key": "best", "claim": "fast installer"}])
        self.run_main("keep")
        _, out = self.run_main("match", "fast", "installer")
        self.assertLess(out.index("best  ["), out.index("many  ["))
        self.assertIn("many  [один вид источников — не проверено; упоминаний в запасе 3]", out)

    def test_match_closes_store_file(self):
        # Найдено: match читает store.jsonl через open() без закрытия (правило 13 TESTING.md).
        self.topics("topics-1.json", [{"source": "hn:", "id": 1, "key": "uv", "claim": "installer"}])
        self.run_main("keep")
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            self.run_main("match", "installer")
            gc.collect()
        leaks = [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)]
        self.assertEqual(leaks, [])


class OptionParsingTest(unittest.TestCase):
    def run_radar(self, *args):
        with tempfile.TemporaryDirectory() as home:
            env = dict(os.environ, HOME=home)
            return subprocess.run([sys.executable, os.path.join(REPO, "scripts", "radar.py"), *args],
                                  capture_output=True, text=True, env=env, timeout=30)

    def test_non_numeric_days_exits_2_without_traceback(self):
        done = self.run_radar("digest", "--days", "abc")
        self.assertEqual(done.returncode, 2)
        self.assertIn("--days ждёт число", done.stderr)
        self.assertNotIn("Traceback", done.stdout + done.stderr)

    def test_days_without_value_exits_2_without_traceback(self):
        done = self.run_radar("digest", "--days")
        self.assertEqual(done.returncode, 2)
        self.assertIn("--days ждёт число", done.stderr)
        self.assertNotIn("Traceback", done.stdout + done.stderr)

    def test_zero_or_negative_days_exits_2_and_keeps_digests(self):
        for value in ("0", "-1"):
            with self.subTest(days=value), tempfile.TemporaryDirectory() as home:
                folder = os.path.join(home, ".claude", "ecc-local", "radar")
                os.makedirs(folder)
                for name in ("digest-1.md", "digest-2.md"):
                    with open(os.path.join(folder, name), "w") as handle:
                        handle.write("old " + name)
                done = subprocess.run(
                    [sys.executable, os.path.join(REPO, "scripts", "radar.py"), "digest", "--days", value],
                    capture_output=True, text=True, env=dict(os.environ, HOME=home), timeout=30)
                self.assertEqual(done.returncode, 2, done.stdout + done.stderr)
                self.assertIn("--days ждёт число больше нуля", done.stderr)
                self.assertEqual(sorted(os.listdir(folder)), ["digest-1.md", "digest-2.md"])
                for name in ("digest-1.md", "digest-2.md"):
                    with open(os.path.join(folder, name)) as handle:
                        self.assertEqual(handle.read(), "old " + name)

    def test_non_numeric_top_exits_2_with_empty_stdout(self):
        done = self.run_radar("topics", "--top", "abc")
        self.assertEqual(done.returncode, 2)
        self.assertEqual(done.stdout, "")
        self.assertIn("--top ждёт число", done.stderr)

    def test_pull_unknown_kind_exits_2_before_collecting(self):
        done = self.run_radar("pull", "nosuch:src")
        self.assertEqual(done.returncode, 2)
        self.assertIn("вид nosuch неизвестен; известные: ", done.stderr)
        known = done.stderr.strip().split("известные: ")[1].split(", ")
        self.assertEqual(known, list(radar.PULL))
        self.assertNotIn("не читается", done.stdout)

    def test_match_without_words_exits_1_with_usage(self):
        done = self.run_radar("match")
        self.assertEqual(done.returncode, 1)
        self.assertIn("match <слово>", done.stderr)
        self.assertEqual(done.stdout, "")

    def test_match_word_on_empty_store_exits_0(self):
        done = self.run_radar("match", "слово")
        self.assertEqual(done.returncode, 0)
        self.assertIn("В запасе Радара по этим словам ничего нет", done.stdout)


if __name__ == "__main__":
    unittest.main()
