#!/usr/bin/env python3
"""Реестр Проводника: кто есть в ядре и на складе, и наём в бригаду проекта.

  registry.py build                      собрать registry.json из карточек
  registry.py check                      проверить карточки и файлы (ничего не меняет)
  registry.py list [--stage S] [--kind agent|skill] [--layer core|shelf]
  registry.py show <имя>                 карточка целиком
  registry.py hire <имя> --project <папка>   нанять со склада в проект
  registry.py fire <имя> --project <папка>   убрать из проекта
  registry.py brigade --project <папка>      кто нанят в проект
  registry.py brief <имя>                текст роли для задания агенту общего назначения

Карточка (card.json рядом с файлом, для ядра — registry/core/<имя>.json)
хранит то, что написано руками: роль, когда нанимать и когда нет, что нужно,
что возвращает. Инструменты, модель, интернет и право записи берутся из самого
файла агента — один источник, а не две копии.

Наём копирует файл со склада в `<проект>/.claude/agents/` или
`<проект>/.claude/skills/` и ведёт список в `<проект>/.claude/provodnik-brigade.json`.
Ничего вне папки проекта не меняется.
"""
import datetime
import glob
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ("name", "kind", "layer", "role", "stages", "does", "hire_when",
            "not_when", "needs", "returns", "status", "source", "path")
STAGES = ("исследование", "требования", "устройство", "план", "код", "вид",
          "проверка-руками", "ревью", "безопасность", "выкладка", "продвижение")
COST = {"haiku": "дёшево", "sonnet": "средне", "opus": "дорого"}
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")


def frontmatter(path):
    try:
        with open(path, errors="ignore") as handle:
            text = handle.read()
    except OSError:
        return None
    match = re.match(r"---\n(.*?)\n---", text, re.S)
    fields = {}
    for line in (match.group(1) if match else "").splitlines():
        key, sep, value = line.partition(":")
        if sep and re.match(r"^[A-Za-z_-]+$", key):
            fields[key.strip()] = value.strip()
    return fields


def cards():
    paths = sorted(glob.glob(os.path.join(ROOT, "registry", "core", "*.json")) +
                   glob.glob(os.path.join(ROOT, "shelf", "*", "*", "card.json")))
    out = []
    for path in paths:
        with open(path) as handle:
            card = json.load(handle)
        card["_card"] = os.path.relpath(path, ROOT)
        out.append(card)
    return out


def enrich(card):
    """Дописать то, что берётся из файла агента, а не из карточки."""
    card = {k: v for k, v in card.items() if not k.startswith("_")}
    if card.get("kind") == "agent":
        meta = frontmatter(os.path.join(ROOT, card.get("path", ""))) or {}
        tools = [t.strip() for t in meta.get("tools", "").strip("[]").split(",") if t.strip()]
        card["tools"] = tools
        card["internet"] = any(t in ("WebSearch", "WebFetch") for t in tools)
        card["writes"] = any(t in ("Write", "Edit", "NotebookEdit") for t in tools)
        card["model"] = meta.get("model", "наследует")
        card["cost"] = COST.get(card["model"], "как у главного агента")
    return card


def problems():
    found, names = [], set()
    for card in cards():
        where = card["_card"]
        for key in REQUIRED:
            if not card.get(key):
                found.append(f"{where}: нет поля «{key}»")
        name = card.get("name", "")
        if not NAME.match(name):
            found.append(f"{where}: недопустимое имя «{name}»")
        if name in names:
            found.append(f"{where}: имя «{name}» повторяется")
        names.add(name)
        if card.get("kind") not in ("agent", "skill"):
            found.append(f"{where}: kind должен быть agent или skill")
        if card.get("layer") not in ("core", "shelf"):
            found.append(f"{where}: layer должен быть core или shelf")
        for stage in card.get("stages") or []:
            if stage not in STAGES:
                found.append(f"{where}: неизвестный этап «{stage}»")
        path = os.path.join(ROOT, card.get("path", ""))
        if not os.path.isfile(path):
            found.append(f"{where}: нет файла {card.get('path')}")
        elif card.get("kind") == "agent":
            meta = frontmatter(path) or {}
            if meta.get("name") != name:
                found.append(f"{where}: в файле агента имя «{meta.get('name')}», в карточке «{name}»")
            if not meta.get("tools"):
                found.append(f"{where}: у агента не указаны инструменты")
    core_files = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(ROOT, "agents", "*.md"))}
    core_cards = {c["name"] for c in cards() if c.get("layer") == "core"}
    for name in sorted(core_files - core_cards):
        found.append(f"agents/{name}.md: агент ядра без карточки")
    return found


def project_arg():
    if "--project" not in sys.argv:
        sys.exit("Нужна папка проекта: --project <папка>")
    project = os.path.realpath(os.path.expanduser(sys.argv[sys.argv.index("--project") + 1]))
    if not os.path.isdir(project):
        sys.exit(f"Нет папки {project}")
    return project


def brigade_file(project):
    return os.path.join(project, ".claude", "provodnik-brigade.json")


def load_brigade(project):
    try:
        with open(brigade_file(project)) as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return []


