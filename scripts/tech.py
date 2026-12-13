#!/usr/bin/env python3
"""Библиотека технологий: карточка на каждую технологию — язык, фреймворк, библиотеку, базу, платформу.

  tech.py find <слова> [--kind K] [--domain D] [-n 20]   поиск по имени, описанию, домену
  tech.py show <id>                                     карточка целиком
  tech.py stale [-n 50]                                 что проверить: checked пуст или старше 90 дней
  tech.py check                                         целостность etalon/tech.jsonl
  tech.py verify <id> --when … --not-when … --source URL [--source URL]
                                                        вывод разведчика; ставит checked = сегодня
  tech.py stub <id> [--name N] [--kind K] [--what …]    заготовка для того, чего ещё нет
  tech.py collect [--limit N] [--only eco] [--id ID]    собрать или обновить карточки (нужна сеть)

Карточка — одна JSON-строка в etalon/tech.jsonl (по id): id, name, kind, domain, what, repo,
latest {version, date}, alive {releases_12m, stars, scorecard, deprecated}, license, eol
({cycle, until, lts} — новейший цикл по endoflife.date, или null), alternatives, links {craft,
tasks, skills}, when, not_when, sources, collected, checked.

id: eco:имя для пакетов (npm, pypi, cargo, go, maven, nuget, gem, composer, hex); не пакет —
lang:, db:, svc:, tool: и имя. Факты пишет машина (collect); when, not_when и checked —
разведчик (verify) по страницам, открытым в этом задании. checked null — никто не проверял:
карточка — подсказка, а не вывод. Пересборка факты обновляет, а вывод разведчика сохраняет.

Источники без ключей: api.deps.dev (версии, даты, лицензия, звёзды, OpenSSF Scorecard),
endoflife.date (циклы и конец поддержки), реестры (npm, PyPI, crates.io, hex.pm, Packagist,
RubyGems), списки awesome-* (кандидаты и домен) по указателю sindresorhus/awesome.
Ответы кэшируются в /tmp/provodnik-tech-cache; упавший источник не валит сборку.
"""
import collections
import concurrent.futures
import datetime
import glob
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "etalon", "tech.jsonl")
STACK = os.path.join(ROOT, "etalon", "stack.json")
BOOK = os.path.join(ROOT, "craft")
CATALOG = os.path.join(ROOT, "library", "catalog.jsonl")
CACHE = os.environ.get("PROVODNIK_TECH_CACHE", "/tmp/provodnik-tech-cache")
STALE_DAYS = 90
AGENT = "provodnik-tech/1.0 (technology catalog; polite batch, cached)"

ECOS = ("npm", "pypi", "cargo", "go", "maven", "nuget", "gem", "composer", "hex")
PREFIXES = ECOS + ("lang", "db", "svc", "tool")
KINDS = ("language", "framework", "library", "database", "platform", "tool", "service")
ALIAS = {"packagist": "composer", "rubygems": "gem", "crates": "cargo", "golang": "go"}
DEPSDEV = {"npm": "NPM", "pypi": "PYPI", "cargo": "CARGO", "go": "GO", "maven": "MAVEN",
           "nuget": "NUGET", "gem": "RUBYGEMS"}
ID = re.compile(r"(%s):\S+" % "|".join(PREFIXES))
PACKAGE = re.compile(r"\b(%s):([@\w][\w@./:+-]*[\w])" % "|".join(ECOS + tuple(ALIAS)))
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
FIELDS = ("id", "name", "kind", "domain", "what", "repo", "latest", "alive", "license", "eol",
          "alternatives", "links", "when", "not_when", "sources", "collected", "checked")

# Домен — по словам имени, описания и раздела awesome-списка. Подсказка для поиска, не проверка.
DOMAIN_WORDS = {
    "web": r"\bweb\b|http|html|website|rest api|graphql|websocket|browser|ssr\b",
    "frontend": r"frontend|front-end|\bui\b|component|react|vue|svelte|angular|\bcss\b|dom\b",
    "backend": r"backend|back-end|web framework|server|microservice|\brpc\b|grpc|middleware|router",
    "mobile": r"mobile|\bios\b|android|react native|flutter|swiftui|jetpack",
    "embedded": r"embedded|firmware|microcontroller|\bmcu\b|esp32|esp8266|arduino|\brtos\b|stm32|"
                r"raspberry|micropython|\biot\b|bare-metal|no_std",
    "games": r"\bgames?\b|game engine|gamedev|game dev|godot|unity|bevy|sprite|physics engine",
    "data": r"\bdata\b|dataframe|\betl\b|analytics|csv|parquet|spark|stream processing|pipeline|"
            r"visuali[sz]ation|plot|chart",
    "ml": r"machine learning|deep learning|neural|\bml\b|tensor|pytorch|tensorflow|\bnlp\b|"
          r"computer vision|reinforcement|llm|transformer|embedding",
    "llm": r"\bllm|openai|anthropic|claude|\bgpt|prompt|\brag\b|\bagents?\b|langchain",
    "desktop": r"desktop|\bgui\b|electron|tauri|\bqt\b|\bgtk|wxwidgets|\bwpf\b|winui|cocoa",
    "cli": r"command[- ]line|\bcli\b|terminal|\btui\b|shell|console|argument pars",
    "science": r"scien|numeric|numerical|linear algebra|statistic|simulation|physics|chemistry|"
               r"biolog|astronom|\bfem\b|finite element|\bode\b|solver|symbolic|math",
    "blockchain": r"blockchain|ethereum|solidity|smart contract|web3|\bevm\b|solana|bitcoin|crypto ?currenc",
    "database": r"database|\bsql\b|\borm\b|postgres|mysql|sqlite|redis|mongo|key-value|query builder|"
                r"migration",
    "devops": r"devops|deploy|docker|container|kubernetes|\bci\b|ci/cd|infrastructure|terraform|"
              r"monitoring|observab|logging|metrics|\bos\b|linux|distribution",
    "testing": r"\btest|mock|assert|fixture|benchmark|fuzz",
    "security": r"secur|crypto|encrypt|\bauth|oauth|\bjwt\b|password|vulnerab|tls\b|ssl\b",
    "networking": r"network|\btcp\b|\budp\b|socket|dns\b|proxy|\bp2p\b|protocol",
    "media": r"\bimage|video|audio|\bmedia|graphics|opengl|vulkan|\bpdf\b|font",
    "messaging": r"queue|message|broker|kafka|rabbitmq|\bmqtt\b|pub/?sub|email|telegram|slack|discord",
    "text": r"\bparser|markdown|template|\bjson\b|\byaml\b|\bxml\b|serializ|regex|i18n|unicode",
}

