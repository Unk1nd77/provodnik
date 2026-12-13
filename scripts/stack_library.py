#!/usr/bin/env python3
"""Эталон стека как библиотека: карточка на каждую технологию, собранная машиной из реестров.

  stack_library.py build [--only имя,имя]   собрать etalon/tech/*.jsonl из etalon/tech/sources.json (нужна сеть);
                                            --only — скачать заново только эти источники, прочие взять из кэша;
                                            --offline — всё из кэша, без сети (после правки разбора);
                                            пустой кэш — ошибка, а не поход в сеть
  stack_library.py find <слова> [--kind K] [--eco E] [--lang L] [--status S] [-n 20]
  stack_library.py show <id>                карточка целиком и её состояние
  stack_library.py stats                    сколько чего, сколько проверено
  stack_library.py refresh <id>             проверка по требованию: перечитать версию и поддержку из реестра
  stack_library.py mark <id> --by КТО --source URL [--source URL] [--note ТЕКСТ] [--date ГГГГ-ММ-ДД]
                                            отметка разведчика: проверил по источникам

Единица — технология (язык, фреймворк, библиотека, база, ОС, сервер, сервис, инструмент), а не вид
задачи: вид задачи → варианты — это etalon/stack.json, он ссылается сюда по id. id карточки —
«экосистема:имя», как в etalon/stack.json: npm:react, pypi:django, cargo:serde, hex:phoenix,
go:github.com/gin-gonic/gin, eol:python (продукт endoflife.date), gh:owner/repo (есть только в awesome-списке).

Карточка: id, name, kind, kind_by (откуда вид: endoflife.date или догадка по описанию), ecosystem, lang, description, domains (разделы awesome-списков и метки
endoflife.date), latest {version, date; у Go с мажором /vN ещё module — путь для import), support (циклы выпуска и конец поддержки по endoflife.date),
license, repo, downloads {count, period}, sources (откуда взято), collected (дата сборки), checked.

Проверка ленивая. Сборка — это то, что сказали реестры, а не проверка: карточка без отметки
разведчика — «не проверено». Отметку (`checked`: дата, кто, источники, заметка) ставит `mark`
после того, как разведчик сверил карточку с официальными источниками; старше 90 дней — «устарело».
Пересборка отметки не стирает. `refresh` перечитывает версию из реестра, но отметку не ставит.

Сеть: только чтение открытых API реестров (hex.pm, crates.io, proxy.golang.org, pypi.org,
registry.npmjs.org), сырых README с raw.githubusercontent.com и `git clone --depth 1` репозитория
endoflife.date (его сайт и API могут быть закрыты, данные те же). Ничего скачанного не запускается.
Скачанное лежит в кэше (~/.cache/provodnik/stack), повторная сборка с --only берёт прочее оттуда.
"""
import concurrent.futures
import datetime
import glob
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TECH = os.path.join(ROOT, "etalon", "tech")
SOURCES = os.path.join(TECH, "sources.json")
CACHE = os.path.expanduser(os.environ.get("PROVODNIK_STACK_CACHE", "~/.cache/provodnik/stack"))
STALE_DAYS = 90
AGENT = "provodnik-stack-library (+https://github.com/Unk1nd77/provodnik)"
UNCHECKED, CHECKED, STALE = "не проверено", "проверено", "устарело"
GO_MAJOR_GAP = 3  # сколько мажоров /vN подряд может не быть, прежде чем поиск последнего остановится


class RegistryError(Exception):
    """Реестр не ответил или ответил не тем: версию узнать нельзя."""

# Вид технологии у endoflife.date → наш вид.
EOL_KIND = {"lang": "language", "framework": "framework", "database": "database", "os": "os",
            "server-app": "server", "app": "app", "service": "service", "device": "device",
            "standard": "standard"}
KINDS = ("language", "framework", "library", "database", "os", "server", "app", "service", "device",
         "standard", "tool")
# Вид пакета по словам описания и раздела awesome-списка; по умолчанию — library.
KIND_WORDS = (
    ("framework", r"\bframework\b|\bweb server framework|\bmicro-?framework"),
    ("database", r"\b(?:embedded |key[- ]value |time[- ]series |graph |document |vector )?database\b(?! (?:driver|client|adapter|access|migration|librar))"),
    ("tool", r"\bcommand[- ]line\b|\bcli\b|\btool\b|\blinter\b|\bformatter\b|\bbundler\b|\btask runner\b"),
)
# Разделы awesome-списков с готовыми программами, играми, примерами и чтением — не технологии:
# карточку gh: такая запись не заводит (пакету из реестра раздел всё равно добавляется).
NOT_TECH = (r"application|\bapps?\b|\bgames?\b|emulator|example|funny|showcase|text editor|productivity|"
            r"tutorial|\bbooks?\b|course|blog|podcast|video|article|resource|community|newsletter|conference|"
            r"\bpeople\b|learning|websites?\b|who uses|projects using|operating system|editor plugin|\bide\b")
# purl из identifiers endoflife.date → экосистема карточки.
PURL_ECO = {"npm": "npm", "pypi": "pypi", "cargo": "cargo", "hex": "hex", "golang": "go"}


def today():
    return datetime.date.today().isoformat()


def day(value):
    """Дата как ГГГГ-ММ-ДД или None: из date, datetime, строки ISO."""
    if value is None or value is True or value is False:
        return None
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()[:10]
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(value))
    return m.group(1) if m else None


