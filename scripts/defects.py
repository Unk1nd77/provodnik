#!/usr/bin/env python3
"""Журнал брака: что приняли и правили ли это потом.

  defects.py <проект> [--json]

Источник — записи приёмки в route/gates.json (их пишет steps.py: коммит и файлы в момент приёмки)
и история git после неё. Сам ничего не записывает: журнал собирается заново из этих двух источников.

Для каждого принятого шага:
  - «не правили» — после приёмки ни один коммит не менял принятые файлы;
  - «брак» — коммит, который чинит принятое, с отметкой в сообщении `Брак: шаг <N> — <что не так>`;
  - «правка без отметки» — принятые файлы меняли, но коммит не сказал, брак это или новое пожелание.

Доля брака — вилкой: нижняя граница — шаги с отметкой «Брак», верхняя — плюс правки без отметки.
Первый коммит после приёмки, который сохраняет принятую несохранённую работу, — сам шаг, не правка.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402

SKIP = ("ROUTE.md",)


def own_file(path):
    return path not in SKIP and not path.startswith("route/")


def log_after(project, commit):
    """Коммиты после commit, по порядку: (hash, сообщение, файлы)."""
    span = f"{commit}..HEAD" if commit else "HEAD"
    try:
        out = subprocess.run(["git", "-C", project, "log", "--reverse", "--format=%x1e%H%x1f%B%x1f",
                              "--name-only", span], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for chunk in out.split("\x1e")[1:]:
        head, message, files = (chunk.split("\x1f") + ["", ""])[:3]
        found.append((head.strip(), message.strip(), [f for f in files.split("\n") if f.strip()]))
    return found


def files_of_step(project, step, commit):
    """Принятые файлы, если при приёмке всё уже было закоммичено: коммиты до неё с номером шага в заголовке."""
    mention = re.compile(rf"(?<!\d)шаг\s*{re.escape(step)}(?![\d.])", re.I)
    files = set()
    for head, message, changed in log_after(project, None):
        if mention.search(message.split("\n", 1)[0]):
            files.update(changed)
        if commit and head == commit:
            break
    return sorted(f for f in files if own_file(f))


def judge(project, step, row):
    marked = re.compile(rf"(?im)^\s*брак:\s*шаг\s*{re.escape(step)}(?![\d.])")
    commit = row.get("commit") or ""
    pending = [f for f in row.get("files") or [] if own_file(f)]
    files = set(pending) or set(files_of_step(project, step, commit))
    item = {"step": step, "accepted": row.get("date", ""), "commit": commit[:7], "files": sorted(files),
            "defects": [], "unmarked": []}
    if not commit:
        item["status"] = "нет коммита приёмки"
        return item
    saved = set()
    for head, message, changed in log_after(project, commit):
        touched = files & set(changed)
        if not touched:
            continue
        if pending and not saved >= set(pending):  # работа, принятая несохранённой, ещё сохраняется
            fresh = set(pending) & set(changed) - saved
            if fresh:
                saved |= fresh
                touched -= fresh  # остальное в этом коммите — правка уже сохранённого
                if not touched:
                    continue
        entry = {"commit": head[:7], "title": message.split("\n", 1)[0], "files": sorted(touched)}
        (item["defects"] if marked.search(message) else item["unmarked"]).append(entry)
    item["status"] = ("брак" if item["defects"] else "правка без отметки" if item["unmarked"] else "не правили")
    return item


def journal(project):
    project = os.path.realpath(os.path.expanduser(project))
    accepted = []
    for step, kinds in sorted(rules.gates(project).get("steps", {}).items()):
        passes = [row for row in kinds.get("приёмка", []) if row.get("result") == "pass"]
        if passes:
            accepted.append(judge(project, step, passes[-1]))
    n = len(accepted)
    low = sum(1 for a in accepted if a["status"] == "брак")
    high = low + sum(1 for a in accepted if a["status"] == "правка без отметки")
    return {"project": project, "accepted": n, "defects": low, "unmarked": high - low,
            "share_low": round(low / n, 3) if n else None, "share_high": round(high / n, 3) if n else None,
            "steps": accepted}


def show(report):
    print(f"Проект: {report['project']}")
    if not report["accepted"]:
        print("Приёмок не записано: steps.py pass <проект> <шаг> приёмка … — тогда здесь будет журнал.")
        return
    for item in report["steps"]:
        print(f"- шаг {item['step']:>5}  принят {item['accepted'][:16]}  {item['status']}")
        for kind, label in (("defects", "брак"), ("unmarked", "без отметки")):
            for entry in item[kind]:
                print(f"      {label}: {entry['commit']} {entry['title'][:70]}")
    n = report["accepted"]
    print(f"\nПринято шагов: {n}. Брак: {report['defects']} из {n} ({report['share_low']:.0%})"
          + (f", с правками без отметки — до {report['defects'] + report['unmarked']} из {n} "
             f"({report['share_high']:.0%})" if report["unmarked"] else "") + ".")
    if report["unmarked"]:
        print("Правка без отметки — брак или новое пожелание? Отметь в следующем коммите строкой «Брак: шаг N — …».")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if {"--help", "-h"} & set(argv):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    project = os.path.realpath(os.path.expanduser(args[0]))
    if rules.route_info(project) is None:
        print(f"Не сделано: в {project} нет ROUTE.md")
        return 1
    try:
        report = journal(project)
    except ValueError as error:
        print(f"Не сделано: {error}")
        return 1
    if "--json" in argv:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        show(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
