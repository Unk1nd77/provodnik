#!/usr/bin/env python3
"""Проверка свежести: что про пакет говорит сеть сегодня, а не память модели.

  fresh.py pypi:fastapi npm:astro cargo:tokio     # отдельные пакеты
  fresh.py --project <папка>                       # все зависимости из манифестов проекта
  добавить --json — выдача для программы

Откуда данные: реестры PyPI, npm и crates.io (версия и дата выпуска, пометка
«устарел»), база уязвимостей OSV, GitHub (архив, последняя правка — если стоит `gh`),
и эталон стека оболочки (etalon/stack.json: чем эту работу делают сегодня).

Ничего не пишет на диск. Ключей и входа не требует. Имён пакетов наружу, кроме
этих четырёх открытых справочников, не отправляет.
"""
import concurrent.futures
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import etalon  # noqa: E402
import manifests  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TODAY = datetime.date.today()
OLD_MONTHS, DEAD_MONTHS = 12, 24
OSV_NAMES = {"pypi": "PyPI", "npm": "npm", "cargo": "crates.io"}


def fetch(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={
        "User-Agent": "provodnik-fresh", "Accept": "application/json",
        "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310 (адреса заданы в коде)
        return json.loads(response.read().decode("utf-8", "ignore"))


def months_since(stamp):
    if not stamp:
        return None
    try:
        day = datetime.date.fromisoformat(stamp[:10])
    except ValueError:
        return None
    return (TODAY.year - day.year) * 12 + TODAY.month - day.month


def major(version):
    match = re.match(r"\D*(\d+)", version or "")
    return int(match.group(1)) if match else None


def from_pypi(name):
    data = fetch(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
    info, releases = data.get("info") or {}, data.get("releases") or {}
    latest = info.get("version") or ""
    stamps = lambda files: [f.get("upload_time_iso_8601") or "" for f in files or []]  # noqa: E731
    all_stamps = sorted(s for files in releases.values() for s in stamps(files) if s)
    urls = info.get("project_urls") or {}
    note = ""
    if any("Inactive" in c for c in info.get("classifiers") or []):
        note = "автор пометил: развитие остановлено"
    if all(f.get("yanked") for f in releases.get(latest) or [{}]) and releases.get(latest):
        note = "последняя версия отозвана автором"
    return {"latest": latest, "released": max(stamps(releases.get(latest)) or [""])[:10],
            "first": (all_stamps[0][:10] if all_stamps else ""), "note": note,
            "repo": next((u for u in urls.values() if "github.com" in (u or "")), "")}


def from_npm(name):
    data = fetch("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@"))
    latest = (data.get("dist-tags") or {}).get("latest") or ""
    times = data.get("time") or {}
    version = (data.get("versions") or {}).get(latest) or {}
    repo = data.get("repository") or {}
    repo = repo.get("url", "") if isinstance(repo, dict) else str(repo)
    note = ("автор пометил устаревшим: " + str(version["deprecated"])[:120]
            if version.get("deprecated") else "")
    return {"latest": latest, "released": (times.get(latest) or "")[:10],
            "first": (times.get("created") or "")[:10], "note": note, "repo": repo}


def from_cargo(name):
    crate = fetch(f"https://crates.io/api/v1/crates/{urllib.parse.quote(name)}").get("crate") or {}
    return {"latest": crate.get("max_stable_version") or crate.get("max_version") or "",
            "released": (crate.get("updated_at") or "")[:10],
            "first": (crate.get("created_at") or "")[:10], "note": "",
            "repo": crate.get("repository") or ""}


SOURCES = {"pypi": from_pypi, "npm": from_npm, "cargo": from_cargo}


def github(repo_url):
    """Архив и дата последней правки. Только если стоит gh: без него GitHub быстро отказывает."""
    match = re.search(r"github\.com[/:]([\w.-]+)/([\w.-]+?)(?:\.git)?(?:[/#?]|$)", repo_url or "")
    if not match:
        return {}
    try:
        out = subprocess.run(["gh", "api", f"repos/{match.group(1)}/{match.group(2)}",
                              "--jq", "{archived, pushed_at, stargazers_count}"],
                             capture_output=True, text=True, timeout=15)
        return json.loads(out.stdout) if out.returncode == 0 else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def vulnerabilities(eco, name, version):
    if not version or eco not in OSV_NAMES:
        return None
    try:
        found = fetch("https://api.osv.dev/v1/query", {
            "package": {"name": name, "ecosystem": OSV_NAMES[eco]}, "version": version})
    except (OSError, ValueError):
        return None
    return [v.get("id", "") for v in found.get("vulns") or []]


def load_etalon():
    try:
        with open(os.path.join(ROOT, "etalon", "stack.json")) as handle:
            return json.load(handle).get("rows") or []
    except (OSError, ValueError):
        return []


def in_etalon(eco, name, rows):
    key = f"{eco}:{name}"
    for row in rows:  # now/was бывают фразой: ищем слово, а не подстроку
        if etalon.mentions(row.get("was"), key):
            return "was", row
        if etalon.mentions(row.get("now"), key):
            return "now", row
    return None, None


def inspect(dep, rows):
    eco, name, declared = dep["eco"], dep["name"], dep.get("version") or ""
    result = {"eco": eco, "name": name, "declared": declared, "flags": [], "where": dep.get("file", "")}
    try:
        result.update(SOURCES[eco](name))
    except urllib.error.HTTPError as error:
        error.close()  # ответ с ошибкой держит открытое соединение
        result["flags"].append("НЕ НАЙДЕН в реестре" if error.code == 404 else f"реестр ответил {error.code}")
        return result
    except (OSError, ValueError, KeyError) as error:
        result["flags"].append(f"не проверено: {type(error).__name__}")
        return result

    age = months_since(result["released"])
    result["months"] = age
    hub = github(result.get("repo"))
    if hub:
        result["archived"] = bool(hub.get("archived"))
        result["pushed"] = (hub.get("pushed_at") or "")[:10]
        result["stars"] = hub.get("stargazers_count")
    pushed_age = months_since(result.get("pushed"))
    if result.get("archived"):
        result["flags"].append("ЗАБРОШЕН: репозиторий в архиве")
    elif result["note"]:
        result["flags"].append("ЗАБРОШЕН: " + result["note"])
    elif age is not None and age >= DEAD_MONTHS:
        tail = (f", последняя правка кода {pushed_age} мес. назад" if pushed_age is not None else "")
        result["flags"].append(f"ЗАБРОШЕН?: выпусков нет {age} мес.{tail}")
    elif age is not None and age >= OLD_MONTHS:
        result["flags"].append(f"давно без выпусков: {age} мес.")

    vulns = vulnerabilities(eco, name, declared)
    result["vulns"] = vulns
    if vulns:
        result["flags"].append(f"УЯЗВИМ в объявленной версии {declared}: {len(vulns)} "
                               f"({', '.join(vulns[:3])}) — сверь с тем, что стоит на деле")
    if major(declared) is not None and major(result["latest"]) is not None \
            and major(result["latest"]) - major(declared) >= 1 and major(declared) > 0:
        result["flags"].append(f"отстаёт: у нас {declared}, вышла {result['latest']}")

    kind, row = in_etalon(eco, name, rows)
    if kind == "was":
        result["flags"].append("ЗАМЕНЁН по эталону: для работы «" + row["job"] + "» сегодня берут "
                               + ", ".join(row["now"]) + f" (проверено {row['checked']})")
    elif kind == "now":
        result["etalon"] = f"нынешний стандарт для «{row['job']}» (проверено {row['checked']})"
    return result


def main():
    args = sys.argv[1:]
    if {"--help", "-h"} & set(args):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    deps = []
    if args[:1] == ["--project"] and len(args) > 1:
        root = os.path.realpath(os.path.expanduser(args[1]))
        if not os.path.isdir(root):
            print(f"папки нет: {args[1]}")
            return 1
        deps = manifests.project_deps(root)
    else:
        for arg in args:
            eco, _, rest = arg.partition(":")
            name, _, version = rest.partition("==")
            if eco in SOURCES and name:
                deps.append({"eco": eco, "name": manifests.norm(eco, name), "version": version})
    if not deps:
        print(__doc__)
        return 1

    rows = load_etalon()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda d: inspect(d, rows), deps))
    if as_json:
        print(json.dumps(results, ensure_ascii=False, indent=1))
        return 0

    print(f"Проверка свежести на {TODAY.isoformat()} — пакетов: {len(results)}\n")
    for r in sorted(results, key=lambda r: (not r["flags"], r["eco"], r["name"])):
        hard = ("ЗАБРОШЕН", "УЯЗВИМ", "ЗАМЕНЁН", "НЕ НАЙДЕН")
        mark = "!!" if any(f.startswith(hard) for f in r["flags"]) else (" !" if r["flags"] else "ок")
        line = f"[{mark}] {r['eco']}:{r['name']}"
        if r.get("latest"):
            line += f" — последняя {r['latest']} от {r.get('released') or '?'}"
            if r.get("declared"):
                line += f", у нас от {r['declared']}"
        print(line)
        for flag in r["flags"]:
            print(f"       {flag}")
        if r.get("etalon"):
            print(f"       {r['etalon']}")
    flagged = sum(1 for r in results if r["flags"])
    print(f"\nС замечаниями: {flagged} из {len(results)}. Отсутствие замечаний не значит, что выбор"
          " хорош для задачи: скрипт видит возраст и уязвимости, а не пригодность.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