def kind_of(name, text, default="library"):
    """Вид пакета — догадка по словам (в карточке kind_by: «догадка по описанию»): framework и database —
    по имени и описанию, tool — только по описанию («cli» в имени бывает и у библиотеки), типы
    TypeScript (@types/…) — всегда library."""
    if (name or "").startswith("@types/"):
        return default
    both = " " + ((name or "") + " " + (text or "")).lower() + " "
    only_text = " " + (text or "").lower() + " "
    for kind, pattern in KIND_WORDS:
        if re.search(pattern, only_text if kind == "tool" else both):
            return kind
    return default


def prerelease(version):
    """Предвыпуск: 1.0.0-rc.1, 6.0.0-next.3, v0.0.0-2023…-hash (псевдоверсия Go), 2.0b1, 3.0rc2, 1.2.dev3."""
    v = str(version or "")
    return bool(re.match(r"^v?\d+(\.\d+)*-", v) or re.search(r"\d(a|b|rc|alpha|beta|\.?dev|\.?pre)\d*$", v))


def flag_prerelease(latest):
    """Реестр отдал как последнюю предвыпуск — так и сказать в карточке: prerelease: true."""
    if latest and prerelease(latest.get("version")):
        latest["prerelease"] = True
    elif latest:
        latest.pop("prerelease", None)
    return latest


def repo_key(url):
    """Ссылка на репозиторий → «host/owner/repo» в нижнем регистре, чтобы сравнивать ссылки из разных мест."""
    if not url:
        return ""
    url = re.sub(r"^git\+|^git://|^ssh://git@|^git@", "", url.strip()).replace("github.com:", "github.com/")
    url = re.sub(r"^https?://(www\.)?", "", url)
    url = re.sub(r"[#?].*$", "", url).rstrip("/")
    url = re.sub(r"\.git$", "", url)
    parts = url.split("/")
    if len(parts) < 3 or "." not in parts[0]:
        return ""
    return "/".join(parts[:3]).lower()


def short(text, limit=300):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def clean_url(url):
    """git+https://github.com/a/b.git → https://github.com/a/b; прочие ссылки как есть."""
    if not url:
        return url
    key = repo_key(url)
    if key and re.match(r"^(git\+|git://|git@|ssh://)|.*\.git$", url):
        return "https://" + key
    return url


def new_card(id_, name, kind, ecosystem, lang, description, sources, **extra):
    sources = [clean_url(s) for s in sources]
    if extra.get("repo"):
        extra["repo"] = clean_url(extra["repo"])
    c = {"id": id_, "name": name, "kind": kind, "ecosystem": ecosystem, "lang": lang,
         "description": short(description), "domains": [], "latest": None, "support": None,
         "license": None, "repo": None, "downloads": None, "sources": [s for s in sources if s],
         "collected": None, "checked": None, "kind_by": "догадка по описанию"}
    c.update(extra)
    return c


# --- карточки из сырых данных источников (без сети) ---------------------

def eol_cards(products):
    """products: {slug: заголовок страницы endoflife.date}. Карточка на продукт: версия, циклы, конец поддержки."""
    out = []
    for slug, head in sorted(products.items()):
        releases = sorted(head.get("releases") or [], key=lambda r: day(r.get("releaseDate")) or "", reverse=True)
        cycles = []
        for r in releases[:4]:
            eol = r.get("eol")
            cycles.append({"cycle": str(r.get("releaseCycle")), "released": day(r.get("releaseDate")),
                           "eol": eol if isinstance(eol, bool) else day(eol),
                           "lts": bool(r.get("lts")), "latest": str(r["latest"]) if r.get("latest") else None})
        tags = head.get("tags") or []
        tags = tags.split() if isinstance(tags, str) else [str(t) for t in tags]
        latest = None
        top = next((r for r in releases if r.get("latest")), None)
        if top:
            latest = {"version": str(top["latest"]),
                      "date": day(top.get("latestReleaseDate")) or day(top.get("releaseDate"))}
        packages = []
        for ident in head.get("identifiers") or []:
            m = re.match(r"pkg:(\w+)/(.+?)(?:@.*)?$", str(ident.get("purl") or ""))
            if m and m.group(1) in PURL_ECO:
                name = urllib.parse.unquote(m.group(2))
                packages.append(PURL_ECO[m.group(1)] + ":" + (pypi_id(name) if m.group(1) == "pypi" else name))
        title = str(head.get("title") or slug)
        about = "%s — %s по endoflife.date: циклы выпуска и конец поддержки" % (title, head.get("category") or "продукт")
        c = new_card("eol:" + slug, title, EOL_KIND.get(head.get("category"), "app"),
                     "endoflife", None, about + ("; " + ", ".join(tags) if tags else ""), ["https://endoflife.date/" + slug, head.get("releasePolicyLink")],
                     domains=sorted(set(tags)), latest=latest, kind_by="endoflife.date",
                     support={"product": "eol:" + slug, "cycles": cycles}, packages=sorted(set(packages)))
        lang = [t.split("-")[0] for t in tags if t.endswith("-runtime")]
        c["lang"] = lang[0] if lang else None
        out.append(c)
    return out


