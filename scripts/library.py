#!/usr/bin/env python3
"""Каталог библиотеки Проводника: все скиллы, агенты и инструкции из чужих библиотек.

  library.py build                 собрать library/catalog.jsonl из library/sources.json (нужна сеть)
  library.py find <слова> [--stage S] [--tech T] [--kind skill|agent|instruction|link] [--tier T] [-n 20]
  library.py show <id>             карточка целиком
  library.py stats                 сколько чего в каталоге
  library.py retag                 заново проставить этапы и технологии по словам, без сети
  library.py mark                  проставить статусы «эталон» и «на складе» из library/etalon-skills.json
                                   и карточек склада (поле catalog в shelf/*/*/card.json), без сети

Каталог — это карточки, а не файлы. Агент ищет по роли (stage), технологии
(tech) и словам задачи; файл скилла переносится на склад только при взятии,
после проверки. Слова поиска — по-английски: описания в библиотеках английские.

Сборка читает только тексты: дерево репозитория через GitHub API (2 запроса на
библиотеку) и первые 4 КиБ каждого файла с raw.githubusercontent.com. Ничего из
чужих репозиториев не запускается. Прочитанное кладётся в кэш по хешу git-объекта,
повторная сборка скачивает только новое.
"""
import concurrent.futures
import glob
import hashlib
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "library")
CATALOG = os.path.join(LIB, "catalog.jsonl")
SOURCES = os.path.join(LIB, "sources.json")
ETALONS = os.path.join(LIB, "etalon-skills.json")
SHELF = os.path.join(ROOT, "shelf")
CACHE = os.path.expanduser(os.environ.get("PROVODNIK_LIBRARY_CACHE", "~/.cache/provodnik/library"))
HEAD_BYTES = 4096
TIER_WEIGHT = {"official": 3, "curated": 2, "raw": 0, "link": 1}