# Списки awesome-* (указатель — sindresorhus/awesome): репозиторий, где искать пакет, домен по умолчанию,
# сколько лучших по звёздам взять, можно ли завести карточку tool: на проект без пакета.
AWESOME = (
    ("sindresorhus/awesome-nodejs", ("npm",), [], 350, False),
    ("vinta/awesome-python", ("pypi",), [], 350, False),
    ("krzjoa/awesome-python-data-science", ("pypi",), ["data", "ml"], 200, False),
    ("rust-unofficial/awesome-rust", ("cargo",), [], 350, True),
    ("avelino/awesome-go", ("go",), [], 400, False),
    ("markets/awesome-ruby", ("gem",), [], 150, False),
    ("h4cc/awesome-elixir", ("hex",), [], 200, False),
    ("ziadoz/awesome-php", ("composer",), [], 150, False),
    ("quozd/awesome-dotnet", ("nuget",), [], 120, True),
    ("enaqx/awesome-react", ("npm",), ["web", "frontend"], 120, False),
    ("vuejs/awesome-vue", ("npm",), ["web", "frontend"], 80, False),
    ("TheComputerM/awesome-svelte", ("npm",), ["web", "frontend"], 50, False),
    ("sindresorhus/awesome-electron", ("npm",), ["desktop"], 60, True),
    ("jondot/awesome-react-native", ("npm",), ["mobile"], 80, False),
    ("vsouza/awesome-ios", ("cargo", "npm"), ["mobile"], 60, True),
    ("JStumpp/awesome-android", ("maven", "npm"), ["mobile"], 40, True),
    ("josephmisiti/awesome-machine-learning", ("pypi", "npm", "cargo", "go"), ["ml"], 200, True),
    ("nschloe/awesome-scientific-computing", ("pypi", "cargo", "npm"), ["science"], 120, True),
    ("ellisonleao/magictools", ("npm", "cargo", "pypi", "go"), ["games"], 120, True),
    ("godotengine/awesome-godot", ("npm", "cargo"), ["games"], 30, True),
    ("agucova/awesome-esp", ("pypi", "cargo", "npm"), ["embedded"], 60, True),
    ("HQarroum/awesome-iot", ("npm", "pypi", "go"), ["embedded"], 60, True),
    ("mcauser/awesome-micropython", ("pypi",), ["embedded"], 30, True),
    ("ttumiel/Awesome-Ethereum", ("npm", "pypi", "cargo", "go"), ["blockchain"], 80, True),
    ("agarrharr/awesome-cli-apps", ("npm", "cargo", "go", "pypi"), ["cli"], 120, True),
    ("fffaraz/awesome-cpp", (), [], 120, True),
    ("zigcc/awesome-zig", (), [], 40, True),
    ("numetriclabz/awesome-db", ("npm", "pypi", "go"), ["database"], 60, True),
)
NOT_TOOLS = re.compile(r"(^|[^a-z])(awesome|tutorial|book|course|guide|example|cheat|interview|list|resources?|"
                       r"learn|docs|papers?|slides|roadmap)([^a-z]|$)", re.I)
SKIP_SECTION = re.compile(r"contents|contribut|licen[cs]e|resources|tutorial|books?|websites?|podcasts?|"
                          r"videos?|newsletters?|conferences?|communit|blogs?|courses?|people|articles?|"
                          r"related|meetups?|twitter|reddit|other awesome|learning|screencasts|footnotes",
                          re.I)
# endoflife.date: категория → (префикс id, kind); device и standard не технологии стека
EOL_KIND = {"lang": ("lang", "language"), "database": ("db", "database"), "service": ("svc", "service"),
            "os": ("tool", "platform"), "framework": ("tool", "framework"), "server-app": ("tool", "tool"),
            "app": ("tool", "tool")}
CRAFT_ALIAS = {"postgresql": "postgres", "nodejs": "javascript-node", "dotnet": "csharp-dotnet",
               "c++": "cpp", "kubernetes": "kubernetes", "amazon-lambda": "aws-lambda", "next": "nextjs"}
SKILL_STOP = {"core", "cli", "api", "app", "sdk", "server", "client", "utils", "http", "web", "node", "lib",
              "react-dom", "test", "tools", "framework", "types", "plugin", "kit", "build", "data"}

LOCK = threading.Lock()
FAILS = collections.Counter()   # (хост, причина) → сколько раз
EXAMPLE = {}                    # (хост, причина) → один упавший адрес, для отчёта
CALLS = collections.Counter()   # хост → сколько запросов в сеть (без кэша)


def today():
    return datetime.date.today().isoformat()


# --- сеть ----------------------------------------------------------------

def fetch(url, kind="json", headers=None):
    """Ответ по url: JSON, текст или None (нет такого или источник упал). Кэш в CACHE, пауза, повтор на 429/5xx.

    404 кэшируется как «нет»; прочие ошибки — нет, их считает FAILS. Тесты подменяют эту функцию.
    """
    key = hashlib.sha1(url.encode()).hexdigest()
    path = os.path.join(CACHE, key[:2], key)
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as handle:
                cached = json.load(handle)
            return cached.get("body")
        except (OSError, ValueError):
            pass
    host = urllib.parse.urlsplit(url).netloc
    body, wait = None, 1.0
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": AGENT, **(headers or {})})
            with LOCK:
                CALLS[host] += 1
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8", "replace")
            body = json.loads(raw) if kind == "json" else raw
            break
        except urllib.error.HTTPError as error:
            if error.code == 404 or error.code == 410:
                body = None
                break
            if error.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(float(error.headers.get("Retry-After") or wait))
                wait *= 2
                continue
            with LOCK:
                FAILS[(host, "HTTP %d" % error.code)] += 1
                EXAMPLE[(host, "HTTP %d" % error.code)] = url
            return None
        except (urllib.error.URLError, OSError, ValueError) as error:
            if attempt < 2 and not isinstance(error, ValueError):
                time.sleep(wait)
                wait *= 2
                continue
            with LOCK:
                FAILS[(host, type(error).__name__ + ": " + str(getattr(error, "reason", error))[:60])] += 1
            return None
    time.sleep(0.05)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"url": url, "body": body}, handle)
    return body


