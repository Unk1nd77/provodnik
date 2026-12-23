#!/usr/bin/env python3
"""Радар: что происходит в разработке. Сбор из открытых источников без входа и ключей.

  radar.py sources                     # список источников и что из них получено в прошлый раз
  radar.py pull [--days 30] [источник ...]   # собрать всё из списка (или названные источники)
  radar.py digest [--days 30]          # сложить собранное в файлы для чтения моделью
  radar.py topics                      # свести темы, найденные моделью: кто о чём говорит
  radar.py keep                        # переложить найденные темы в постоянный запас
  radar.py match <слово> [слово ...]   # что в запасе есть по этой работе (слова на русском и английском)

Источники (etalon/sources.json), запись вида «вид:имя»:
  tg:<канал>      открытый телеграм-канал, веб-страница t.me/s/<канал>
  gh:<тема>       новые репозитории GitHub по теме, набравшие звёзды за срок
  hn:             Hacker News, обсуждения с высоким счётом за срок
  reddit:<раздел> лучшее за месяц из раздела Reddit (лента RSS)
  so:<метка>      вопросы Stack Overflow по метке за срок — на чём люди спотыкаются

Правило: всё собранное — сигналы, а не факты. Пост без ссылки тоже сигнал: важна тема,
о которой говорят. Чем больше независимых источников называют одну тему, тем она
весомее. В эталон тема попадает только после проверки разведчиком по первоисточнику.

Ходит не чаще раза в секунду. Данные — в ~/.claude/ecc-local/radar/, вне репозитория.
"""
import collections
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = os.path.join(ROOT, "etalon", "sources.json")
DATA = os.path.expanduser("~/.claude/ecc-local/radar")
NOW = datetime.datetime.now(datetime.timezone.utc)
AD = re.compile(r"#реклама|erid|промокод|скидк|записаться|регистрируйтесь|зарегистрир|вебинар|"
                r"\bкурс(ы|а|ов|ам|ами|ах|е|у|ом)?\b|набор на|ваканси|#вакансия|розыгрыш|giveaway|подпис(ывайтесь|аться) на|"
                r"партн[её]рск|airdrop|аирдроп|раздач[аи] ", re.I)
CHUNK = 60000  # знаков в одном файле для модели


def fetch(url, accept="*/*"):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (provodnik-radar)", "Accept": accept})
    with urllib.request.urlopen(request, timeout=25) as response:  # noqa: S310 (адреса собраны в коде)
        return response.read().decode("utf-8", "ignore")


def clean(fragment):
    fragment = re.sub(r"<br\s*/?>|</p>", "\n", fragment or "")
    return re.sub(r"\n{3,}", "\n\n", html.unescape(re.sub(r"<[^>]+>", "", fragment))).strip()


def number(text):
    match = re.match(r"([\d.]+)\s*([KM]?)", (text or "").replace(",", "."))
    return int(float(match.group(1)) * {"": 1, "K": 1000, "M": 1000000}[match.group(2)]) if match else 0


def item(source, ident, date, text, links=(), score=0):
    return {"source": source, "id": ident, "date": date[:10], "text": text.strip(),
            "links": list(links)[:5], "score": score}


# ── телеграм ──────────────────────────────────────────────────────────────
def pull_tg(name, days):
    limit = NOW - datetime.timedelta(days=days)
    url, found = f"https://t.me/s/{name}", {}
    for _ in range(80):
        page = fetch(url)
        blocks = re.split(r'(?=<div class="tgme_widget_message_wrap)', page)[1:]
        dates = []
        for block in blocks:
            ident = re.search(r'data-post="([^"]+)"', block)
            stamp = re.search(r'<time[^>]*datetime="([^"]+)"[^>]*class="time"', block)
            if not ident or not stamp:
                continue
            dates.append(datetime.datetime.fromisoformat(stamp.group(1)))
            body = re.search(r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>\s*'
                             r'(?:<div class="tgme_widget_message_(?:footer|reactions|link_preview)'
                             r'|<a class="tgme_widget_message_link_preview|</div>)', block, re.S)
            raw = body.group(1) if body else ""
            views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
            if dates[-1] >= limit:
                found[ident.group(1)] = item(
                    f"tg:{name}", ident.group(1), stamp.group(1), clean(raw),
                    [u for u in re.findall(r'href="(https?://[^"]+)"', raw) if "t.me/" not in u],
                    number(views.group(1) if views else ""))
        before = re.search(r'href="/s/[^"]*\?before=(\d+)"', page)
        if not dates or min(dates) < limit or not before:
            break
        url = f"https://t.me/s/{name}?before={before.group(1)}"
        time.sleep(1)
    return list(found.values())