def save_brigade(project, rows):
    os.makedirs(os.path.dirname(brigade_file(project)), exist_ok=True)
    with open(brigade_file(project), "w") as handle:
        json.dump(rows, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def target_of(card, project):
    kind = "agents" if card["kind"] == "agent" else "skills"
    base = os.path.join(project, ".claude", kind)
    return os.path.join(base, card["name"] + ".md") if card["kind"] == "agent" \
        else os.path.join(base, card["name"])


def find(name):
    for card in cards():
        if card.get("name") == name:
            return card
    sys.exit(f"В реестре нет «{name}». Список: registry.py list")


def main():
    args = sys.argv[1:]
    if {"--help", "-h"} & set(args):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    command = args[0] if args else ""

    if command == "check":
        found = problems()
        print("\n".join(found) if found else f"Реестр в порядке: {len(cards())} карточек.")
        return 1 if found else 0

    if command == "build":
        found = problems()
        if found:
            print("\n".join(found))
            return 1
        rows = [enrich(c) for c in cards()]
        with open(os.path.join(ROOT, "registry.json"), "w") as handle:
            json.dump({"built": datetime.date.today().isoformat(), "items": rows},
                      handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        print(f"registry.json собран: {len(rows)} записей "
              f"(ядро {sum(r['layer'] == 'core' for r in rows)}, "
              f"склад {sum(r['layer'] == 'shelf' for r in rows)}).")
        return 0

    if command == "list":
        known = ("--stage", "--kind", "--layer")
        unknown = [a for a in args[1:] if a.startswith("-") and a not in known]
        if unknown:
            print(f"неизвестная опция: {unknown[0]}; есть {', '.join(known)}")
            return 2

        def opt(flag):
            return args[args.index(flag) + 1] if flag in args else None
        stage, kind, layer = opt("--stage"), opt("--kind"), opt("--layer")
        allowed = (("--stage", stage, STAGES), ("--kind", kind, ("agent", "skill")),
                   ("--layer", layer, ("core", "shelf")))
        bad = [(flag, val, ok) for flag, val, ok in allowed if val is not None and val not in ok]
        if bad:
            for flag, val, ok in bad:
                print(f"неизвестное значение «{val}» для {flag}; допустимо: {', '.join(ok)}")
            return 1
        for card in sorted((enrich(c) for c in cards()),
                           key=lambda c: (c["layer"] != "core", c["kind"], c["name"])):
            if stage and stage not in card["stages"]:
                continue
            if kind and card["kind"] != kind:
                continue
            if layer and card["layer"] != layer:
                continue
            where = "ядро " if card["layer"] == "core" else "склад"
            what = "агент" if card["kind"] == "agent" else "скилл"
            extra = ""
            if card["kind"] == "agent":
                extra = (f" · {card['cost']}"
                         + (" · с интернетом" if card["internet"] else " · без интернета")
                         + (" · пишет файлы" if card["writes"] else ""))
            print(f"[{where}] {what} {card['name']} — {card['role']}{extra}")
            print(f"         нанимать: {card['hire_when']}")
            print(f"         не нанимать: {card['not_when']}")
        return 0

    if command == "show" and len(args) > 1:
        print(json.dumps(enrich(find(args[1])), ensure_ascii=False, indent=2))
        return 0

    if command == "brief" and len(args) > 1:
        # Текст роли для вставки в задание агенту общего назначения: так нанятый
        # работает в идущей сессии, которая новых агентов не видит.
        card = enrich(find(args[1]))
        if card["kind"] != "agent":
            sys.exit(f"«{card['name']}» — скилл: прочитай его файл {card['path']} и действуй по нему.")
        with open(os.path.join(ROOT, card["path"]), errors="ignore") as handle:
            body = re.sub(r"\A---\n.*?\n---\n", "", handle.read(), flags=re.S).strip()
        limits = []
        if not card["writes"]:
            limits.append("не создавай и не меняй файлы: только читай и докладывай")
        if not card["internet"]:
            limits.append("в интернет не ходи: работай только с тем, что дано в задании и в файлах проекта")
        print(f"Ты работаешь в роли «{card['role']}» ({card['name']}).")
        if limits:
            print("Ограничения роли: " + "; ".join(limits) + ".")
        print("\n" + body)
        return 0

    if command == "brigade":
        rows = load_brigade(project_arg())
        if not rows:
            print("Со склада никто не нанят. Агенты ядра доступны всегда.")
        for row in rows:
            print(f"{row['kind']} {row['name']} — нанят {row['hired']}: {row.get('why', '')}")
        return 0

    if command in ("hire", "fire") and len(args) > 1:
        card, project = find(args[1]), project_arg()
        if card["layer"] == "core":
            print(f"«{card['name']}» в ядре: он доступен всегда, нанимать не нужно.")
            return 0
        target = target_of(card, project)
        if not os.path.realpath(target).startswith(os.path.join(project, ".claude") + os.sep):
            sys.exit("Отказ: путь назначения вне папки .claude проекта.")
        rows = [r for r in load_brigade(project) if r["name"] != card["name"]]
        if command == "fire":
            if os.path.isdir(target):
                shutil.rmtree(target)
            elif os.path.isfile(target):
                os.remove(target)
            save_brigade(project, rows)
            print(f"«{card['name']}» убран из проекта.")
            return 0
        if os.path.exists(target) and not any(
                r["name"] == card["name"] for r in load_brigade(project)):
            sys.exit(f"Отказ: {target} уже существует и нанят не Проводником. Не перезаписываю.")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        source = os.path.join(ROOT, card["path"])
        if card["kind"] == "agent":
            shutil.copyfile(source, target)
        else:
            if os.path.isdir(target):
                shutil.rmtree(target)
            shutil.copytree(os.path.dirname(source), target,
                            ignore=shutil.ignore_patterns("card.json"))
        why = args[args.index("--why") + 1] if "--why" in args else ""
        rows.append({"name": card["name"], "kind": card["kind"],
                     "hired": datetime.date.today().isoformat(), "why": why})
        save_brigade(project, rows)
        print(f"«{card['name']}» нанят: {os.path.relpath(target, project)}")
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