def q(text):
    return urllib.parse.quote(text, safe="")


# --- разбор источников -----------------------------------------------------

def norm_id(ident):
    """«packagist:laravel/framework» → «composer:laravel/framework»; без хвостовой пунктуации."""
    eco, _, name = ident.partition(":")
    eco = ALIAS.get(eco, eco)
    name = name.rstrip(".,;:)»")
    if eco in ("pypi", "cargo", "gem", "hex", "composer", "nuget"):
        name = name.lower()
    if eco == "pypi":
        name = re.sub(r"[-_.]+", "-", name)
    return eco + ":" + name


def stack_packages(rows):
    """{id пакета: [id строк эталона]} — пакеты, названные в now или was строк stack.json."""
    out = collections.defaultdict(list)
    for row in rows:
        for key in ("now", "was"):
            value = row.get(key)
            for text in [value] if isinstance(value, str) else value or []:
                for eco, name in PACKAGE.findall(str(text)):
                    if eco == "maven" and ":" not in name:
                        continue   # «maven:io.ktor» — группа, а не пакет
                    # «pypi:langchain/llama-index» — два пакета: в PyPI и crates «/» в имени нет
                    names = name.split("/") if eco in ("pypi", "cargo", "gem", "hex", "nuget") else [name]
                    for one in names:
                        ident = norm_id(eco + ":" + one)
                        if row.get("id") not in out[ident]:
                            out[ident].append(row.get("id"))
    return dict(out)


def load_stack(path=STACK):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("rows") or []
    except (OSError, ValueError):
        return []


def craft_entries(folder=BOOK):
    """[(id записи, {пакеты из «покрывает» и deps=})] — без зависимости от craft.py."""
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*.md"))):
        if os.path.basename(path) == "README.md":
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        head = re.match(r"---\n(.*?)\n---", text, re.S)
        if not head:
            continue
        fields = dict(line.split(":", 1) for line in head.group(1).splitlines() if ":" in line)
        ident = fields.get("id", "").strip() or os.path.splitext(os.path.basename(path))[0]
        packages = set()
        for part in [fields.get("покрывает", "")] + fields.get("применяется", "").split(";"):
            part = part.strip()
            if part.startswith("deps="):
                part = part[5:]
            elif part.startswith(("ext=", "files=", "code=")):
                continue
            for item in part.split(","):
                item = item.strip()
                if PACKAGE.fullmatch(item):
                    packages.add(norm_id(item))
        out.append((ident, packages))
    return out


def awesome_entries(text):
    """[(раздел, имя, github owner/repo, описание)] из README awesome-списка."""
    out, section = [], ""
    for line in text.splitlines():
        heading = re.match(r"^#{2,4}\s+(.*)", line)
        if heading:
            section = re.sub(r"[\[\]()#*`]|<[^>]+>|https?://\S+", "", heading.group(1)).strip()
            continue
        if SKIP_SECTION.search(section or "contents"):
            continue
        item = re.match(r"^\s*[-*+]\s+(?::\w+:\s*)*\**\[([^\]]+)\]\((https?://github\.com/[^)\s#?]+)[^)]*\)\**\s*(?:[-–—:]\s*)?(.*)", line)
        if not item:
            continue
        parts = item.group(2).split("/")
        if len(parts) < 5 or not parts[4] or parts[3].lower() in ("sponsors", "topics", "orgs", "features", "marketplace", "apps"):
            continue
        repo = parts[3] + "/" + re.sub(r"\.git$", "", parts[4])
        desc = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", item.group(3))
        desc = re.sub(r"!\S+|<[^>]+>|[`*_]", "", desc).strip(" .")
        out.append((section, item.group(1).strip("` "), repo, desc[:200]))
    return out


def domains(*texts, base=()):
    text = " " + " ".join(t for t in texts if t).lower() + " "
    found = set(base) | {name for name, pattern in DOMAIN_WORDS.items() if re.search(pattern, text)}
    return sorted(found)


def is_pre(version):
    return bool(re.search(r"-|rc|alpha|beta|dev|pre|a\d|b\d|snapshot", str(version), re.I))


def releases_since(dates, days=365):
    edge = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    return sum(1 for d in dates if d and d[:10] >= edge)


def project_facts(project_id):
    """Звёзды, Scorecard, описание и лицензия репозитория по deps.dev; {} — нет данных."""
    if not project_id:
        return {}
    data = fetch("https://api.deps.dev/v3/projects/" + q(project_id)) or {}
    score = (data.get("scorecard") or {}).get("overallScore")
    return {"stars": data.get("starsCount"), "scorecard": score, "what": data.get("description") or "",
            "license": data.get("license") or "", "homepage": data.get("homepage") or ""}


def repo_of(url):
    match = re.search(r"(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)[/:]([\w.-]+)/([\w.-]+)", url or "", re.I)
    return ("%s/%s/%s" % (match.group(1).lower(), match.group(2), re.sub(r"\.git$", "", match.group(3)))
            if match else "")