# ── GitHub: новые репозитории по теме ─────────────────────────────────────
def pull_gh(topic, days):
    since = (NOW - datetime.timedelta(days=max(days, 180))).date().isoformat()
    query = f"created:>{since} stars:>300" + (f" topic:{topic}" if topic else "")
    try:
        out = subprocess.run(["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={query}",
                              "-f", "sort=stars", "-f", "per_page=40"],
                             capture_output=True, text=True, timeout=30)
        data = json.loads(out.stdout) if out.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        data = {}
    if not data:
        data = json.loads(fetch("https://api.github.com/search/repositories?" + urllib.parse.urlencode(
            {"q": query, "sort": "stars", "per_page": 40}), "application/vnd.github+json"))
    return [item(f"gh:{topic}", r["full_name"], r["created_at"],
                 f"{r['full_name']} — {r.get('description') or ''} "
                 f"[{r.get('language') or '?'}; темы: {', '.join((r.get('topics') or [])[:6])}]",
                 [r["html_url"]], r["stargazers_count"]) for r in data.get("items") or []]


# ── Hacker News ───────────────────────────────────────────────────────────
def pull_hn(_name, days):
    since = int((NOW - datetime.timedelta(days=days)).timestamp())
    found = []
    for page in range(3):
        data = json.loads(fetch("https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode({
            "tags": "story", "numericFilters": f"created_at_i>{since},points>200",
            "hitsPerPage": 100, "page": page})))
        found += [item("hn:", str(h["objectID"]), h["created_at"], h.get("title") or "",
                       [h["url"]] if h.get("url") else [], h.get("points") or 0)
                  for h in data.get("hits") or []]
        if page + 1 >= (data.get("nbPages") or 0):
            break
        time.sleep(1)
    return found