# Этапы — те же, что в реестре (scripts/registry.py STAGES): по ним агент роли ищет своё.
STAGE_WORDS = {
    "исследование": r"research|investigat|competitor|market analysis|literature|discovery|search the web|deep dive|explor",
    "требования": r"requirement|\bprd\b|user stor|specification|\bspec\b|product manag|acceptance criteria|stakeholder",
    "устройство": r"architect|system design|\badr\b|schema design|api design|data model|domain model|microservice|design pattern",
    "план": r"\bplan|roadmap|breakdown|estimat|milestone|backlog|sprint",
    "код": r"implement|refactor|scaffold|boilerplate|debug|migrat|best practice|idiomatic|framework|library|\bsdk\b|coding",
    "вид": r"\bui\b|\bux\b|frontend|front-end|css|tailwind|figma|design system|accessib|a11y|animation|layout|typograph|visual",
    "проверка-руками": r"\btest|\bqa\b|e2e|end-to-end|playwright|cypress|selenium|verif|browser automation|regression",
    "ревью": r"review|lint|code quality|clean code|smell|static analysis",
    "безопасность": r"secur|vulnerab|owasp|pentest|threat|secret|\bauth(?!or)|\boauth|crypto|malware|exploit|fuzz|sast|cve",
    "выкладка": r"deploy|\bci\b|ci/cd|pipeline|release|docker|kubernetes|\bk8s\b|helm|terraform|infra|devops|monitor|observab|sre\b|incident",
    "продвижение": r"marketing|\bseo\b|social media|content|\bads?\b|advertis|launch|growth|copywrit|newsletter|brand|email campaign",
}
TECH_WORDS = {
    "python": r"python|django|flask|fastapi|pytest|pydantic|pandas|\buv\b",
    "typescript": r"typescript",
    "javascript": r"javascript|node\.?js|\bnpm\b|\bdeno\b|\bbun\b",
    "react": r"react|next\.?js",
    "vue": r"\bvue|nuxt",
    "angular": r"angular",
    "svelte": r"svelte",
    "rust": r"\brust\b|cargo|tokio",
    "go": r"golang|\bgo (?:modules?|code|services?|programs?|developers?|projects?|backends?|apps?|tests?)\b|\bgo\.mod|goroutine|\b(?:in|with|for|written in) go\b(?! to)",
    "java": r"\bjava\b|spring boot|\bspring\b",
    "kotlin": r"kotlin",
    "swift": r"swift|\bios\b|xcode",
    "android": r"android",
    "flutter": r"flutter|\bdart\b",
    "dotnet": r"\.net\b|dotnet|c#|csharp|blazor",
    "php": r"\bphp\b|laravel|symfony|wordpress",
    "ruby": r"\bruby\b|rails",
    "cpp": r"c\+\+|\bcpp\b",
    "sql": r"\bsql\b|postgres|mysql|sqlite|database",
    "nosql": r"mongodb|redis|dynamodb|firestore",
    "docker": r"docker|container",
    "kubernetes": r"kubernetes|\bk8s\b|helm",
    "terraform": r"terraform|opentofu|\biac\b",
    "aws": r"\baws\b|amazon web|lambda|\bs3\b",
    "gcp": r"google cloud|\bgcp\b|bigquery|firebase|vertex",
    "azure": r"azure",
    "cloudflare": r"cloudflare|wrangler|workers",
    "vercel": r"vercel",
    "supabase": r"supabase",
    "llm": r"\bllm|claude|anthropic|openai|\bgpt|prompt|\brag\b|embedding|mcp",
    "web": r"\bhtml|\bcss|frontend|web app|website",
    "mobile": r"mobile|react native|expo\b",
    "data": r"data pipeline|etl|analytics|machine learning|\bml\b|pandas|spark|jupyter",
    "payments": r"stripe|payment|billing|checkout",
    "messaging": r"telegram|slack|discord|whatsapp",
    "embedded": r"embedded|firmware|microcontroller|\bmcu\b|esp32|esp-idf|stm32|arduino|\brtos|zephyr|risc-?v|\bpico\b",
    "c": r"\bc language|\bansi c\b|\bc99\b|\bc11\b|\bc17\b|embedded c\b|\bin c\b",
    "zig": r"\bzig\b",
    "elixir": r"elixir|phoenix|liveview|\berlang|\bbeam\b|\botp\b|gleam",
    "haskell": r"haskell",
    "scala": r"\bscala\b",
    "clojure": r"clojure",
    "ocaml": r"ocaml",
    "lua": r"\blua\b|neovim",
    "julia": r"\bjulia\b",
    "web3": r"solidity|ethereum|smart contract|\bevm\b|blockchain|web3|solana",
    "games": r"godot|\bunity\b|unreal|bevy|game dev|gamedev|\bgame engine",
    "desktop": r"tauri|electron|\bqt\b|\bgtk|desktop app|\bwpf\b|winui",
}
SKIP_PARTS = re.compile(r"(^|/)(\.[^/]+|docs/[a-z]{2}(-[A-Z]{2})?|i18n|translations?|template|templates|examples?|tests?|fixtures?)/")
KINDS = (
    (re.compile(r"(^|/)SKILL\.md$"), "skill"),
    (re.compile(r"\.instructions\.md$"), "instruction"),
    (re.compile(r"\.agent\.md$"), "agent"),
    (re.compile(r"(^|/)agents/[^/]+\.md$"), "agent"),
)


def kind_of(path):
    """Вид файла по пути или None, если файл не скилл, не агент и не инструкция."""
    if SKIP_PARTS.search(path) or re.search(r"(^|/)(README|CHANGELOG|LICENSE|CONTRIBUTING)[^/]*$", path, re.I):
        return None
    for pattern, kind in KINDS:
        if pattern.search(path):
            return kind
    return None