def registry_facts(eco, name):
    """Факты из реестра: описание всегда; для hex и composer (нет в deps.dev) — и версии."""
    if eco == "npm":
        data = fetch("https://registry.npmjs.org/%s/latest" % name.replace("/", "%2F")) or {}
        return {"what": data.get("description") or "", "homepage": data.get("homepage") or ""}
    if eco == "pypi":
        info = (fetch("https://pypi.org/pypi/%s/json" % name) or {}).get("info") or {}
        return {"what": info.get("summary") or "", "homepage": info.get("home_page") or
                (info.get("project_urls") or {}).get("Homepage") or ""}
    if eco == "cargo":
        data = (fetch("https://crates.io/api/v1/crates/" + name) or {}).get("crate") or {}
        return {"what": data.get("description") or "", "homepage": data.get("homepage") or ""}
    if eco == "gem":
        data = fetch("https://rubygems.org/api/v1/gems/%s.json" % name) or {}
        return {"what": data.get("info") or "", "homepage": data.get("homepage_uri") or ""}
    if eco == "hex":
        data = fetch("https://hex.pm/api/packages/" + name)
        if not data:
            return None
        meta = data.get("meta") or {}
        releases = data.get("releases") or []
        stable = [r for r in releases if not is_pre(r.get("version"))] or releases
        latest = stable[0] if stable else {}
        links = list((meta.get("links") or {}).values())
        return {"what": meta.get("description") or "", "version": latest.get("version"),
                "date": (latest.get("inserted_at") or "")[:10] or None, "license": " OR ".join(meta.get("licenses") or []),
                "releases_12m": releases_since([r.get("inserted_at", "") for r in stable]),
                "repo": next((repo_of(l) for l in links if repo_of(l)), ""), "deprecated": False,
                "homepage": next((l for l in links if not repo_of(l)), ""),
                "source": "https://hex.pm/api/packages/" + name}
    if eco == "composer":
        data = fetch("https://repo.packagist.org/p2/%s.json" % name)
        versions = ((data or {}).get("packages") or {}).get(name) or []
        if not versions:
            return None
        full, merged = [], {}
        for v in versions:          # формат minified: в следующих версиях — только изменившиеся поля
            merged = {**merged, **{k: v2 for k, v2 in v.items() if v2 != "__unset"}}
            full.append(dict(merged))
        stable = [v for v in full if not is_pre(v.get("version"))] or full
        latest = stable[0]
        return {"what": latest.get("description") or "", "version": str(latest.get("version", "")).lstrip("v"),
                "date": (latest.get("time") or "")[:10] or None, "license": " OR ".join(latest.get("license") or []),
                "releases_12m": releases_since([v.get("time", "") for v in stable]),
                "repo": repo_of((latest.get("source") or {}).get("url")), "homepage": latest.get("homepage") or "",
                "deprecated": bool(latest.get("abandoned")), "source": "https://repo.packagist.org/p2/%s.json" % name}
    return {}


def depsdev_facts(eco, name):
    """Версия, дата, выпуски за год, лицензия, репозиторий — по api.deps.dev. None — пакета нет."""
    system = DEPSDEV[eco]
    url = "https://api.deps.dev/v3/systems/%s/packages/%s" % (system.lower(), q(name))
    data = fetch(url)
    versions = (data or {}).get("versions") or []
    if not versions:
        return None
    default = next((v for v in versions if v.get("isDefault")), None)
    if default and eco == "go" and re.match(r"v0\.0\.0-", default["versionKey"]["version"]):
        default = None   # псевдоверсия Go: если есть теги, берётся новейший тег
    if not default:
        stable = [v for v in versions if not is_pre(v["versionKey"]["version"])] or versions
        default = max(stable, key=lambda v: v.get("publishedAt") or "")
    version = default["versionKey"]["version"]
    detail = fetch(url + "/versions/" + q(version)) or {}
    links = {l.get("label"): l.get("url") for l in detail.get("links") or []}
    project = next((p["projectKey"]["id"] for p in detail.get("relatedProjects") or []
                    if p.get("relationType") == "SOURCE_REPO"), "")
    return {"name": data["packageKey"]["name"], "version": version, "date": (default.get("publishedAt") or "")[:10] or None,
            "releases_12m": releases_since([v.get("publishedAt") or "" for v in versions
                                            if not is_pre(v["versionKey"]["version"])]),
            "deprecated": bool(default.get("isDeprecated")), "license": " OR ".join(detail.get("licenses") or []),
            "repo": project or repo_of(links.get("SOURCE_REPO")), "homepage": links.get("HOMEPAGE") or "",
            "source": url}


def vanity_module(path):
    """Модуль Go под другим именем из того же репозитория (gorm.io/gorm), по deps.dev; "" — нет такого."""
    data = fetch("https://api.deps.dev/v3alpha/projects/%s:packageversions" % q(path)) or {}
    count = collections.Counter(v["versionKey"]["name"] for v in data.get("versions") or []
                                if v["versionKey"].get("system") == "GO" and v.get("relationProvenance") == "GO_ORIGIN"
                                and not v["versionKey"]["version"].startswith("v0.0.0-"))
    names = [n for n, _ in count.most_common() if n.lower() != path.lower() and not n.lower().startswith("github.com/")]
    return re.sub(r"/v\d+$", "", names[0]) if names else ""


def go_latest(name):
    """Модуль Go с наибольшей мажорной версией: github.com/go-chi/chi → github.com/go-chi/chi/v5."""
    best = depsdev_facts("go", name)
    if best and str(best["version"]).startswith("v0.0.0-") and name.startswith("github.com/"):
        vanity = vanity_module(name)   # gorm: github.com/go-gorm/gorm без тегов, теги — у gorm.io/gorm
        if vanity:
            return go_latest(vanity)
    if best is None or re.search(r"/v\d+$", name):
        return best
    for major in range(2, 12):
        found = depsdev_facts("go", "%s/v%d" % (name, major))
        if found is None:
            if major > 2 or not str(best.get("version", "")).startswith("v2"):
                break
            continue
        best = found
    return best


def package_facts(ident):
    """Факты пакета eco:имя из deps.dev и реестра; None — пакета нет ни там, ни там."""
    eco, name = ident.split(":", 1)
    if eco in DEPSDEV:
        facts = go_latest(name) if eco == "go" else depsdev_facts(eco, name)
        if facts is None:
            return None
        if eco != "go":
            extra = registry_facts(eco, name) or {}
            facts["what"] = extra.get("what", "")
            facts["homepage"] = facts.get("homepage") or extra.get("homepage", "")
        return facts
    return registry_facts(eco, name)


def same_repo(facts, repo):
    return bool(facts) and facts.get("repo", "").lower() == ("github.com/" + repo).lower()


def guesses(eco, owner, repo):
    base = repo.lower()
    names = {"npm": [base], "pypi": [base, re.sub(r"^python-|-python$|\.py$|^py-", "", base)],
             "cargo": [base, base.replace("-", "_")], "go": ["github.com/%s/%s" % (owner, repo)],
             "gem": [base], "hex": [base.replace("-", "_"), base], "composer": [(owner + "/" + repo).lower()],
             "nuget": [repo], "maven": []}.get(eco, [])
    return [n for i, n in enumerate(names) if n and n not in names[:i]]


