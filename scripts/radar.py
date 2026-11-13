#!/usr/bin/env python3
"""Радар: сбор постов открытых телеграм-каналов и грубый отсев. Без модели и без входа.

  radar.py stat <канал> ...            # подписчики, постов за 30 дней, доля постов со ссылками
  radar.py pull <канал> ... [--days 30]  # скачать посты за срок в папку данных
  radar.py sift [--days 30]            # отсев: что похоже на сигнал, что на рекламу; итог — файл

Читает только открытую веб-страницу канала (t.me/s/<канал>), как её видит любой
человек без аккаунта: ни ключей, ни входа. Закрытые каналы и чаты так не читаются.
Ходит не чаще раза в секунду. Данные кладёт в ~/.claude/ecc-local/radar/ — вне
репозитория. Посты — это сигналы, а не факты: в эталон попадает только то, что
потом подтверждено первоисточником.
"""
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.request

DATA = os.path.expanduser("~/.claude/ecc-local/radar")
NOW = datetime.datetime.now(datetime.timezone.utc)

SIGNAL = re.compile(
    r"\bv?\d+\.\d+(?:\.\d+)?\b|релиз|вышел|вышла|вышло|выпустил|выпуск|анонс|представил|обновлен|"
    r"release|released|launch|announc|introduc|deprecat|устарел|больше не поддерж|end of life|\bEOL\b|"
    r"заменя|замена|вместо|migrat|мигр|переезд|перешл|breaking|стандарт|standard|\bRFC\b|\bEIP\b|\bTEP\b|"
    r"уязвим|vulnerab|CVE-|архивир|archived|open.?source|опенсорс|benchmark|бенчмарк", re.I)
AD = re.compile(r"#реклама|erid|промокод|скидк|записаться|регистрируйтесь|зарегистрир|вебинар|"
                r"курс[а-я]* |набор на|ваканси|#вакансия|розыгрыш|giveaway|подпис(ывайтесь|аться) на|"
                r"партн[её]рск", re.I)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (provodnik-radar)"})
    with urllib.request.urlopen(request, timeout=20) as response:  # noqa: S310 (адрес собран в коде)
        return response.read().decode("utf-8", "ignore")


def clean(fragment):
    fragment = re.sub(r"<br\s*/?>", "\n", fragment)
    return html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def number(text):
    match = re.match(r"([\d.]+)\s*([KM]?)", (text or "").replace(",", "."))
    if not match:
        return 0
    return int(float(match.group(1)) * {"": 1, "K": 1000, "M": 1000000}[match.group(2)])


def parse(page):
    """Посты со страницы: номер, дата, текст, ссылки, просмотры."""
    posts = []
    for block in re.split(r'(?=<div class="tgme_widget_message_wrap)', page)[1:]:
        ident = re.search(r'data-post="([^"]+)"', block)
        stamp = re.search(r'<time[^>]*datetime="([^"]+)"[^>]*class="time"', block) \
            or re.search(r'tgme_widget_message_date[^>]*>\s*<time[^>]*datetime="([^"]+)"', block)
        if not ident or not stamp:
            continue
        body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>\s*'
                         r'(?:<div class="tgme_widget_message_(?:footer|reactions|link_preview)|<a class="tgme_widget_message_link_preview|</div>)',
                         block, re.S)
        raw = body.group(1) if body else ""
        links = [u for u in re.findall(r'href="(https?://[^"]+)"', raw) if "t.me/" not in u]
        views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
        posts.append({"id": ident.group(1), "date": stamp.group(1), "text": clean(raw),
                      "links": links[:8], "views": number(views.group(1) if views else ""),
                      "forwarded": "tgme_widget_message_forwarded_from" in block})
    return posts


def header(page):
    counters = dict((kind, number(value)) for value, kind in
                    re.findall(r'counter_value">([^<]+)</span>\s*<span class="counter_type">([^<]+)', page))
    title = re.search(r'tgme_channel_info_header_title[^>]*>\s*<span[^>]*>(.*?)</span>', page, re.S)
    return clean(title.group(1)) if title else "", counters.get("subscribers") or counters.get("subscriber", 0)


