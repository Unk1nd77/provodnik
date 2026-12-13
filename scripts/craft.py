#!/usr/bin/env python3
"""Книга крафта: как собирать модуль на этой технологии. Инструкция, а не память модели.

  craft.py list                         # все записи книги: вид, когда применяется, свежесть
  craft.py match <проект>               # какие записи нужны этому проекту и взяты ли
  craft.py take  <проект> <id>          # взять запись в проект: печатает её целиком и отмечает в route/craft.json
  craft.py check <проект>               # проверки машиной из взятых записей + что нужно, но не взято
  craft.py show  <id>                   # запись целиком (без отметки в проекте)

Запись — craft/<id>.md: заголовок между строками `---` (id, вид, применяется, проверено,
статус, источники, проверки) и разделы. Раздел «Коротко» показывают ворота, когда агент
начинает писать код без взятой записи: так инструкция попадает к нему в руки, а не
«должна была быть прочитана».

Отступить от записи можно только письменно: строка в route/craft-deviations.md —
«<id>: что делаем иначе — почему — чьё слово». Строка вида «<id>: не применяем …» снимает
требование взять запись целиком.
"""
import datetime
import fnmatch
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import manifests  # noqa: E402
import rules  # noqa: E402

BOOK = os.path.join(ROOT, "craft")
TAKEN = os.path.join("route", "craft.json")
DEVIATIONS = os.path.join("route", "craft-deviations.md")
STALE_DAYS = 90
SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "target", "dist", "build", "__pycache__", ".claude", "route"}


# ---------- записи книги ----------

def parse(path):
    text = rules.read(path)
    match = re.match(r"---\n(.*?)\n---\n(.*)", text, re.S)
    if not match:
        return None
    head = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            head[key.strip()] = value.strip()
    body = match.group(2)
    short = re.search(r"^## Коротко\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    rule = {"ext": [], "files": [], "deps": [], "code": []}
    for part in head.get("применяется", "").split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            if key.strip() in rule:
                sep = "|" if key.strip() == "code" else ","
                rule[key.strip()] = [v.strip() for v in value.split(sep) if v.strip()]
    return {"id": head.get("id") or os.path.splitext(os.path.basename(path))[0],
            "kind": head.get("вид", ""), "checked": head.get("проверено", ""),
            "status": head.get("статус", ""), "sources": head.get("источники", "").split(),
            "checks": [c.strip() for c in head.get("проверки", "").split("||") if c.strip()],
            "covers": [c.strip() for c in head.get("покрывает", "").split(",") if c.strip()],
            "rule": rule, "short": (short.group(1).strip() if short else ""), "text": text, "path": path}


def book():
    out = {}
    if os.path.isdir(BOOK):
        for name in sorted(os.listdir(BOOK)):
            if name.endswith(".md") and name != "README.md":
                entry = parse(os.path.join(BOOK, name))
                if entry:
                    out[entry["id"]] = entry
    return out


def stale(entry):
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(entry["checked"])).days
    except ValueError:
        return True
    return age > STALE_DAYS


# ---------- что нужно файлу и проекту ----------

PROSE = (".md", ".markdown", ".txt", ".rst")  # текст о технологии — не код: code= к нему не применяется
SCAN_DOT_DIRS = {".github"}  # папки на точку, где лежит то, к чему относятся записи


def applies_to_file(entry, rel, content=""):
    """Маска с «/» в files= сравнивается с путём от корня проекта, без «/» — с именем файла."""
    rule = entry["rule"]
    rel = rel.replace(os.sep, "/")
    if any(rel.endswith(ext) for ext in rule["ext"]):
        return True
    for pattern in rule["files"]:
        if fnmatch.fnmatch(rel if "/" in pattern else os.path.basename(rel), pattern):
            return True
    if not content or rel.lower().endswith(PROSE):
        return False
    return any(re.search(pattern, content) for pattern in rule["code"])


def project_files(project, limit=3000):
    seen = 0
    for folder, dirs, names in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and (not d.startswith(".") or d in SCAN_DOT_DIRS)]
        for name in names:
            seen += 1
            if seen > limit:
                return
            yield os.path.relpath(os.path.join(folder, name), project)


def needed(project, entries=None):
    """Записи, которые нужны проекту: по файлам, зависимостям и коду."""
    entries = book() if entries is None else entries
    deps = {f"{d['eco']}:{d['name']}" for d in manifests.project_deps(project)}
    files = list(project_files(project))
    out = []
    for entry in entries.values():
        rule = entry["rule"]
        hit = any(dep in deps for dep in rule["deps"])
        hit = hit or any(applies_to_file(entry, rel) for rel in files)
        if not hit and rule["code"]:
            for rel in files:
                if rel.endswith((".py", ".ts", ".js", ".rs", ".go")):
                    if applies_to_file(entry, rel, rules.read(os.path.join(project, rel))[:20000]):
                        hit = True
                        break
        if hit:
            out.append(entry["id"])
    return out