def resolve(entry, ecos):
    """Пакет, собранный из репозитория awesome-списка: (id, факты) или (None, None). Пакет засчитан,
    только если его репозиторий в deps.dev или реестре — тот же самый (иначе одноимённый чужой)."""
    owner, repo = entry["repo"].split("/")
    for eco in ecos:
        for name in guesses(eco, owner, repo):
            ident = norm_id(eco + ":" + name)
            facts = package_facts(ident)
            if eco == "go" and facts and len(ecos) > 1 and re.search(r"^v0\.0\.0-|\+incompatible", str(facts["version"])):
                continue   # прокси Go отдаёт любой репозиторий; без тегов и go.mod это не модуль Go (FXGL — Java)
            if facts and (eco == "go" or same_repo(facts, entry["repo"])):
                if eco == "go":   # модуль под своим именем (gorm.io/gorm) — карточка на него
                    ident = "go:" + re.sub(r"/v\d+$", "", facts["name"])
                return ident, facts
    return None, None


# --- карточки ----------------------------------------------------------------

def blank(ident, name="", kind="library"):
    return {"id": ident, "name": name or ident.partition(":")[2] or ident, "kind": kind, "domain": [], "what": "",
            "repo": "", "latest": {"version": None, "date": None},
            "alive": {"releases_12m": None, "stars": None, "scorecard": None, "deprecated": False},
            "license": None, "eol": None, "alternatives": [], "links": {"craft": [], "tasks": [], "skills": 0},
            "when": "", "not_when": "", "sources": [], "collected": today(), "checked": None}


def one_line(text, limit=200):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def fill(card, facts, project=None):
    """Перенести факты в карточку: что пришло — пишется, чего нет — остаётся как было."""
    project = project or {}
    card["what"] = one_line(facts.get("what") or project.get("what") or card["what"])
    card["repo"] = facts.get("repo") or card["repo"]
    if facts.get("version"):
        card["latest"] = {"version": str(facts["version"]), "date": facts.get("date")}
    alive = card["alive"]
    for key in ("releases_12m", "deprecated"):
        if facts.get(key) is not None:
            alive[key] = facts[key]
    for key in ("stars", "scorecard"):
        if project.get(key) is not None:
            alive[key] = project[key]
    card["license"] = facts.get("license") or project.get("license") or card["license"]
    if card["license"] == "non-standard":
        card["license"] = "нестандартная"
    for url in (facts.get("source"), facts.get("homepage") or project.get("homepage")):
        if url and url.startswith("http") and url not in card["sources"]:
            card["sources"].append(url)
    return card


def package_card(ident, hint=None):
    hint = hint or {}
    card = blank(ident, hint.get("name"), hint.get("kind", "library"))
    facts = hint.get("facts") or package_facts(ident)
    if facts is None:
        card["what"] = one_line(hint.get("what"))
        return card, False
    project = project_facts(facts.get("repo")) if facts.get("repo", "").startswith("github.com/") else {}
    fill(card, facts, project)
    if not card["what"]:
        card["what"] = one_line(hint.get("what"))
    return card, True


def eol_card(product, project=None):
    prefix, kind = EOL_KIND[product["category"]]
    card = blank("%s:%s" % (prefix, product["name"]), product.get("label"), kind)
    apply_eol(card, product)
    gh = next((i["id"][len("pkg:github/"):] for i in product.get("identifiers") or []
               if i.get("type") == "purl" and i["id"].startswith("pkg:github/")), "")
    card["repo"] = "github.com/" + gh if gh else ""
    project = project if project is not None else project_facts(card["repo"])
    fill(card, {}, project)
    if not card["what"]:
        card["what"] = one_line("%s — %s" % (product.get("label"), ", ".join(product.get("tags") or [])))
    return card


def apply_eol(card, product):
    """Новейший цикл и конец его поддержки по endoflife.date; число циклов за год — в releases_12m, если пусто."""
    releases = product.get("releases") or []
    if releases:
        newest = releases[0]
        card["eol"] = {"cycle": newest.get("name"), "until": newest.get("eolFrom"), "lts": bool(newest.get("isLts"))}
        latest = newest.get("latest") or {}
        if latest.get("name") and not card["latest"]["version"]:
            card["latest"] = {"version": latest["name"], "date": latest.get("date")}
        if card["alive"]["releases_12m"] is None:
            card["alive"]["releases_12m"] = releases_since([r.get("releaseDate") or "" for r in releases])
    html = (product.get("links") or {}).get("html") or "https://endoflife.date/" + product["name"]
    if html not in card["sources"]:
        card["sources"].insert(0, html)
    if product.get("category") == "framework" and card["kind"] == "library":
        card["kind"] = "framework"


def eol_package(product):
    """Пакет продукта endoflife.date (purl), если продукт — фреймворк из поддержанной экосистемы."""
    purl = {"npm": "npm", "pypi": "pypi", "cargo": "cargo", "golang": "go", "maven": "maven", "nuget": "nuget",
            "gem": "gem", "composer": "composer", "hex": "hex"}
    for ident in product.get("identifiers") or []:
        match = re.match(r"pkg:(\w+)/(.+)", ident.get("id", "")) if ident.get("type") == "purl" else None
        if match and match.group(1) in purl:
            name = re.sub(r"(?<=.)@[^/]*$", "", urllib.parse.unquote(match.group(2)).split("?")[0])
            if match.group(1) == "maven":
                name = name.replace("/", ":")
            return norm_id(purl[match.group(1)] + ":" + name)
    return None


def kind_guess(card):
    text = (card["name"] + " " + card["what"]).lower()
    if card["kind"] != "library":
        return card["kind"]
    if re.search(r"\bframework\b", text):
        return "framework"
    if re.search(r"command[- ]line tool|\bcli tool|\btool for\b|linter|formatter|bundler|package manager", text):
        return "tool"
    return "library"


def short_name(ident):
    name = ident.split(":", 1)[1].lower()
    if name.startswith("@"):
        return name[1:].split("/")[0]
    name = re.sub(r"/v\d+$", "", name)
    return re.split(r"[/:]", name)[-1]


