#!/usr/bin/env python3
"""Переходы шагов Проводника: проверки записываются программой, а не помнятся.

  steps.py pass   <проект> <шаг> <ревью|аудит|приёмка|наблюдатель> --by <кто> --report <файл> [--show <файл>]
  steps.py return <проект> <шаг> <ревью|аудит|приёмка|наблюдатель> --by <кто> --report <файл>
  steps.py pass   <проект> <шаг> <проверка> --by человек --note "<его слова>"    # решение человека после эскалации
  steps.py list   <проект>                 # что записано и чего не хватает
  steps.py need   [--scan <папка>] [--forget <проект>]   # что ждёт человека во всех проектах

Шаг в таблице маршрута имеет колонку «Проверка»: `—`, `ревью`, `аудит` или несколько через «+».
Поставить шагу «готово» без записанной здесь пройденной проверки нельзя: это увидят хук конца
хода и проверялка. Три возврата одной проверки — эскалация: дальше решает человек.

Отчёт ревью, аудита и приёмки принимается только подписанным (sign.py, holdout.py) и не
изменённым после подписи. Запись — в `<проект>/route/gates.json`. `--report` — сохранённый ответ проверяющего (закон 8);
для аудита обязателен `--show`: файл, который можно показать человеку (снимок, ролик, вывод команды).
"""
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402
import sign  # noqa: E402

SIGNED_KINDS = ("ревью", "аудит", "приёмка")  # их отчёт пишет не строитель, а подписанный процесс
KIND_ROLES = sign.KIND_ROLES  # чья подпись годится какому виду проверки


def inside(project, path, label):
    full = os.path.realpath(os.path.join(project, os.path.expanduser(path)))
    if not full.startswith(os.path.realpath(project) + os.sep):
        raise ValueError(f"{label}: файл должен лежать в папке проекта — {path}")
    if not os.path.isfile(full) or os.path.getsize(full) == 0:
        raise ValueError(f"{label}: файла нет или он пустой — {path}")
    return os.path.relpath(full, os.path.realpath(project))


def accepted_files(project):
    """Несохранённая работа в момент приёмки — её закоммитят следующим коммитом шага. Маршрут не в счёт."""
    out = rules.git(project, "status", "--porcelain", "-z", "--untracked-files=all")
    files, parts, i = [], out.split("\0"), 0
    while i < len(parts):
        entry = parts[i]
        i += 1
        if len(entry) < 4:
            continue
        if entry[0] in "RC":  # переименование: за записью идёт старое имя, оно не нужно
            i += 1
        path = entry[3:]
        if path != "ROUTE.md" and not path.startswith("route/"):
            files.append(path)
    return sorted(files)


def require_step(project, step, bare_ok=False):
    """Шаг есть в таблице маршрута. Зовут входы команд (steps.py, sign.py, holdout.py) — до записи и до платного запуска.
    bare_ok: в маршруте без таблицы шагов сверять не с чем — sign.py и holdout.py такой проект пропускают."""
    ids = [row["id"] for row in rules.steps_table(project)]
    if str(step) not in ids and (ids or not bare_ok):
        raise ValueError(f"шага {step} в маршруте нет")