def hex_cards(packages):
    out = []
    for p in packages:
        meta = p.get("meta") or {}
        version = p.get("latest_stable_version") or p.get("latest_version")
        released = next((day(r.get("inserted_at")) for r in p.get("releases") or [] if r.get("version") == version), None)
        tools = meta.get("build_tools") or []
        lang = "gleam" if "gleam" in tools or re.search(r"\bgleam", p["name"] + " " + (meta.get("description") or ""), re.I) else "erlang" if set(tools) & {"rebar3", "rebar", "erlang.mk"} and "mix" not in tools else "elixir"
        links = meta.get("links") or {}
        repo = next((v for k, v in links.items() if repo_key(v).startswith(("github.com", "gitlab.com", "codeberg.org"))), None)
        c = new_card("hex:" + p["name"], p["name"], kind_of(p["name"], meta.get("description")), "hex",
                     lang, meta.get("description"), [p.get("html_url") or "https://hex.pm/packages/" + p["name"], repo],
                     latest={"version": version, "date": released} if version else None,
                     license=", ".join(meta.get("licenses") or []) or None, repo=repo,
                     downloads={"count": (p.get("downloads") or {}).get("all"), "period": "всего"})
        out.append(c)
    return out


def crate_released(crate, version):
    """Дата выпуска версии крейта: из released (сборка) или из versions (ответ crates.io о крейте).
    updated_at не годится — его двигает любая правка крейта: выпуск старой ветки, отзыв версии."""
    if crate.get("released"):
        return day(crate["released"])
    return next((day(v.get("created_at")) for v in crate.get("versions") or [] if v.get("num") == version), None)


def crate_cards(crates):
    """crates: записи списка crates.io; released — дата выпуска max_stable_version, если её узнали."""
    out = []
    for k in crates:
        version = k.get("max_stable_version") or k.get("default_version") or k.get("max_version")
        repo = k.get("repository")
        c = new_card("cargo:" + k["name"], k["name"], kind_of(k["name"], k.get("description")), "cargo",
                     "rust", k.get("description"), ["https://crates.io/crates/" + k["name"], repo],
                     latest={"version": version, "date": crate_released(k, version)} if version else None,
                     repo=repo, downloads={"count": k.get("recent_downloads"), "period": "90 дней"})
        out.append(c)
    return out


def pypi_id(name):
    """Имя на PyPI без разницы в регистре и между - _ . (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name.lower())


def pypi_cards(projects):
    """projects: [{info: info из JSON API PyPI, uploaded: дата файлов последней версии, downloads: за 30 дней}]."""
    out = []
    for p in projects:
        info = p["info"]
        urls = {k.lower(): v for k, v in (info.get("project_urls") or {}).items() if v}
        repo = next((v for v in urls.values() if repo_key(v).startswith(("github.com", "gitlab.com", "codeberg.org"))), None)
        license_ = info.get("license_expression") or (info.get("license") or "")
        license_ = license_ if license_ and len(license_) <= 60 and "\n" not in license_ else None
        kind = kind_of(info["name"], info.get("summary"))  # Environment :: Console есть и у библиотек
        name = info["name"]
        out.append(new_card("pypi:" + pypi_id(name), name, kind, "pypi", "python", info.get("summary"),
                            ["https://pypi.org/project/%s/" % name, repo],
                            latest={"version": info.get("version"), "date": day(p.get("uploaded"))},
                            license=license_, repo=repo,
                            downloads={"count": p.get("downloads"), "period": "30 дней"}))
    return out


def npm_cards(objects, min_weekly=0):
    """objects: ответы поиска registry.npmjs.org (объекты с package и downloads); реже min_weekly в неделю — мимо."""
    out, seen = [], set()
    for o in objects:
        p = o["package"]
        if p["name"] in seen or ((o.get("downloads") or {}).get("weekly") or 0) < min_weekly:
            continue
        seen.add(p["name"])
        links = p.get("links") or {}
        repo = links.get("repository")
        lang = "typescript" if "typescript" in [k.lower() for k in p.get("keywords") or []] else "javascript"
        out.append(new_card("npm:" + p["name"], p["name"], kind_of(p["name"], p.get("description")),
                            "npm", lang, p.get("description"), [links.get("npm") or "https://www.npmjs.com/package/" + p["name"], repo],
                            latest={"version": p.get("version"), "date": day(p.get("date"))},
                            license=p.get("license") if isinstance(p.get("license"), str) else None, repo=repo,
                            downloads={"count": (o.get("downloads") or {}).get("weekly"), "period": "неделя"}))
    return out


PACKAGE_LINKS = (
    (r"crates\.io/crates/([\w-]+)", "cargo:%s"), (r"hex\.pm/packages/(\w+)", "hex:%s"),
    (r"pypi\.org/project/([\w.-]+)", "pypi:%s"), (r"npmjs\.com/package/((?:@[\w.-]+/)?[\w.-]+)", "npm:%s"),
)


def awesome_entries(markdown):
    """Записи awesome-списка: [(раздел, имя, ссылка, описание, id пакета)]. Раздел — ближайший заголовок
    ## или ###; id пакета — если в строке есть ссылка на реестр (awesome-rust пишет [[serde](crates.io/…)])."""
    out, section, fence = [], "", False
    for line in markdown.splitlines():
        if line.startswith("```"):
            fence = not fence
        if fence:
            continue
        h = re.match(r"^#{2,4}\s+(.+?)\s*#*$", line)
        if h:
            section = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", h.group(1)).strip()
            continue
        line = re.sub(r"\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)|!\[[^\]]*\]\([^)]*\)", "", line)  # значки
        m = re.match(r"^\s*[-*+]\s+\[([^\]]+)\]\((https?://[^)\s]+)\)\s*(?:\[[^\]]*\]\([^)]*\)\s*)*(?:[-–—:]\s*)?(.*)$", line)
        if not m or not section or re.match(r"(?i)contents|table of contents|resources?$|contributing|license", section):
            continue
        name, url, description = m.groups()
        package = ""
        for pattern, form in PACKAGE_LINKS:
            found = re.search(pattern, line)
            if found:
                package = form % (pypi_id(found.group(1)) if form.startswith("pypi") else found.group(1))
                break
        description = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", description)
        description = re.sub(r"!\[[^\]]*\]\([^)]*\)|<[^>]+>|[*_`]", "", description).strip()
        description = re.sub(r"^[^\w\"'(]+", "", description)  # «] - », «📚 - » перед описанием
        out.append((section, name.strip(), url, description, package))
    return out