def link_all(cards, stack_rows, craft, catalog, siblings=None):
    """Связи: книга (covers/deps/id), строки эталона, число карточек каталога, альтернативы."""
    ids = {c["id"] for c in cards}
    in_stack = stack_packages(stack_rows)
    craft_by_pkg = collections.defaultdict(set)
    craft_ids = set()
    for rid, packages in craft:
        craft_ids.add(rid)
        for p in packages:
            craft_by_pkg[p].add(rid)
    by_tech, by_token = collections.defaultdict(set), collections.defaultdict(set)
    for i, c in enumerate(catalog):
        for t in c.get("tech") or []:
            by_tech[t].add(i)
        for token in set(re.split(r"[-_./\s]+", str(c.get("name", "")).lower())):
            by_token[token].add(i)
    alternatives = collections.defaultdict(set)
    for row_ids in [[i for i, rows in in_stack.items() if row in rows] for row in {r for v in in_stack.values() for r in v}]:
        for a in row_ids:
            alternatives[a].update(x for x in row_ids if x != a)
    index = {c["id"]: c for c in cards}
    for group in (siblings or {}).values():
        ranked = sorted((g for g in group if g in ids), key=lambda g: -(index[g]["alive"].get("stars") or 0))
        for a in ranked:
            alternatives[a].update([x for x in ranked if x != a][:3])
    for c in cards:
        short = short_name(c["id"])
        names = {short, CRAFT_ALIAS.get(short, short), CRAFT_ALIAS.get(c["id"].split(":", 1)[1], "")}
        crafted = set(craft_by_pkg.get(c["id"], ()))
        if not c["id"].split(":")[0] in ECOS or c["id"] in craft_by_pkg:
            crafted |= {n for n in names if n in craft_ids}
        c["links"]["craft"] = sorted(crafted)
        c["links"]["tasks"] = sorted(in_stack.get(c["id"], []))
        hits = set(by_tech.get(short, ()))
        if len(short) >= 3 and short not in SKILL_STOP:
            hits |= by_token.get(short, set())
        c["links"]["skills"] = len(hits)
        keep = [a for a in c.get("alternatives") or [] if a in ids]
        c["alternatives"] = sorted(set(keep) | {a for a in alternatives.get(c["id"], ()) if a in ids})[:6]
    return cards


def keep_scout(new, old):
    """Вывод разведчика (when, not_when, checked) и его ссылки при пересборке остаются."""
    if not old:
        return new
    for key in ("when", "not_when", "checked"):
        if old.get(key):
            new[key] = old[key]
    new["sources"] = new["sources"] + [s for s in old.get("sources") or [] if s not in new["sources"]]
    new["domain"] = sorted(set(new["domain"]) | set(old.get("domain") or []))
    if not new["what"]:
        new["what"] = old.get("what", "")
    return new


# --- файл ------------------------------------------------------------------

def load(path=None):
    path = path or PATH
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def save(cards, path=None):
    path = path or PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for c in sorted(cards, key=lambda c: c["id"]):
            handle.write(json.dumps({k: c.get(k) for k in FIELDS}, ensure_ascii=False, separators=(",", ":")) + "\n")


def age_days(card):
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(card.get("checked") or "")).days
    except ValueError:
        return None


def is_stale(card):
    age = age_days(card)
    return age is None or age > STALE_DAYS


def problems(card):
    found = []
    if not ID.fullmatch(str(card.get("id", ""))):
        found.append("id — eco:имя (%s) или lang:/db:/svc:/tool: и имя" % ", ".join(ECOS))
    for key in FIELDS:
        if key not in card:
            found.append("нет поля " + key)
    if card.get("kind") not in KINDS:
        found.append("kind — одно из: " + ", ".join(KINDS))
    if not str(card.get("name", "")).strip():
        found.append("пустое name")
    if not isinstance(card.get("domain"), list):
        found.append("domain — список")
    for key in ("collected",):
        if not DATE.fullmatch(str(card.get(key) or "")):
            found.append(key + " — дата ГГГГ-ММ-ДД")
    if card.get("checked") is not None and not DATE.fullmatch(str(card["checked"])):
        found.append("checked — дата ГГГГ-ММ-ДД или null")
    date = (card.get("latest") or {}).get("date")
    if date is not None and not DATE.fullmatch(str(date)):
        found.append("latest.date — дата ГГГГ-ММ-ДД или null")
    if card.get("checked") and not str(card.get("when", "")).strip():
        found.append("checked стоит, а when пуст: вывод разведчика не записан")
    bad = [s for s in card.get("sources") or [] if not str(s).startswith("http")]
    if bad:
        found.append("sources — только ссылки: " + ", ".join(map(str, bad[:3])))
    return found


def check_all(cards, stack_ids=None, craft_ids=None):
    bad = [(c.get("id", "?"), p) for c in cards for p in problems(c)]
    ids = [c.get("id") for c in cards]
    bad += [(i, "повтор id") for i in sorted({i for i in ids if ids.count(i) > 1}, key=str)] if len(ids) != len(set(ids)) else []
    if ids != sorted(ids, key=str):
        bad.append(("файл", "строки не по порядку id"))
    known = set(ids)
    for c in cards:
        bad += [(c["id"], "alternatives: нет карточки " + a) for a in c.get("alternatives") or [] if a not in known]
        links = c.get("links") or {}
        if craft_ids is not None:
            bad += [(c["id"], "links.craft: нет записи книги " + r) for r in links.get("craft") or [] if r not in craft_ids]
        if stack_ids is not None:
            bad += [(c["id"], "links.tasks: нет строки эталона " + r) for r in links.get("tasks") or [] if r not in stack_ids]
        if not isinstance(links.get("skills", 0), int):
            bad.append((c["id"], "links.skills — число"))
    return bad


# --- поиск -----------------------------------------------------------------

def score(card, words):
    name = (card["name"] + " " + card["id"]).lower()
    text = " ".join([card["what"], " ".join(card.get("domain") or []), card["kind"]]).lower()
    matched = hits = 0
    for w in words:
        if re.search(r"(?:^|[\W_])" + re.escape(w), name):
            matched, hits = matched + 1, hits + (5 if short_name(card["id"]) == w or card["name"].lower() == w else 3)
        elif re.search(r"(?:^|[\W_])" + re.escape(w), text):
            matched, hits = matched + 1, hits + 1
    return matched, hits


