#!/usr/bin/env python3
"""Статус проекта Проводника одним экраном.  Запуск: status.py [папка проекта]

Только читает ROUTE.md и историю гита. Ничего не меняет.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402


def main():
    project = os.path.realpath(os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "."))
    info = rules.route_info(project)
    if info is None:
        print(f"В {project} нет ROUTE.md: Проводник здесь ещё не работал.")
        return 0
    print(info["title"])
    print(f"Режим: {'Продукт' if info['product'] else 'Задача'}"
          + (", лёгкое проектирование" if info["light"] else ""))
    for label, key in (("Готово, когда", "ready"), ("Масштаб", "scale"), ("Бюджет", "budget")):
        print(f"{label}: {info[key] or 'не записано'}")
    print(f"Сейчас: {info['current'] or info['milestone'] or 'открытых шагов в таблице нет'}")
    print(f"Нанято со склада: {info['brigade']}")
    head = rules.git(project, "log", "-1", "--format=%h %s")
    dirty = rules.git(project, "status", "--porcelain")
    print(f"Гит: {head or 'коммитов нет'}; "
          + ("папка чистая" if not dirty else f"не сохранено файлов: {len(dirty.splitlines())}"))
    if info["journal"]:
        print("Последнее в журнале:")
        for row in info["journal"]:
            print("  " + row.strip()[:160])
    problems = rules.quick_checks(project)
    print("Нарушений законов не найдено." if not problems
          else "Нарушения законов:\n  - " + "\n  - ".join(problems))
    return 0


if __name__ == "__main__":
    sys.exit(main())