def record(project, result, step, kind, opt):
    if kind not in rules.CHECKS:
        raise ValueError(f"проверка — одна из: {', '.join(rules.CHECKS)}")
    who = opt.get("by") or ""
    if not who:
        raise ValueError("назови, кто проверял: --by <агент или «человек»>")
    row = {"result": result, "by": who, "date": datetime.datetime.now().isoformat(timespec="minutes")}
    if who == "человек":
        if not opt.get("note"):
            raise ValueError("решение человека записывается его словами: --note \"…\"")
        row["note"] = opt["note"]
    else:
        if not opt.get("report"):
            raise ValueError("нужен сохранённый ответ проверяющего: --report <файл в папке проекта>")
        row["report"] = inside(project, opt["report"], "--report")
        if kind in SIGNED_KINDS and not sign.verified(project, row["report"]):
            raise ValueError(f"отчёт {row['report']} не подписан или изменён после подписи. Проверку запускает "
                             f"программа: sign.py run <проект> <роль> --task … --step {step} (ревью, аудит) "
                             "или holdout.py accept --step (приёмка). Решение человека — --by человек --note")
        signed = sign.verified(project, row["report"]) if kind in SIGNED_KINDS else None
        problem = signed and sign.misfit(signed, result, step)
        if problem:
            raise ValueError(f"{row['report']}: {problem}. Решение человека — --by человек --note")
        if signed:  # подпись чужой роли не годится: отчёт ревьюера не приёмка, карточка разведчика не ревью
            role = signed.get("role")
            if role not in KIND_ROLES[kind]:
                raise ValueError(f"{row['report']}: отчёт подписан ролью «{role}», а «{kind}» записывает только "
                                 f"{', '.join(KIND_ROLES[kind])}. Решение человека — --by человек --note")
            if who != role:
                raise ValueError(f"--by {who} не совпадает с подписью отчёта {row['report']} ({role}): "
                                 f"проверку записывает тот, кто её подписал — --by {role}")
        if kind == "аудит" and result == "pass":
            if not opt.get("show"):
                raise ValueError("аудит принят только с тем, что можно показать человеку: --show <файл>")
            row["show"] = inside(project, opt["show"], "--show")
    if kind == "приёмка" and result == "pass":  # для журнала брака: что именно приняли (defects.py)
        row["commit"] = rules.git(project, "rev-parse", "HEAD")
        row["files"] = accepted_files(project)
    gates = rules.gates(project)
    history = gates.setdefault("steps", {}).setdefault(step, {}).setdefault(kind, [])
    history.append(row)
    path = os.path.join(project, "route", "gates.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump(gates, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    returns = rules.returns_in_a_row(history)
    if result == "pass":
        print(f"Шаг {step}: {kind} пройдено ({who})." + (f" Показать человеку: {row['show']}" if row.get("show") else ""))
        return 0
    print(f"Шаг {step}: {kind} вернуло работу, возврат {returns} из {rules.MAX_RETURNS}.")
    if returns >= rules.MAX_RETURNS:
        print(f"ЭСКАЛАЦИЯ: {rules.MAX_RETURNS} возврата подряд. Не чини в четвёртый раз — остановись и вынеси человеку: "
              "что не проходит, что пробовал, варианты кнопками. Его решение запиши: "
              f"steps.py pass <проект> {step} {kind} --by человек --note \"…\"")
        return 2
    return 0


def show(project):
    steps = rules.steps_table(project)
    gates = rules.gates(project).get("steps", {})
    if not any(s["need"] for s in steps):
        print("В таблице шагов нет колонки «Проверка» или она пустая: переходы не проверяются.")
    for step in steps:
        if not step["need"]:
            continue
        marks = []
        for kind in step["need"]:
            history = gates.get(step["id"], {}).get(kind, [])
            last = history[-1] if history else None
            marks.append(f"{kind}: " + ("не было" if not last else
                         ("пройдено" if last["result"] == "pass" else f"возврат ×{rules.returns_in_a_row(history)}")
                         + f" ({last['by']})"))
        print(f"{step['id']:>5}  {step['status'][:18]:18}  {'; '.join(marks)}  — {step['name'][:50]}")
    problems = rules.gate_checks(project)
    print("Переходы в порядке." if not problems else "Не в порядке:\n  - " + "\n  - ".join(problems))
    return 1 if problems else 0


def need(opt):
    known = rules.projects()
    if "forget" in opt:  # заброшенный или учебный проект — убрать из списка, файлы не трогаются
        if not opt["forget"].strip():
            print("Такого проекта в списке нет: путь пустой")
            return 1
        gone = os.path.realpath(os.path.expanduser(opt["forget"]))
        if gone not in known:
            print(f"Такого проекта в списке нет: {gone}")
            return 1
        known = rules.projects(save=known - {gone})
        print(f"Убран из списка: {gone}")
    if opt.get("scan"):
        base = os.path.expanduser(opt["scan"])
        if not os.path.isdir(base):  # опечатка в пути — не то же, что пустая папка
            print(f"папки нет: {base}")
            return 1
        for depth in ("*", "*/*"):
            import glob
            for route in glob.glob(os.path.join(base, depth, "ROUTE.md")):
                known.add(os.path.dirname(os.path.realpath(route)))
        rules.projects(save=known)
    total = 0
    for project in sorted(known):
        waiting = rules.waiting(project)
        if waiting is None:
            continue
        if waiting:
            changed = rules.git(project, "log", "-1", "--format=%cs", "--", "ROUTE.md") or "дата неизвестна"
            print(f"\n{os.path.basename(project)}  ({project}; маршрут менялся {changed})")
            for item in waiting:
                print(f"  • {item}")
            total += len(waiting)
    print(f"\nЖдёт человека: {total} в {len(known)} известных проектах." if known
          else "Проводник ещё не знает ни одного проекта: steps.py need --scan <папка с проектами>")
    return 0


def main():
    argv, args, opt, i = sys.argv[1:], [], {}, 0
    if {"--help", "-h"} & set(argv):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    while i < len(argv):
        if argv[i].startswith("--"):
            if i + 1 >= len(argv):
                print(f"Не сделано: у опции {argv[i]} нет значения")
                return 1
            opt[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    try:
        if args[:1] == ["need"]:
            return need(opt)
        if len(args) >= 2 and args[0] == "list":
            return show(os.path.realpath(os.path.expanduser(args[1])))
        if len(args) >= 4 and args[0] in ("pass", "return"):
            project = os.path.realpath(os.path.expanduser(args[1]))
            if rules.route_info(project) is None:
                raise ValueError(f"в {project} нет ROUTE.md")
            require_step(project, args[2])
            return record(project, args[0], args[2], args[3], opt)
    except ValueError as error:
        print(f"Не сделано: {error}")
        return 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