def find(cards, query, kind=None, domain=None, limit=20):
    """Больше всего слов запроса → точное имя → использованные в эталоне и книге → звёзды."""
    words = [w for w in re.findall(r"[\w+#.@/-]+", query.lower()) if len(w) > 1]
    out = []
    for c in cards:
        if kind and c["kind"] != kind or domain and domain not in (c.get("domain") or []):
            continue
        matched, hits = score(c, words) if words else (0, 1)
        if hits:
            used = len(c["links"]["tasks"]) + len(c["links"]["craft"])
            weight = hits * 10 + used * 3 + math.log10((c["alive"].get("stars") or 0) + 1)
            out.append((matched, weight, c))
    best = max((m for m, _, _ in out), default=0)
    out = [item for item in out if item[0] == best]
    out.sort(key=lambda item: (-item[1], item[2]["id"]))
    return [c for _, _, c in out[:limit]]


def line(card):
    mark = "проверено " + card["checked"] if card.get("checked") and not is_stale(card) else "не проверено"
    version = card["latest"].get("version") or "—"
    return "%-38s %-9s %-12s %-13s %s" % (card["id"], card["kind"], str(version)[:12], mark, card["what"][:90])


# --- сборка ----------------------------------------------------------------

def collect(limit=None, only=None, one=None, log=print):
    """Собрать карточки: seed (эталон, книга, endoflife.date, awesome-списки) → факты → связи → файл."""
    started = time.time()
    old = {c["id"]: c for c in load()}
    stack_rows, craft = load_stack(), craft_entries()
    hints = collections.OrderedDict()   # id → подсказка: name, what, domain, kind, facts

    def want(ident, **hint):
        if ident not in hints:
            hints[ident] = {"domain": set()}
        h = hints[ident]
        h["domain"] |= set(hint.pop("domain", ()))
        for key, value in hint.items():
            if value and not h.get(key):
                h[key] = value

    if one:
        want(norm_id(one) if one.split(":")[0] in ECOS + tuple(ALIAS) else one)
    else:
        for ident in stack_packages(stack_rows):
            want(ident)
        for _, packages in craft:
            for ident in sorted(packages):
                want(ident)
        for ident in old:
            want(ident)
    log("seed: эталон и книга — %d" % len(hints))

    eol = {}
    products = (fetch("https://endoflife.date/api/v1/products/full") or {}).get("result") or []
    for p in products:
        if p.get("category") not in EOL_KIND:
            continue
        package = eol_package(p) if p["category"] == "framework" else None
        ident = package or "%s:%s" % (EOL_KIND[p["category"]][0], p["name"])
        eol[ident] = p
        if not one:
            want(ident, name=p.get("label"), kind=EOL_KIND[p["category"]][1],
                 domain=domains(" ".join(p.get("tags") or []), p.get("label")))
    log("endoflife.date: продуктов %d, взято %d" % (len(products), len(eol)))

    siblings = collections.defaultdict(list)
    if not one:
        pointer = fetch("https://raw.githubusercontent.com/sindresorhus/awesome/main/readme.md", "text") or ""
        for slug, ecos, base, cap, tools in AWESOME:
            if only and only not in ecos and not (only == "tool" and tools):
                continue
            listed = ("github.com/" + slug.lower()) in pointer.lower()
            text = None
            for name in ("README.md", "readme.md", "Readme.md", "README.markdown"):
                text = fetch("https://raw.githubusercontent.com/%s/HEAD/%s" % (slug, name), "text")
                if text:
                    break
            if not text:
                log("awesome %s: не прочитан" % slug)
                continue
            entries = {}
            for section, name, repo, desc in awesome_entries(text):
                entries.setdefault(repo.lower(), {"section": section, "name": name, "repo": repo, "what": desc})
            pool = list(entries.values())
            with concurrent.futures.ThreadPoolExecutor(16) as ex:
                stars = list(ex.map(lambda e: project_facts("github.com/" + e["repo"]), pool))
            for e, p in zip(pool, stars):
                e["project"] = p
            pool = [e for e in pool if e["project"].get("stars")]
            pool.sort(key=lambda e: -e["project"]["stars"])
            pool = pool[:cap]
            with concurrent.futures.ThreadPoolExecutor(12) as ex:
                resolved = list(ex.map(lambda e: resolve(e, ecos), pool))
            got = tools_n = 0
            for e, (ident, facts) in zip(pool, resolved):
                dom = domains(e["section"], e["what"], base=base)
                if ident is None and tools and e["project"]["stars"] >= 300 and not NOT_TOOLS.search(e["repo"]):
                    ident = "tool:" + e["repo"].split("/")[1].lower()
                    facts = {"repo": "github.com/" + e["repo"], "what": e["what"]}
                    tools_n += 1
                elif ident is None:
                    continue
                else:
                    got += 1
                want(ident, name=e["name"], what=e["what"], domain=dom, facts=facts,
                     kind="tool" if ident.startswith("tool:") else None, project=e["project"])
                siblings[(slug, e["section"])].append(ident)
            log("awesome %s%s: записей %d, взято лучших %d → пакетов %d, tool: %d"
                % (slug, "" if listed else " (нет в указателе)", len(entries), len(pool), got, tools_n))

    idents = [i for i in hints if not only or i.split(":")[0] == only]
    if limit:
        idents = idents[:limit]
    log("карточек к сборке: %d" % len(idents))

    def build(ident):
        h = hints[ident]
        prefix = ident.split(":")[0]
        if prefix in ECOS:
            card, ok = package_card(ident, {"name": h.get("name"), "kind": h.get("kind") or "library",
                                            "what": h.get("what"), "facts": h.get("facts")})
            if ident in eol:
                apply_eol(card, eol[ident])
        elif ident in eol:
            card, ok = eol_card(eol[ident]), True
        else:
            card = blank(ident, h.get("name"), h.get("kind") or "tool")
            facts = h.get("facts") or {}
            project = h.get("project") or project_facts(facts.get("repo", ""))
            fill(card, facts, project)
            if facts.get("repo"):
                card["sources"].insert(0, "https://" + facts["repo"])
            ok = bool(facts or project)
        card["kind"] = kind_guess(card)
        card["domain"] = sorted(set(domains(card["name"], card["what"])) | h["domain"])
        return keep_scout(card, old.get(ident)), ok

    cards, missing = [], []
    done = 0
    with concurrent.futures.ThreadPoolExecutor(12) as ex:
        for ident, (card, ok) in zip(idents, ex.map(build, idents)):
            cards.append(card)
            if not ok:
                missing.append(ident)
            done += 1
            if done % 250 == 0:
                log("  собрано %d/%d" % (done, len(idents)))
    merged = {**old, **{c["id"]: c for c in cards}}
    cards = list(merged.values())
    try:
        with open(CATALOG, encoding="utf-8") as handle:
            catalog = [json.loads(l) for l in handle if l.strip()]
    except OSError:
        catalog = []
    link_all(cards, stack_rows, craft, catalog, siblings)
    save(cards)
    log("записано карточек: %d (новых или обновлённых %d) за %.0f с" % (len(cards), len(idents), time.time() - started))
    if missing:
        log("без фактов (нет в источниках): %d — %s" % (len(missing), ", ".join(missing[:15])))
    for (host, reason), n in sorted(FAILS.items(), key=lambda kv: -kv[1]):
        log("упал источник %s: %s — %d раз, например %s" % (host, reason, n, EXAMPLE.get((host, reason), "")))
    log("запросов в сеть: " + ", ".join("%s %d" % kv for kv in CALLS.most_common()))
    return cards