def pull(channel, days, max_pages=60):
    """Посты канала за срок, от новых к старым. Возвращает (название, подписчики, посты)."""
    limit = NOW - datetime.timedelta(days=days)
    url, posts, title, subs = f"https://t.me/s/{channel}", {}, "", 0
    for _ in range(max_pages):
        page = fetch(url)
        if not title:
            title, subs = header(page)
        found = parse(page)
        if not found:
            break
        for post in found:
            posts[post["id"]] = post
        oldest = min(datetime.datetime.fromisoformat(p["date"]) for p in found)
        before = re.search(r'href="/s/[^"]*\?before=(\d+)"', page)
        if oldest < limit or not before:
            break
        url = f"https://t.me/s/{channel}?before={before.group(1)}"
        time.sleep(1)
    fresh = [p for p in posts.values() if datetime.datetime.fromisoformat(p["date"]) >= limit]
    return title, subs, sorted(fresh, key=lambda p: p["date"])


def kind(post):
    text = post["text"]
    if AD.search(text):
        return "реклама"
    if len(text) < 80:
        return "пусто"
    return "сигнал" if SIGNAL.search(text) and (post["links"] or len(text) > 300) else "прочее"


def option(args, name, default):
    return int(args[args.index(name) + 1]) if name in args else default


def main():
    args = sys.argv[1:]
    mode = args[0] if args else ""
    days = option(args, "--days", 30)
    channels = [a.lstrip("@") for a in args[1:] if not a.startswith("--") and not a.isdigit()]
    os.makedirs(DATA, exist_ok=True)

    if mode in ("stat", "pull") and channels:
        for channel in channels:
            try:
                title, subs, posts = pull(channel, days)
            except OSError as error:
                print(f"{channel}: не читается ({error})")
                continue
            if not title and not posts:
                print(f"{channel}: веб-просмотр закрыт или канала нет")
                continue
            kinds = [kind(p) for p in posts]
            share = lambda k: f"{round(100 * kinds.count(k) / max(len(posts), 1))}%"  # noqa: E731
            size = sum(len(p["text"]) for p in posts)
            print(f"{channel:28} {subs:>8} подп. · за {days} дн. постов {len(posts):>3} · знаков {size:>6} · "
                  f"сигнал {share('сигнал')} · реклама {share('реклама')} · {title[:40]}")
            if mode == "pull":
                with open(os.path.join(DATA, f"{channel}.jsonl"), "w") as handle:
                    for post in posts:
                        handle.write(json.dumps(post, ensure_ascii=False) + "\n")
            time.sleep(1)
    elif mode == "sift":
        limit, picked, total, chars = NOW - datetime.timedelta(days=days), [], 0, 0
        for name in sorted(os.listdir(DATA)):
            if not name.endswith(".jsonl"):
                continue
            with open(os.path.join(DATA, name)) as handle:
                for line in handle:
                    post = json.loads(line)
                    if datetime.datetime.fromisoformat(post["date"]) < limit:
                        continue
                    total += 1
                    chars += len(post["text"])
                    if kind(post) == "сигнал":
                        picked.append(post)
        out = os.path.join(DATA, "shortlist.md")
        with open(out, "w") as handle:
            for post in picked:
                handle.write(f"### {post['id']} · {post['date'][:10]} · просмотров {post['views']}\n"
                             f"{post['text'][:1200]}\n" + "".join(f"- {u}\n" for u in post["links"][:4]) + "\n")
        kept = sum(min(len(p["text"]), 1200) for p in picked)
        print(f"Постов всего: {total} ({chars} знаков). После отсева: {len(picked)} ({kept} знаков, "
              f"примерно {kept // 3} токенов на чтение моделью). Файл: {out}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