def go_escape(path):
    """Путь модуля для proxy.golang.org: заглавная буква → «!» и строчная."""
    return re.sub(r"[A-Z]", lambda m: "!" + m.group(0).lower(), path)


def go_module(url):
    """Ссылка на репозиторий → путь модуля Go (регистр как в ссылке: пути модулей к нему чувствительны)."""
    m = re.match(r"https?://(?:www\.)?(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)/([\w.-]+)/([\w.-]+)", url or "")
    if not m:
        return ""
    return "%s/%s/%s" % (m.group(1), m.group(2), re.sub(r"\.git$", "", m.group(3)))


def go_version(info):
    """Ответ go_latest_info → latest карточки; module — путь для import, когда он не равен id."""
    if not info or not info.get("Version"):
        return None
    latest = {"version": info["Version"], "date": day(info.get("Time"))}
    if info.get("Module"):
        latest["module"] = info["Module"]
    return latest


def go_cards(list_url, entries, latest):
    """Записи awesome-go → карточки go:модуль; latest: {модуль: ответ go_latest_info — Version, Time и,
    если последний мажор живёт по пути /vN, Module}."""
    out, seen = [], set()
    for section, name, url, description, _ in entries:
        module = go_module(url)
        if not module or module in seen:
            continue
        seen.add(module)
        info = latest.get(module) or {}
        c = new_card("go:" + module, name, kind_of(name, description + " " + section), "go", "go",
                     description, ["https://pkg.go.dev/" + module, url, list_url],
                     domains=[section], repo=url,
                     latest=go_version(info))
        out.append(c)
    return out


def link(cards, lists):
    """Связать карточки: поддержка из endoflife.date — пакетам по purl; разделы awesome-списков — пакетам
    по ссылке на репозиторий; записи списков без пакета — отдельные карточки gh:owner/repo."""
    by_id = {c["id"]: c for c in cards}
    for c in cards:
        if c["ecosystem"] != "endoflife":
            continue
        for pid in c.get("packages") or []:
            target = by_id.get(pid)
            if target is not None and target["support"] is None:
                target["support"] = c["support"]
                target["sources"].append(c["sources"][0])
    by_repo = {}
    for c in cards:
        key = repo_key(c.get("repo"))
        if key and c["ecosystem"] not in ("endoflife",):
            by_repo.setdefault(key, c)
    extra = []
    for item in lists:
        for section, name, url, description, package in item["entries"]:
            key = repo_key(url)
            target = by_id.get(package) or by_repo.get(key)
            if target is None and not key:
                continue
            if target is None:
                if not key.startswith(("github.com/", "gitlab.com/", "codeberg.org/")) or re.search(NOT_TECH, section, re.I):
                    continue
                target = new_card("gh:" + key.split("/", 1)[1], name, kind_of(name, description + " " + section),
                                  "github", item["lang"], description, [url], repo=url)
                by_repo[key] = target
                extra.append(target)
            if section not in target["domains"]:
                target["domains"].append(section)
            if item["url"] not in target["sources"]:
                target["sources"].append(item["url"])
    return cards + extra


def unique(cards):
    """Один id — одна карточка: у пакета, найденного в двух местах, остаётся первая."""
    seen, out = set(), []
    for c in cards:
        if c["id"] not in seen:
            seen.add(c["id"])
            out.append(c)
    return out


def carry(cards, old, when):
    """Перенести из прежней сборки отметки разведчика и проставить дату сборки."""
    marks = {c["id"]: c.get("checked") for c in old if c.get("checked")}
    for c in cards:
        c["collected"] = when
        c["checked"] = marks.get(c["id"])
    lost = sorted(set(marks) - {c["id"] for c in cards})
    return lost


# --- состояние и поиск --------------------------------------------------

def status(c, now=None):
    checked = c.get("checked")
    if not checked:
        return UNCHECKED
    now = datetime.date.fromisoformat(now or today())
    age = (now - datetime.date.fromisoformat(checked["date"])).days
    return STALE if age > STALE_DAYS else CHECKED


def words_of(query):
    return [w for w in re.findall(r"[\w+#.:/-]+", query.lower()) if len(w) > 1]