def taken(project):
    try:
        with open(os.path.join(project, TAKEN)) as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def waived(project):
    """Записи, от которых отказались целиком строкой «<id>: не применяем …»."""
    out = set()
    for line in rules.read(os.path.join(project, DEVIATIONS)).splitlines():
        match = re.match(r"\s*[-*]?\s*`?([\w-]+)`?\s*:\s*не применяем", line, re.I)
        if match:
            out.add(match.group(1))
    return out


def missing_for_file(project, rel, content):
    """Для ворот: какие записи нужны этому файлу, но не взяты и не сняты."""
    have = set(taken(project)) | waived(project)
    return [e for e in book().values() if e["id"] not in have and applies_to_file(e, rel, content)]


# ---------- команды ----------

def cmd_list():
    entries = book()
    if not entries:
        print(f"Книга пуста: {BOOK}")
        return 0
    for e in entries.values():
        when = "; ".join(f"{k}={','.join(v)}" for k, v in e["rule"].items() if v)
        print(f"{e['id']:22} {e['kind']:8} проверено {e['checked'] or '?'}"
              + (" — СТАРАЯ, перепроверить" if stale(e) else "") + f"  [{e['status']}]\n{'':31}{when}")
    return 0


def cmd_match(project):
    have, off = taken(project), waived(project)
    need = needed(project)
    if not need:
        print("Книге нечего предложить этому проекту: записей под его технологии нет.")
        return 0
    for rid in need:
        mark = "взята " + have[rid]["date"] if rid in have else ("снята в отступлениях" if rid in off else "НЕ ВЗЯТА")
        print(f"{rid:22} {mark}")
    print(f"\nВзять: python3 {os.path.join(HERE, 'craft.py')} take {project} <id>")
    return 0


def cmd_take(project, rid):
    entries = book()
    if rid not in entries:
        raise ValueError(f"в книге нет записи «{rid}». Есть: {', '.join(entries) or 'ничего'}")
    entry = entries[rid]
    data = taken(project)
    data[rid] = {"date": datetime.date.today().isoformat(), "checked": entry["checked"]}
    path = os.path.join(project, TAKEN)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    print(entry["text"])
    print(f"\n— Запись «{rid}» взята в проект ({TAKEN})." + (" Она старше 90 дней: сверь с источниками." if stale(entry) else "")
          + f"\nДелай по ней. Отступление — строка в {DEVIATIONS}: «{rid}: что иначе — почему — чьё слово».")
    return 0


def cmd_check(project):
    entries, have, off = book(), taken(project), waived(project)
    bad = 0
    for rid in needed(project, entries):
        if rid not in have and rid not in off:
            print(f"✗ {rid}: нужна проекту, но не взята — craft.py take {project} {rid}")
            bad += 1
    for rid in have:
        entry = entries.get(rid)
        if not entry:
            print(f"? {rid}: взята, но в книге её больше нет")
            continue
        for command in entry["checks"]:
            try:
                out = subprocess.run(command, shell=True, cwd=project, capture_output=True, text=True, timeout=300)
                ok, tail = out.returncode == 0, (out.stdout + out.stderr).strip().splitlines()[-3:]
            except subprocess.TimeoutExpired:
                ok, tail = False, ["не уложилось в 5 минут"]
            print(("✓" if ok else "✗") + f" {rid}: {command}" + ("" if ok else "\n    " + "\n    ".join(tail)))
            bad += 0 if ok else 1
    notes = [l for l in rules.read(os.path.join(project, DEVIATIONS)).splitlines() if l.strip().startswith(("-", "*"))]
    if notes:
        print("\nОтступления (их сверяет ревьюер):\n" + "\n".join(notes))
    print("\nСобрано по книге." if not bad else f"\nНе по книге: {bad}. Чини сборку или запиши отступление со словом человека.")
    return 1 if bad else 0


def main():
    args = sys.argv[1:]
    try:
        if args[:1] == ["list"]:
            return cmd_list()
        if len(args) == 2 and args[0] == "show":
            entries = book()
            if args[1] not in entries:
                raise ValueError(f"в книге нет записи «{args[1]}»")
            print(entries[args[1]]["text"])
            return 0
        if len(args) >= 2 and args[0] in ("match", "take", "check"):
            project = os.path.realpath(os.path.expanduser(args[1]))
            if rules.route_info(project) is None:
                raise ValueError(f"в {project} нет ROUTE.md")
            if args[0] == "match":
                return cmd_match(project)
            if args[0] == "check":
                return cmd_check(project)
            if len(args) == 3:
                return cmd_take(project, args[2])
    except ValueError as error:
        print(f"Не сделано: {error}")
        return 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