def frontmatter(text):
    """Поля заголовка между ---: простые значения, кавычки, блоки > и |, продолжения строк."""
    match = re.match(r"﻿?---\s*\n(.*?)(\n---|\Z)", text, re.S)
    if not match:
        return {}
    fields, key = {}, None
    for line in match.group(1).splitlines():
        top = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if top:
            key, value = top.group(1), top.group(2).strip()
            if value in (">", "|", ">-", "|-", ">+", "|+"):
                value = ""
            fields[key] = value
        elif key and line.startswith((" ", "\t")) and not re.match(r"^\s+[\w-]+:\s", line):
            fields[key] = (fields[key] + " " + line.strip()).strip()
        elif line.strip():
            key = key if line.startswith((" ", "\t")) else None
    for name, value in fields.items():
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            fields[name] = value[1:-1]
    return fields


def first_line(text):
    """Описание, если в заголовке его нет: первая строка текста после заголовка, не заголовок."""
    body = re.sub(r"\A﻿?---\s*\n.*?\n---\s*\n", "", text, flags=re.S)
    for line in body.splitlines():
        line = line.strip()
        if line and not line.startswith(("#", "```", "<", "|", "!")):
            return line[:300]
    return ""


def tags(text, table):
    text = " " + text.lower() + " "
    return sorted(name for name, pattern in table.items() if re.search(pattern, text))


def card(source, path, blob, text):
    head = frontmatter(text)
    kind = kind_of(path)
    folder = path.rsplit("/", 2)[-2] if kind == "skill" and "/" in path else ""
    name = head.get("name") or folder or re.sub(r"(\.agent|\.instructions)?\.md$", "", path.rsplit("/", 1)[-1])
    description = (head.get("description") or first_line(text))[:600]
    words = name.replace("-", " ") + " " + description
    return {
        "id": source["repo"].split("/")[0].lower() + "/" + re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-"),
        "name": name,
        "kind": kind,
        "description": description,
        "stages": tags(words, STAGE_WORDS),
        "tech": tags(words, TECH_WORDS),
        "tier": source["tier"],
        "repo": source["repo"],
        "commit": source.get("commit", ""),
        "path": path,
        "blob": blob,
        "license": source.get("license") or "не указана — смотреть в папке",
        "copies": [],
        "status": "не проверен",
    }


def merge(cards):
    """Склеить копии: один git-объект — одна карточка; одно имя в одной библиотеке — одна карточка.

    Остаётся карточка с самым коротким путём из библиотеки выше по tier; остальные пути — в copies.
    Одинаковые id у разных карточек получают суффикс -2, -3…
    """
    order = sorted(cards, key=lambda c: (-TIER_WEIGHT.get(c["tier"], 0), len(c["path"]), c["repo"], c["path"]))
    kept, by_blob, by_name = [], {}, {}
    for c in order:
        twin = by_blob.get(c["blob"]) or by_name.get((c["repo"], c["kind"], c["name"].lower()))
        if twin is not None:
            twin["copies"].append(c["repo"] + ":" + c["path"])
            continue
        by_blob[c["blob"]] = c
        by_name[(c["repo"], c["kind"], c["name"].lower())] = c
        kept.append(c)
    seen = {}
    for c in kept:
        n = seen.get(c["id"], 0) + 1
        seen[c["id"]] = n
        if n > 1:
            c["id"] = "%s-%d" % (c["id"], n)
    alternatives = {}
    for c in kept:
        alternatives.setdefault((c["kind"], c["name"].lower()), []).append(c["id"])
    for c in kept:
        c["same_name"] = [i for i in alternatives[(c["kind"], c["name"].lower())] if i != c["id"]]
    return kept


