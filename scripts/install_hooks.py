#!/usr/bin/env python3
"""Подключить хуки Проводника без плагина — в ~/.claude/settings.json (облако, CI, чужая машина).

  install_hooks.py [--settings <файл>] [--remove]

Берёт hooks/hooks.json, ставит вместо ${CLAUDE_PLUGIN_ROOT} абсолютный путь к этой папке и добавляет
хуки в настройки. Чужие настройки и чужие хуки остаются как были. Повторный запуск ничего не дублирует:
прежние хуки Проводника (команды из этой же папки scripts/hooks) сначала убираются. --remove — только убрать.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARK = os.path.join(ROOT, "scripts", "hooks") + os.sep


def ours(group):
    return any(MARK in str(h.get("command", "")) for h in group.get("hooks", []) if isinstance(h, dict))


def load(path):
    try:
        with open(path) as handle:
            data = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: не объект JSON")
    return data


def install(settings, remove=False):
    data = load(settings)  # битый файл не перезаписываем: ValueError уходит наверх
    hooks = data.get("hooks") if isinstance(data.get("hooks"), dict) else {}
    for event in list(hooks):
        kept = [g for g in hooks[event] if not (isinstance(g, dict) and ours(g))]
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not remove:
        with open(os.path.join(ROOT, "hooks", "hooks.json")) as handle:
            text = handle.read().replace("${CLAUDE_PLUGIN_ROOT}", ROOT)
        for event, groups in json.loads(text)["hooks"].items():
            hooks.setdefault(event, []).extend(groups)
    if hooks:
        data["hooks"] = hooks
    else:
        data.pop("hooks", None)
    os.makedirs(os.path.dirname(os.path.abspath(settings)), exist_ok=True)
    temp = settings + ".tmp"
    with open(temp, "w") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, settings)
    return sum(1 for groups in hooks.values() for g in groups if ours(g))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    rest = iter(args)
    for arg in rest:
        if arg == "--settings":
            next(rest, None)  # значение опции — не опция
        elif arg != "--remove":
            print(f"неизвестная опция: {arg}; есть --settings, --remove")
            return 2
    settings = os.path.expanduser("~/.claude/settings.json")
    if "--settings" in args:
        settings = args[args.index("--settings") + 1]
    try:
        count = install(settings, remove="--remove" in args)
    except ValueError as error:
        print(f"Не сделано: {error} — настройки не тронуты.")
        return 1
    print(f"Хуки Проводника {'убраны' if '--remove' in args else 'подключены'}: {settings}, групп Проводника {count}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