def stats(cards):
    lines = ["карточек: %d" % len(cards)]
    for title, get in (("kind", lambda c: [c["kind"]]), ("eco", lambda c: [c["id"].split(":")[0]]),
                       ("domain", lambda c: c["domain"] or ["—"])):
        count = collections.Counter(v for c in cards for v in get(c))
        lines.append(title + ": " + ", ".join("%s %d" % kv for kv in count.most_common()))
    return "\n".join(lines)


# --- команды ---------------------------------------------------------------

def options(rest, names):
    opts, words, i = collections.defaultdict(list), [], 0
    while i < len(rest):
        if rest[i] in names and i + 1 < len(rest):
            opts[rest[i].lstrip("-")].append(rest[i + 1])
            i += 2
        else:
            words.append(rest[i])
            i += 1
    return opts, words


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command, rest = argv[0], argv[1:]
    if command == "collect":
        opts, _ = options(rest, ("--limit", "--only", "--id"))
        collect(int(opts["limit"][0]) if opts["limit"] else None, (opts["only"] or [None])[0], (opts["id"] or [None])[0])
        print(stats(load()))
        return 0
    cards = load()
    index = {c["id"]: c for c in cards}
    if command == "stats":
        print(stats(cards))
        return 0
    if command == "find":
        opts, words = options(rest, ("--kind", "--domain", "-n"))
        found = find(cards, " ".join(words), (opts["kind"] or [None])[0], (opts["domain"] or [None])[0],
                     int((opts["n"] or [20])[0]))
        for c in found:
            print(line(c))
        if not found:
            print("нет карточки — зови разведчика: tech.py stub <id>, затем разведка и tech.py verify <id>. "
                  "Не пиши по памяти. Слова — по-английски; попробуй без --kind/--domain")
        elif any(is_stale(c) for c in found):
            print("! «не проверено»: карточка — факты машины без вывода; перед выбором — разведчик и verify")
        return 0
    if command == "show" and rest:
        card = index.get(rest[0]) or index.get(norm_id(rest[0]) if ":" in rest[0] else "")
        if not card:
            print("нет карточки %s — зови разведчика: tech.py stub %s" % (rest[0], rest[0]))
            return 1
        print(json.dumps(card, ensure_ascii=False, indent=1))
        age = age_days(card)
        print("проверено разведчиком: " + ("нет" if age is None else "%d дн. назад%s" % (age, ", устарело" if age > STALE_DAYS else "")))
        return 0
    if command == "stale":
        opts, _ = options(rest, ("-n",))
        old = [c for c in cards if is_stale(c)]
        old.sort(key=lambda c: (-(len(c["links"]["tasks"]) + len(c["links"]["craft"])), c["id"]))
        for c in old[:int((opts["n"] or [50])[0])]:
            used = ", ".join(c["links"]["tasks"] + c["links"]["craft"])
            print("%-40s проверено %-10s %s" % (c["id"], c.get("checked") or "никогда", ("в деле: " + used) if used else ""))
        print("на проверку: %d из %d (сначала те, на которые ссылаются эталон и книга)" % (len(old), len(cards)))
        return 0
    if command == "check":
        craft_ids = {rid for rid, _ in craft_entries()}
        stack_ids = {r.get("id") for r in load_stack()}
        bad = check_all(cards, stack_ids, craft_ids)
        for ident, problem in bad[:200]:
            print("%s: %s" % (ident, problem))
        print("карточек: %d, замечаний: %d" % (len(cards), len(bad)))
        return 1 if bad else 0
    if command == "verify" and rest:
        opts, words = options(rest[1:], ("--when", "--not-when", "--source"))
        ident = rest[0]
        card = index.get(ident)
        if not card:
            print("нет карточки %s — сначала tech.py stub %s" % (ident, ident))
            return 1
        sources = [s for s in opts["source"] if s.startswith("http")]
        if not opts["when"] or not sources:
            print("нужно --when «когда брать» и хотя бы одна --source https://… — страница, открытая в этом задании")
            return 1
        card["when"] = one_line(opts["when"][0], 600)
        if opts["not-when"]:
            card["not_when"] = one_line(opts["not-when"][0], 600)
        card["sources"] = card["sources"] + [s for s in sources if s not in card["sources"]]
        card["checked"] = today()
        save(cards)
        print("записано: %s проверено %s" % (ident, card["checked"]))
        return 0
    if command == "stub" and rest:
        opts, _ = options(rest[1:], ("--name", "--kind", "--what"))
        ident = norm_id(rest[0]) if rest[0].split(":")[0] in ECOS + tuple(ALIAS) else rest[0]
        if ident in index:
            print("карточка %s уже есть: tech.py show %s" % (ident, ident))
            return 1
        kind = (opts["kind"] or ["library" if ident.split(":")[0] in ECOS else "tool"])[0]
        card = blank(ident, (opts["name"] or [""])[0], kind)
        card["what"] = one_line((opts["what"] or [""])[0])
        bad = problems(card)
        if bad:
            print("\n".join("%s: %s" % (ident, p) for p in bad))
            return 1
        save(cards + [card])
        print("заготовка %s записана. Факты: tech.py collect --id %s (нужна сеть); вывод — разведчик: "
              "tech.py verify %s --when … --not-when … --source URL" % (ident, ident, ident))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