def index_links(readme, known_names):
    """Записи каталога VoltAgent вида «- **[org/name](url)** - описание», которых нет среди файлов.
    Раздел (официальные или сообщество) задают только заголовки «### » вне свёрток <details>:
    внутри свёртки компании бывают свои подзаголовки («### Core Skills», «### .NET Skills» у Microsoft),
    они раздел не меняют — иначе все компании после Microsoft становились «link»."""
    out, section, depth = [], "", 0
    for line in readme.splitlines():
        depth += line.count("<details") - line.count("</details>")
        depth = max(depth, 0)
        if line.startswith("## "):
            section = ""
        elif line.startswith("### ") and depth == 0:
            section = line[4:].strip()
        m = re.match(r"^- \*\*\[([^\]]+)\]\((https?://[^)]+)\)\*\*\s*[-–—:]\s*(.+)$", line)
        if not m:
            continue
        label, url, description = m.groups()
        name = label.rsplit("/", 1)[-1].strip()
        if name.lower() in known_names:
            continue
        owner = label.split("/", 1)[0].strip().lower() if "/" in label else "voltagent"
        words = name.replace("-", " ") + " " + description
        out.append({
            "id": re.sub(r"[^a-z0-9/-]+", "-", (owner + "/" + name).lower()).strip("-"),
            "name": name, "kind": "link", "description": description.strip()[:600],
            "stages": tags(words, STAGE_WORDS), "tech": tags(words, TECH_WORDS),
            "tier": "official" if section.startswith("Official") else "link",
            "repo": "VoltAgent/awesome-agent-skills", "commit": "", "path": url, "blob": "",
            "license": "не указана — смотреть по ссылке", "copies": [], "status": "не проверен",
        })
    return out


# --- сеть ---------------------------------------------------------------

def http(url, head=None):
    request = urllib.request.Request(url, headers={"User-Agent": "provodnik-library"})
    if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
        # без ключа GitHub даёт 60 запросов в час; сборка тратит 2 на библиотеку
        request.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    if head:
        request.add_header("Range", "bytes=0-%d" % (head - 1))
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def api(path):
    return json.loads(http("https://api.github.com/" + path))


def cached_head(repo, commit, path, blob):
    file = os.path.join(CACHE, "blobs", blob[:2], blob)
    if os.path.exists(file):
        with open(file, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    url = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, commit, urllib.request.quote(path))
    text = http(url, HEAD_BYTES).decode("utf-8", errors="replace")
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, "w", encoding="utf-8") as handle:
        handle.write(text)
    return text