# ── Reddit (лента RSS: без входа отдаётся только она) ─────────────────────
def pull_reddit(sub, _days):
    time.sleep(8)  # Reddit без входа отказывает при частых запросах
    feed = fetch(f"https://www.reddit.com/r/{sub}/top/.rss?t=month&limit=50", "application/atom+xml")
    found = []
    for entry in re.findall(r"<entry>(.*?)</entry>", feed, re.S):
        get = lambda tag: (re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", entry, re.S) or [0, ""])[1]  # noqa: E731
        link = re.search(r'<link href="([^"]+)"', entry)
        body = clean(html.unescape(get("content")))
        body = re.sub(r"submitted by.*", "", body, flags=re.S).strip()
        found.append(item(f"reddit:{sub}", get("id"), get("updated") or get("published"),
                          clean(get("title")) + ("\n" + body[:500] if body else ""),
                          [link.group(1)] if link else []))
    return found


# ── Stack Overflow ────────────────────────────────────────────────────────
def pull_so(tag, days):
    since = int((NOW - datetime.timedelta(days=days)).timestamp())
    request = urllib.request.Request("https://api.stackexchange.com/2.3/questions?" + urllib.parse.urlencode({
        "order": "desc", "sort": "votes", "tagged": tag, "site": "stackoverflow",
        "fromdate": since, "pagesize": 30}), headers={"Accept-Encoding": "identity"})
    import gzip
    with urllib.request.urlopen(request, timeout=25) as response:  # noqa: S310
        raw = response.read()
    data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    return [item(f"so:{tag}", str(q["question_id"]),
                 datetime.datetime.fromtimestamp(q["creation_date"], datetime.timezone.utc).isoformat(),
                 html.unescape(q["title"]) + f" [метки: {', '.join(q.get('tags', [])[:5])}]",
                 [q["link"]], q.get("score", 0)) for q in data.get("items") or []]


PULL = {"tg": pull_tg, "gh": pull_gh, "hn": pull_hn, "reddit": pull_reddit, "so": pull_so}


def load_sources():
    try:
        with open(SOURCES) as handle:
            return json.load(handle).get("sources") or []
    except (OSError, ValueError):
        return []


def file_of(source):
    return os.path.join(DATA, "raw", re.sub(r"[^\w.-]", "_", source) + ".jsonl")


def stored(days=None):
    limit = (NOW - datetime.timedelta(days=days)).date().isoformat() if days else ""
    folder = os.path.join(DATA, "raw")
    for name in sorted(os.listdir(folder) if os.path.isdir(folder) else []):
        with open(os.path.join(folder, name)) as handle:
            for line in handle:
                row = json.loads(line)
                if row["date"] >= limit or row["source"].startswith("gh:"):
                    yield row


def usable(row):
    """Грубый отсев без модели: реклама и пустое. Ссылка не требуется."""
    text = row["text"]
    if AD.search(text):
        return False
    return len(text) >= (200 if row["source"].startswith("tg:") else 15)


def option(args, name, default):
    if name not in args:
        return default
    try:
        return int(args[args.index(name) + 1])
    except (ValueError, IndexError):
        print(f"{name} ждёт число", file=sys.stderr)
        sys.exit(2)


def main():
    args = sys.argv[1:]
    if {"--help", "-h"} & set(args):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    mode = args[0] if args else ""
    days = option(args, "--days", 30)
    if days <= 0:
        print("--days ждёт число больше нуля", file=sys.stderr)
        return 2
    named = [a for a in args[1:] if ":" in a]
    if mode == "pull":
        for kind in (source.partition(":")[0] for source in named):
            if kind not in PULL:
                print(f"вид {kind} неизвестен; известные: {', '.join(PULL)}", file=sys.stderr)
                return 2
    os.makedirs(os.path.join(DATA, "raw"), exist_ok=True)

    if mode == "pull":
        for source in named or [s["id"] for s in load_sources()]:
            kind, _, name = source.partition(":")
            try:
                rows = PULL[kind](name, days)
            except Exception as error:  # один источник не должен ронять сбор
                print(f"{source:34} не читается: {type(error).__name__} {str(error)[:60]}")
                continue
            with open(file_of(source), "w") as handle:
                for row in rows:
                    handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            good = sum(1 for r in rows if usable(r))
            print(f"{source:34} получено {len(rows):>3} · годных {good:>3} · знаков "
                  f"{sum(len(r['text']) for r in rows if usable(r)):>6}")
            time.sleep(1)
    elif mode == "sources":
        counts = collections.Counter(r["source"] for r in stored())
        for source in load_sources():
            print(f"{source['id']:34} {source.get('topic', ''):18} в запасе: {counts.get(source['id'], 0)}")
    elif mode == "digest":
        rows = [r for r in stored(days) if usable(r)]
        for old in os.listdir(DATA):
            if old.startswith("digest-"):
                os.remove(os.path.join(DATA, old))
        parts, current = [], ""
        for row in sorted(rows, key=lambda r: (r["source"], r["date"])):
            limit = 900 if row["source"].startswith("tg:") else 400
            entry = (f"### {row['source']} | {row['id']} | {row['date']} | счёт {row['score']}\n"
                     f"{row['text'][:limit]}\n\n")
            if len(current) + len(entry) > CHUNK:
                parts.append(current)
                current = ""
            current += entry
        parts.append(current)
        for index, part in enumerate(parts, 1):
            with open(os.path.join(DATA, f"digest-{index}.md"), "w") as handle:
                handle.write(part)
        total = sum(len(p) for p in parts)
        print(f"Записей: {len(rows)} из {len(set(r['source'] for r in rows))} источников; файлов для модели: "
              f"{len(parts)}; знаков {total} (около {total // 3} токенов на чтение). Папка: {DATA}")
    elif mode == "topics":
        top = option(args, "--top", 40)  # до работы: при ошибке в stdout ничего нет
        found = []
        for name in sorted(os.listdir(DATA)):
            if name.startswith("topics-") and name.endswith(".json"):
                with open(os.path.join(DATA, name)) as handle:
                    found += json.load(handle)
        groups = collections.defaultdict(list)
        for row in found:
            groups[str(row.get("key", "")).lower().strip()].append(row)
        ranked = []
        for key, rows in groups.items():
            sources = {r.get("source", "") for r in rows}
            kinds = {s.split(":")[0] for s in sources}
            ranked.append((len(kinds), len(sources), len(rows), key, rows))
        ranked.sort(reverse=True)
        print(f"Упоминаний: {len(found)}, разных тем: {len(ranked)}. "
              "Сверху — темы, о которых говорят независимые виды источников.\n")
        for kinds, sources, count, key, rows in ranked[:top]:
            trend = collections.Counter(r.get("kind", "") for r in rows).most_common(2)
            where = ", ".join(sorted({r.get("source", "") for r in rows}))[:90]
            print(f"{key:30} видов {kinds} · источников {sources} · упоминаний {count} · "
                  f"{'/'.join(k for k, _ in trend)}\n    {rows[0].get('claim', '')[:150]}\n    [{where}]")
    elif mode == "keep":
        store = os.path.join(DATA, "store.jsonl")
        known = {}
        if os.path.exists(store):
            with open(store) as handle:
                for line in handle:
                    row = json.loads(line)
                    known[(row.get("source"), str(row.get("id")), row.get("key"))] = row
        dates = {(r["source"], str(r["id"])): r["date"] for r in stored()}
        before = len(known)
        for name in sorted(os.listdir(DATA)):
            if name.startswith("topics-") and name.endswith(".json"):
                with open(os.path.join(DATA, name)) as handle:
                    for row in json.load(handle):
                        row["key"] = str(row.get("key", "")).lower().strip()
                        row["date"] = dates.get((row.get("source"), str(row.get("id"))), NOW.date().isoformat())
                        row.setdefault("seen", NOW.date().isoformat())
                        known.setdefault((row.get("source"), str(row.get("id")), row["key"]), row)
        with open(store, "w") as handle:
            for row in known.values():
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"В запасе тем: {len(known)} (новых {len(known) - before}). Файл: {store}")
    elif mode == "match":
        words = [w.lower() for w in args[1:] if not w.startswith("--")]
        if not words:
            print("Нужны слова: radar.py match <слово> [слово ...]", file=sys.stderr)
            return 1
        store = os.path.join(DATA, "store.jsonl")
        rows = []
        if os.path.exists(store):
            with open(store) as handle:
                rows = [json.loads(line) for line in handle]
        weight = collections.Counter()
        for row in rows:
            weight[row["key"]] += 1
        hits = collections.defaultdict(list)
        for row in rows:
            text = " ".join(str(row.get(k, "")) for k in ("key", "name", "claim")).lower()
            score = sum(1 for w in words if w in text)
            if score:
                hits[row["key"]].append((score, row))
        ranked = sorted(hits.items(), key=lambda kv: (-max(s for s, _ in kv[1]), -len(kv[1])))
        if not ranked:
            print("В запасе Радара по этим словам ничего нет. Это не значит, что нового нет: запас — "
                  "только то, что собрано.")
        for key, found in ranked[:8]:
            kinds = {r["source"].split(":")[0] for _, r in found if r.get("source")}
            mark = "названо с разных сторон" if len(kinds) > 1 else (
                "один источник — НЕ ПРОВЕРЕНО" if weight[key] == 1 else "один вид источников — не проверено")
            print(f"{key}  [{mark}; упоминаний в запасе {weight[key]}]")
            for _, row in sorted(found, key=lambda x: -x[0])[:2]:
                print(f"    {row.get('date', '?')} · {row.get('source')} · {row.get('kind')}: {row.get('claim', '')[:220]}")
        if ranked:
            print("\nЭто сигналы, а не факты. По умолчанию в работу не идут: предлагаются пользователю как "
                  "вариант «новое, не проверено» рядом с проверенным.")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