def score(c, words):
    """(сколько слов нашлось, вес): имя и id — ×3, разделы — ×2, описание — ×1; плюс популярность."""
    name = (c["name"] + " " + c["id"]).lower()
    domains = " ".join(c.get("domains") or []).lower()
    text = (c.get("description") or "").lower()
    hits = matched = 0
    for w in words:
        pattern = r"(?:^|[\W_])" + re.escape(w)
        if re.search(pattern, name):
            hits, matched = hits + 3, matched + 1
        elif re.search(pattern, domains):
            hits, matched = hits + 2, matched + 1
        elif re.search(r"\b" + re.escape(w), text):
            hits, matched = hits + 1, matched + 1
    if not matched:
        return 0, 0
    exact = any(w == c["name"].lower() for w in words)
    count = ((c.get("downloads") or {}).get("count") or 0)
    bonus = (30 if exact else 0) + (5 if c["ecosystem"] == "endoflife" else 0) + math.log10(count + 1)
    return matched, hits * 10 + bonus


def find(cards, query, kind=None, eco=None, lang=None, state=None, limit=20, now=None):
    words = words_of(query)
    out = []
    for c in cards:
        if kind and c["kind"] != kind or eco and c["ecosystem"] != eco or lang and c.get("lang") != lang:
            continue
        if state and status(c, now) != state:
            continue
        matched, s = score(c, words) if words else (0, math.log10(((c.get("downloads") or {}).get("count") or 0) + 1) + 1)
        if s:
            out.append((matched, s, c))
    best = max((m for m, _, _ in out), default=0)
    out = [item for item in out if item[0] == best]
    out.sort(key=lambda item: (-item[1], item[2]["id"]))
    return [c for _, _, c in out[:limit]]


def search(cards, query, kind=None, eco=None, lang=None, state=None, limit=20, now=None):
    """find для агента: (карточки, заметки)."""
    notes, words = [], words_of(query)
    found = find(cards, query, kind, eco, lang, state, limit, now)
    if not found and (kind or eco or lang or state):
        found = find(cards, query, None, None, None, None, limit, now)
        if found:
            notes.append("с фильтрами пусто — показано без них")
    if found and len(words) > 1:
        missing = [w for w in words if not any(score(c, [w])[0] for c in found)]
        if missing:
            notes.append("ни в одной карточке нет: " + ", ".join(missing))
    if found and any(status(c, now) != CHECKED for c in found):
        notes.append("«%s» и «%s» — данные реестра, не проверка: перед выбором стека закажи разведчика, "
                     "итог — `stack_library.py mark <id> --by scout --source <url>`" % (UNCHECKED, STALE))
    if not found:
        notes.append("в эталоне технологий пусто. Не пиши по памяти: закажи разведчика (agents.md, «Поворот»), "
                     "он заводит карточку; слова — по-английски, имя пакета или технологии")
    return found, notes


def mark(cards, id_, by, sources, note="", when=None):
    """Отметка разведчика. Без кто и хотя бы одной ссылки не ставится: проверка по памяти — не проверка."""
    if not by or not by.strip():
        raise ValueError("нужно --by: кто проверил")
    sources = [s for s in sources or [] if re.match(r"https?://\S+$", s)]
    if not sources:
        raise ValueError("нужна хотя бы одна ссылка --source https://…, по которой проверено")
    when = when or today()
    try:
        datetime.date.fromisoformat(when)
    except ValueError:
        raise ValueError("дата --date не читается: %s, нужна ГГГГ-ММ-ДД" % when) from None
    if when > today():
        raise ValueError("дата --date из будущего: %s, сегодня %s" % (when, today()))
    hit = [c for c in cards if c["id"] == id_]
    if not hit:
        raise KeyError(id_)
    hit[0]["checked"] = {"date": when, "by": by.strip(), "sources": sources, "note": note.strip()}
    return hit[0]


def stats(cards, now=None):
    lines = ["карточек: %d" % len(cards)]
    for field, get in (("ecosystem", lambda c: [c["ecosystem"]]), ("kind", lambda c: [c["kind"]]),
                       ("lang", lambda c: [c.get("lang") or "—"]), ("status", lambda c: [status(c, now)])):
        count = {}
        for c in cards:
            for v in get(c):
                count[v] = count.get(v, 0) + 1
        lines.append(field + ": " + ", ".join("%s %d" % kv for kv in sorted(count.items(), key=lambda kv: (-kv[1], kv[0]))))
    with_support = sum(1 for c in cards if c.get("support"))
    with_version = sum(1 for c in cards if (c.get("latest") or {}).get("version"))
    lines.append("с версией: %d, со сроком поддержки: %d" % (with_version, with_support))
    return "\n".join(lines)


# --- файлы --------------------------------------------------------------

def load(folder=TECH):
    cards = []
    for path in sorted(glob.glob(os.path.join(folder, "*.jsonl"))):
        with open(path, encoding="utf-8") as handle:
            cards += [json.loads(line) for line in handle if line.strip()]
    return cards