def build():
    with open(SOURCES) as handle:
        config = json.load(handle)
    cards = []
    for source in config["sources"]:
        meta = api("repos/" + source["repo"])
        source["commit"] = api("repos/%s/commits/%s" % (source["repo"], meta["default_branch"]))["sha"]
        source["license"] = (meta.get("license") or {}).get("spdx_id") if meta.get("license") else None
        if source["license"] in (None, "NOASSERTION"):
            source["license"] = None
        tree = api("repos/%s/git/trees/%s?recursive=1" % (source["repo"], source["commit"]))
        files = [(e["path"], e["sha"]) for e in tree["tree"] if e["type"] == "blob" and kind_of(e["path"])]
        unique = {}
        for path, blob in files:
            unique.setdefault(blob, path)
        with concurrent.futures.ThreadPoolExecutor(16) as pool:
            texts = dict(zip(unique, pool.map(
                lambda item: cached_head(source["repo"], source["commit"], item[1], item[0]), unique.items())))
        cards += [card(source, path, blob, texts[blob]) for path, blob in files]
        source["files"] = len(files)
        print("%-34s файлов %5d, разных %5d%s" % (source["repo"], len(files), len(unique),
                                                  ", дерево обрезано" if tree.get("truncated") else ""))
    kept = merge(cards)
    index = config.get("index")
    if index:
        meta = api("repos/" + index["repo"])
        index["commit"] = api("repos/%s/commits/%s" % (index["repo"], meta["default_branch"]))["sha"]
        readme = http("https://raw.githubusercontent.com/%s/%s/%s" % (index["repo"], index["commit"], index["file"]))
        links = index_links(readme.decode("utf-8", errors="replace"), {c["name"].lower() for c in kept})
        index["links"] = len(links)
        kept += links
    mark(kept, *marks())
    save(kept)
    with open(SOURCES, "w", encoding="utf-8") as handle:
        json.dump(config, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("карточек %d (из %d файлов и ссылок)" % (len(kept), len(cards) + (index or {}).get("links", 0)))


# --- поиск --------------------------------------------------------------

def load(path=CATALOG):
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def score(c, words):
    """(сколько слов запроса нашлось, вес): имя — ×3, описание — ×1, с начала слова; плюс уровень библиотеки."""
    name, text = c["name"].lower(), (c["name"] + " " + c["description"]).lower()
    hits = matched = 0
    for w in words:
        if re.search(r"(?:^|[\W_])" + re.escape(w), name):  # начало слова имени, не «manim» на «nim»
            hits, matched = hits + 3, matched + 1
        elif re.search(r"\b" + re.escape(w), text):
            hits, matched = hits + 1, matched + 1
    return matched, (hits * 10 + TIER_WEIGHT.get(c["tier"], 0) if matched else 0)


def find(cards, query, stage=None, tech=None, kind=None, tier=None, limit=20):
    """Карточки, где есть больше всего слов запроса (все — если такие есть); выше — имя и официальные."""
    words = [w for w in re.findall(r"[\w+#.-]+", query.lower()) if len(w) > 1]
    out = []
    for c in cards:
        if stage and stage not in c["stages"] or tech and tech not in c["tech"]:
            continue
        if kind and c["kind"] != kind or tier and c["tier"] != tier:
            continue
        matched, s = score(c, words) if words else (0, TIER_WEIGHT.get(c["tier"], 0) + 1)
        if s:
            out.append((matched, s, c))
    best = max((m for m, _, _ in out), default=0)
    out = [item for item in out if item[0] == best]  # «gleam http sqlite»: нет всех трёх — берём по двум
    out.sort(key=lambda item: (-item[1], item[2]["id"]))
    return [c for _, _, c in out[:limit]]


def search(cards, query, stage=None, tech=None, kind=None, tier=None, limit=20):
    """find для агента: (карточки, заметки). Пусто с фильтром — повтор без него; неполное совпадение — сказать."""
    notes, words = [], [w for w in re.findall(r"[\w+#.-]+", query.lower()) if len(w) > 1]
    found = find(cards, query, stage, tech, kind, tier, limit)
    if not found and (stage or tech):
        found = find(cards, query, None, None, kind, tier, limit)
        if found:
            notes.append("с фильтром --stage/--tech пусто — показано без него")
    if found and len(words) > 1:
        missing = [w for w in words if not any(score(c, [w])[0] for c in found)]
        if missing:
            notes.append("ни в одной карточке нет: " + ", ".join(missing))
    if not found:
        notes.append("в каталоге пусто — библиотека этого не знает. Не пиши по памяти: закажи разведчика "
                     "(agents.md, «Поворот») и запиши «пусто для <технология>» в разбор; до записи книги — строка "
                     "в route/craft-deviations.md. Слова — по-английски; попробуй и --kind link")
    return found, notes


def retag(cards):
    for c in cards:
        words = c["name"].replace("-", " ") + " " + c["description"]
        c["stages"], c["tech"] = tags(words, STAGE_WORDS), tags(words, TECH_WORDS)
    return cards


def mark(cards, etalon_ids, shelf_ids):
    """Статус карточек: «эталон» — выбран эталоном темы, «на складе» — файл перенесён на склад,
    остальные — «не проверен». Эталон важнее склада: эталон обычно и лежит на складе.
    Возвращает id, которых нет в каталоге: опечатка в эталонах или карточке склада."""
    etalon_ids, shelf_ids = set(etalon_ids), set(shelf_ids)
    for c in cards:
        c["status"] = ("эталон" if c["id"] in etalon_ids else
                       "на складе" if c["id"] in shelf_ids else "не проверен")
    return sorted((etalon_ids | shelf_ids) - {c["id"] for c in cards})


def marks(etalons=ETALONS, shelf=SHELF):
    """id эталонов (скилл темы, парный ему из also и агент темы) и id того, что лежит на складе."""
    etalon_ids, shelf_ids = set(), set()
    if os.path.exists(etalons):
        with open(etalons, encoding="utf-8") as handle:
            topics = json.load(handle).get("topics", {})
        for topic in topics.values():
            ids = [topic.get("etalon"), (topic.get("agent") or {}).get("id")] + list(topic.get("also") or [])
            etalon_ids.update(i for i in ids if i)
    for path in sorted(glob.glob(os.path.join(shelf, "*", "*", "card.json"))):
        with open(path, encoding="utf-8") as handle:
            catalog_id = json.load(handle).get("catalog")
        if catalog_id:
            shelf_ids.add(catalog_id)
    return etalon_ids, shelf_ids


def save(cards, path=CATALOG):
    with open(path, "w", encoding="utf-8") as handle:
        for c in sorted(cards, key=lambda c: c["id"]):
            handle.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")


def stats(cards):
    lines = ["карточек: %d" % len(cards)]
    for field in ("kind", "tier", "repo"):
        count = {}
        for c in cards:
            count[c[field]] = count.get(c[field], 0) + 1
        lines.append(field + ": " + ", ".join("%s %d" % kv for kv in sorted(count.items(), key=lambda kv: -kv[1])))
    for field in ("stages", "tech"):
        count = {}
        for c in cards:
            for value in c[field] or ["—"]:
                count[value] = count.get(value, 0) + 1
        lines.append(field + ": " + ", ".join("%s %d" % kv for kv in sorted(count.items(), key=lambda kv: -kv[1])))
    return "\n".join(lines)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command, rest = argv[0], argv[1:]
    if command == "build":
        build()
        return 0
    cards = load()
    if command == "retag":
        save(retag(cards))
        print(stats(cards))
        return 0
    if command == "stats":
        print(stats(cards))
        return 0
    if command == "mark":
        missing = mark(cards, *marks())
        if missing:
            print("нет в каталоге: " + ", ".join(missing))
            return 1
        save(cards)
        count = {}
        for c in cards:
            count[c["status"]] = count.get(c["status"], 0) + 1
        print("status: " + ", ".join("%s %d" % kv for kv in sorted(count.items(), key=lambda kv: -kv[1])))
        return 0
    if command == "show" and rest:
        hit = [c for c in cards if c["id"] == rest[0]]
        if not hit:
            print("нет карточки " + rest[0])
            return 1
        print(json.dumps(hit[0], ensure_ascii=False, indent=2))
        return 0
    if command == "find":
        opts, words, i = {}, [], 0
        while i < len(rest):
            if rest[i] in ("--stage", "--tech", "--kind", "--tier", "-n") and i + 1 < len(rest):
                opts[rest[i].lstrip("-")] = rest[i + 1]
                i += 2
            else:
                words.append(rest[i])
                i += 1
        if not re.fullmatch(r"[1-9]\d*", opts.get("n", "20")):
            print("-n ждёт число карточек больше нуля, а не «%s»: find <слова> -n 20" % opts["n"])
            return 2
        limit = opts.get("n", "20")
        # int() не разбирает тысячи цифр (ValueError), а карточек всегда меньше миллиарда
        limit = int(limit) if len(limit) < 10 else 10 ** 9
        found, notes = search(cards, " ".join(words), opts.get("stage"), opts.get("tech"), opts.get("kind"),
                              opts.get("tier"), limit)
        for c in found:
            print("%-44s %-11s %-8s %s" % (c["id"], c["kind"], c["tier"], c["description"][:110]))
        for note in notes:
            print("! " + note)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