def save(cards, folder=TECH):
    """Карточки по файлам экосистем: etalon/tech/<экосистема>.jsonl, строки по id."""
    groups = {}
    for c in cards:
        groups.setdefault(c["ecosystem"], []).append(c)
    for old in glob.glob(os.path.join(folder, "*.jsonl")):
        if os.path.basename(old)[:-6] not in groups:
            os.remove(old)
    for eco, group in groups.items():
        with open(os.path.join(folder, eco + ".jsonl"), "w", encoding="utf-8") as handle:
            for c in sorted(group, key=lambda c: c["id"]):
                handle.write(json.dumps(c, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")


# --- сеть ---------------------------------------------------------------

def http(url, tries=3):
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json"})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            if error.code in (404, 410) or attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt == tries - 1:
                raise
        time.sleep(2 * (attempt + 1))


def get_json(url):
    return json.loads(http(url))


def plain(value):
    """Заголовок YAML → JSON: даты строками."""
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()[:10]
    return value


def fetch_endoflife(source):
    import yaml  # только для сборки: тесты и поиск обходятся без него
    folder = os.path.join(CACHE, "endoflife.date")
    if os.path.isdir(os.path.join(folder, ".git")):
        subprocess.run(["git", "-C", folder, "pull", "-q", "--depth", "1"], check=True)
    else:
        os.makedirs(CACHE, exist_ok=True)
        subprocess.run(["git", "clone", "-q", "--depth", "1", source["repo"], folder], check=True)
    products = {}
    for path in sorted(glob.glob(os.path.join(folder, "products", "*.md"))):
        with open(path, encoding="utf-8") as handle:
            m = re.match(r"---\s*\n(.*?)\n---", handle.read(), re.S)
        if m:
            head = yaml.safe_load(m.group(1)) or {}
            products[os.path.basename(path)[:-3]] = plain({k: head.get(k) for k in
                                                           ("title", "category", "tags", "identifiers", "releases", "releasePolicyLink")})
    return {"products": products}


def fetch_hex(source):
    out = []
    for page in range(1, source.get("pages", 10) + 1):
        batch = get_json("https://hex.pm/api/packages?sort=downloads&page=%d" % page)
        for p in batch:
            p.pop("configs", None)
            p["releases"] = (p.get("releases") or [])[:5]
        out += batch
        time.sleep(0.5)
    return {"packages": out}


def fetch_crates(source):
    out, url = [], "https://crates.io/api/v1/crates?sort=downloads&per_page=100"
    for _ in range(source.get("pages", 20)):
        data = get_json(url)
        out += [{k: c.get(k) for k in ("name", "description", "max_stable_version", "default_version", "max_version",
                                        "updated_at", "recent_downloads", "repository")} for c in data["crates"]]
        if not data["meta"].get("next_page"):
            break
        url = "https://crates.io/api/v1/crates" + data["meta"]["next_page"]
        time.sleep(1)  # crates.io просит не чаще запроса в секунду
    for k in out:  # дата выпуска версии есть только в ответе о самом крейте: по запросу в секунду на крейт
        version = k.get("max_stable_version") or k.get("default_version") or k.get("max_version")
        try:
            k["released"] = crate_released(get_json("https://crates.io/api/v1/crates/" + k["name"]), version)
        except (OSError, ValueError):
            k["released"] = None  # не узнали — у карточки не будет даты, а не чужая
        time.sleep(1)
    return {"crates": out}


def pypi_project(name):
    try:
        data = get_json("https://pypi.org/pypi/%s/json" % urllib.parse.quote(name))
    except urllib.error.HTTPError:
        return None
    info = {k: data["info"].get(k) for k in ("name", "summary", "version", "license", "license_expression",
                                             "project_urls", "classifiers")}
    uploaded = min((u.get("upload_time_iso_8601") or "" for u in data.get("urls") or []), default=None)
    return {"info": info, "uploaded": uploaded}


def fetch_pypi(source):
    top = get_json(source["list"])["rows"][:source.get("top", 1500)]
    with concurrent.futures.ThreadPoolExecutor(12) as pool:
        projects = list(pool.map(pypi_project, [r["project"] for r in top]))
    out = []
    for row, p in zip(top, projects):
        if p:
            p["downloads"] = row["download_count"]
            out.append(p)
    return {"projects": out}


def fetch_npm(source):
    out, floor = [], source.get("min_weekly", 0)  # порог один — min_weekly в sources.json, им же режет npm_cards
    for query in source["queries"]:
        for start in range(0, source.get("depth", 250), 250):
            url = "https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode(
                {"text": query, "size": 250, "from": start})
            objects = get_json(url).get("objects") or []
            out += [o for o in objects if ((o.get("downloads") or {}).get("weekly") or 0) >= floor]
            time.sleep(0.3)
    return {"objects": out}


def go_proxy(path, get):
    """Ответ proxy.golang.org или None, если такого модуля нет (404, 410). Сбой сети — исключение."""
    try:
        return get("https://proxy.golang.org/" + path)
    except urllib.error.HTTPError as error:
        if error.code in (404, 410):
            return None
        raise


def go_latest_info(module, get=None):
    """Последняя версия модуля Go: {Version, Time} и Module, если она живёт по пути /vN.

    <модуль>/@latest не видит мажоров от v2: у модуля, перешедшего на /vN, он отдаёт последний выпуск
    до перехода (pgx → v3.6.2+incompatible при живом /v5, chi → v1.5.5 при живом /v5). Поэтому после
    @latest идём по /vN/@latest вверх от старшего мажора из @v/list, пока GO_MAJOR_GAP подряд не окажутся
    пустыми; берём старший мажор со стабильным выпуском. Нет такого — ответ @latest как есть. None —
    proxy модуля не знает. Сбой сети — исключение: версию узнать нельзя, и писать её нельзя."""
    get = get or http
    base = go_escape(module)
    raw = go_proxy(base + "/@latest", get)
    info = json.loads(raw) if raw else None
    listed = go_proxy(base + "/@v/list", get) or b""
    majors = [int(m) for m in re.findall(r"^v(\d+)\.", listed.decode("utf-8", errors="replace"), re.M)]
    if info and re.match(r"v(\d+)\.", info.get("Version") or ""):
        majors.append(int(re.match(r"v(\d+)\.", info["Version"]).group(1)))
    major, misses, best = max([2] + majors), 0, None
    while misses < GO_MAJOR_GAP:
        raw = go_proxy("%s/v%d/@latest" % (base, major), get)
        if raw is None:
            misses += 1
        else:
            misses, found = 0, json.loads(raw)
            if re.match(r"v\d+\.\d+\.\d+$", found.get("Version") or ""):  # не пред- и не псевдоверсия
                best = dict(found, Module="%s/v%d" % (module, major))
        major += 1
    if best:
        return best
    return info if info and info.get("Version") else None


def go_latest(module):
    """(модуль, версия или None) для сборки: сбой сети — версии нет, сборка идёт дальше."""
    try:
        return module, go_latest_info(module)
    except (OSError, ValueError):
        return module, None


def fetch_awesome(source):
    entries = awesome_entries(http(source["url"]).decode("utf-8", errors="replace"))
    raw = {"entries": entries}
    if source.get("go"):
        modules = sorted({go_module(e[2]) for e in entries} - {""})
        with concurrent.futures.ThreadPoolExecutor(12) as pool:
            raw["latest"] = {m: info for m, info in pool.map(go_latest, modules) if info}
    return raw


FETCH = {"endoflife": fetch_endoflife, "hex": fetch_hex, "crates": fetch_crates, "pypi": fetch_pypi,
         "npm": fetch_npm, "awesome": fetch_awesome}


def raw_path(source):
    return os.path.join(CACHE, "raw", source["name"] + ".json")


def raw_of(source, refetch, offline=False):
    """Сырые данные источника: из кэша или из сети. offline — только кэш, сеть не трогается."""
    path = raw_path(source)
    if not refetch and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    if offline:
        raise SystemExit("--offline: в кэше нет источника %s (%s). Сначала сборка с сетью: build" % (source["name"], path))
    started = time.time()
    raw = FETCH[source["type"]](source)
    raw["fetched"] = today()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(raw, handle, ensure_ascii=False)
    print("%-16s скачано за %d с" % (source["name"], time.time() - started))
    return raw


def cards_from(config, raws):
    """Все карточки из сырых данных источников: сначала реестры, потом связи и awesome-списки."""
    cards, lists = [], []
    for source in config["sources"]:
        raw = raws[source["name"]]
        kind = source["type"]
        if kind == "endoflife":
            cards += eol_cards(raw["products"])
        elif kind == "hex":
            cards += hex_cards(raw["packages"])
        elif kind == "crates":
            cards += crate_cards(raw["crates"])
        elif kind == "pypi":
            cards += pypi_cards(raw["projects"])
        elif kind == "npm":
            cards += npm_cards(raw["objects"], source.get("min_weekly", 0))
        elif kind == "awesome" and source.get("go"):
            cards += go_cards(source["url"], raw["entries"], raw.get("latest") or {})
        elif kind == "awesome":
            lists.append({"url": source["url"], "lang": source["lang"], "entries": raw["entries"]})
    cards = link(unique(cards), lists)
    for c in cards:
        flag_prerelease(c["latest"])
    return cards


def build(only=None, offline=False):
    with open(SOURCES, encoding="utf-8") as handle:
        config = json.load(handle)
    names = {s["name"] for s in config["sources"]}
    unknown = set(only or []) - names
    if unknown:
        raise SystemExit("нет таких источников: " + ", ".join(sorted(unknown)))
    if offline:  # без сети: чего нет в кэше — называем сразу всё и выходим, не скачивая
        missing = [s["name"] for s in config["sources"] if not os.path.exists(raw_path(s))]
        if missing:
            raise SystemExit("--offline: в кэше %s нет источников: %s. Сначала сборка с сетью: "
                             "build или build --only %s" % (os.path.join(CACHE, "raw"), ", ".join(missing), ",".join(missing)))
    raws = {s["name"]: raw_of(s, not offline and (only is None or s["name"] in only), offline) for s in config["sources"]}
    cards = cards_from(config, raws)
    lost = carry(cards, load(), today())
    save(cards)
    print(stats(cards))
    if lost:
        print("! отметки разведчика без карточки (источник её больше не даёт): " + ", ".join(lost))
    return cards


def registry_latest(c):
    """latest карточки (и support у endoflife) прямо из её реестра. Сеть."""
    name, eco = c["name"], c["ecosystem"]
    if eco == "npm":
        p = get_json("https://registry.npmjs.org/%s" % urllib.parse.quote(name, safe="@"))
        version = (p.get("dist-tags") or {}).get("latest")
        return {"version": version, "date": day((p.get("time") or {}).get(version))}, None
    if eco == "pypi":
        p = pypi_project(name)
        if not p:
            raise RegistryError("PyPI не знает проекта %s" % name)
        return {"version": p["info"]["version"], "date": day(p["uploaded"])}, None
    if eco == "cargo":
        data = get_json("https://crates.io/api/v1/crates/" + name)
        k = data["crate"]
        version = k.get("max_stable_version") or k.get("max_version")
        return {"version": version, "date": crate_released(data, version)}, None
    if eco == "hex":
        p = get_json("https://hex.pm/api/packages/" + name)
        version = p.get("latest_stable_version") or p.get("latest_version")
        return {"version": version, "date": next((day(r.get("inserted_at")) for r in p.get("releases") or []
                                                  if r.get("version") == version), None)}, None
    if eco == "go":
        return go_version(go_latest_info(c["id"][3:])), None
    try:
        import yaml
    except ImportError:
        raise RegistryError("для endoflife.date нужен PyYAML: pip install pyyaml") from None
    text = http("https://raw.githubusercontent.com/endoflife-date/endoflife.date/master/products/%s.md"
                % c["id"][4:]).decode("utf-8")
    head = re.match(r"---\s*\n(.*?)\n---", text, re.S)
    if not head:
        raise RegistryError("страница продукта без заголовка")
    fresh = eol_cards({c["id"][4:]: plain(yaml.safe_load(head.group(1)) or {})})[0]
    return fresh["latest"], fresh["support"]


def refresh_card(c):
    """Перечитать версию одной карточки из её реестра. Возвращает, что изменилось.
    ValueError — у карточки нет реестра; RegistryError — реестр не ответил, карточка не тронута."""
    if c["ecosystem"] not in ("npm", "pypi", "cargo", "hex", "go", "endoflife"):
        raise ValueError("у карточки %s нет реестра: проверяет только разведчик" % c["id"])
    try:
        latest, support = registry_latest(c)
    except RegistryError:
        raise
    except Exception as error:  # сеть (URLError, 404, таймаут) и ответ не той формы (JSON, YAML, нет поля)
        raise RegistryError("%s: %s" % (type(error).__name__, error)) from None
    if not latest or not latest.get("version"):
        raise RegistryError("в ответе нет версии")
    before = c.get("latest")
    c["latest"], c["collected"] = flag_prerelease(latest), today()
    if support is not None:
        c["support"] = support
    return before, latest


# --- команды ------------------------------------------------------------

def options(rest, names):
    opts, words, i = {}, [], 0
    while i < len(rest):
        if rest[i] in names and i + 1 < len(rest):
            opts.setdefault(rest[i].lstrip("-"), []).append(rest[i + 1])
            i += 2
        else:
            words.append(rest[i])
            i += 1
    return opts, words


def line(c, now=None):
    version = (c.get("latest") or {}).get("version") or "?"
    eol = ""
    cycles = (c.get("support") or {}).get("cycles") or []
    if cycles and isinstance(cycles[0].get("eol"), str):
        eol = " до " + cycles[0]["eol"]
    return "%-40s %-9s %-24s %-13s %s" % (c["id"][:40], c["kind"], (version[:16] + eol)[:24], status(c, now),
                                          (c.get("description") or "")[:80])


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    command, rest = argv[0], argv[1:]
    if command == "build":
        opts, _ = options(rest, ("--only",))
        only = [n for v in opts.get("only", []) for n in v.split(",") if n] or None
        build(only, offline="--offline" in rest)
        return 0
    cards = load()
    if command == "stats":
        print(stats(cards))
        return 0
    if command == "find":
        opts, words = options(rest, ("--kind", "--eco", "--lang", "--status", "-n"))
        one = {k: v[-1] for k, v in opts.items()}
        if not re.fullmatch(r"[1-9]\d*", one.get("n", "20")):
            print("-n ждёт число карточек больше нуля, а не «%s»: find <слова> -n 20" % one["n"])
            return 2
        found, notes = search(cards, " ".join(words), one.get("kind"), one.get("eco"), one.get("lang"),
                              one.get("status"), int(one["n"]) if "n" in one else 20)
        for c in found:
            print(line(c))
        for note in notes:
            print("! " + note)
        return 0
    if command in ("show", "refresh", "mark") and rest:
        hit = [c for c in cards if c["id"] == rest[0]]
        if not hit:
            print("нет карточки %s — закажи разведчика, он её заведёт" % rest[0])
            return 1
        c = hit[0]
        if command == "show":
            print(json.dumps(dict(c, status=status(c)), ensure_ascii=False, indent=2))
            return 0
        if command == "refresh":
            try:
                before, after = refresh_card(c)
            except ValueError as error:
                print(error)
                return 1
            except RegistryError as error:
                print("реестр не ответил, карточка %s не тронута: %s" % (c["id"], error))
                return 1
            save(cards)
            print("%s: %s → %s; %s" % (c["id"], (before or {}).get("version"), after.get("version"), status(c)))
            if status(c) != CHECKED:
                print("! версия из реестра — ещё не проверка: разведчик сверяет и ставит mark")
            return 0
        opts, _ = options(rest[1:], ("--by", "--source", "--note", "--date"))
        try:
            mark(cards, c["id"], (opts.get("by") or [""])[-1], opts.get("source"),
                 (opts.get("note") or [""])[-1], (opts.get("date") or [None])[-1])
        except ValueError as error:
            print("отметка не поставлена: %s" % error)
            return 1
        save(cards)
        print(line(c))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
