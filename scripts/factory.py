#!/usr/bin/env python3
"""Устав фабрики (ROADMAP, В6): загрузка и проверка factory.json. Только чтение — общие скрипты не меняются.

  factory.py check [<устав.json>]   цел ли устав: схема, файлы на месте, роли совпадают с кодом
  factory.py show  [<устав.json>]   кто работает, порядок, кто одобряет, чем меряем

По умолчанию — factory.json в корне оболочки. Третья фабрика заводится своим уставом той же схемы;
пути в нём — от папки устава. Код выхода check: 0 — цел, 1 — замечания, 2 — файл не читается.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT = os.path.join(ROOT, "factory.json")
SCHEMA = 1
PEOPLE = ("человек",)
GOALS = ("Ц1", "Ц2", "Ц3", "Ц4", "Ц5")

# раздел: (тип, обязательные поля строки, поля-пути)
SECTIONS = {
    "agents": (list, ("id", "file", "model", "signed", "does"), ("file",)),
    "roles": (list, ("id", "by", "does"), ("by",)),
    "processes": (list, ("id", "does"), ("doc", "runner", "queue", "journal")),
    "approval": (list, ("what", "who", "how"), ()),
    "evaluation": (list, ("goal", "name", "command"), ()),
}


def load(path=DEFAULT):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def frontmatter(path):
    """name, model из шапки файла агента (--- … ---)."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return {}
    head = re.match(r"---\n(.*?)\n---", text, re.S)
    return dict(re.findall(r"(?m)^(\w+):\s*(.+?)\s*$", head.group(1))) if head else {}


def code_roles(base):
    """Роли, которые знает код этой копии оболочки (sign.ROLES, holdout.ROLES), — только для своего устава."""
    if os.path.realpath(base) != os.path.realpath(ROOT):
        return None
    sys.path.insert(0, HERE)
    import holdout
    import sign
    return set(sign.ROLES), set(holdout.ROLES)


NIGHT_NEED = ("runner", "queue", "queue_by", "journal", "cap", "signals", "on_signal", "branch", "pushes")
NIGHT_CAP = {"window_points": "CAP", "stop_at_percent": "STOP_AT", "rounds": "ROUNDS", "builder_usd": "BUILDER_USD"}


def constants(path):
    """Числа верхнего уровня модуля (CAP = 50, ROUNDS, X = 3, "3") — чтением, без импорта."""
    import ast
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except (OSError, SyntaxError):
        return {}
    out = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        targets = node.targets[0].elts if isinstance(node.targets[0], ast.Tuple) else node.targets
        values = node.value.elts if isinstance(node.value, ast.Tuple) else [node.value]
        for target, value in zip(targets, values):
            if isinstance(target, ast.Name) and isinstance(value, ast.Constant):
                try:
                    out[target.id] = float(value.value)
                except (TypeError, ValueError):
                    pass
    return out


def check_night(night, base, known_people, agents=()):
    """Раздел «ночь»: очередь, потолок, сигналы, кто пушит; потолок — как в коде прогонщика."""
    found = []
    if not isinstance(night, dict):
        return ["night: не объект"]
    for key in NIGHT_NEED:
        if not night.get(key):
            found.append(f"night: нет поля {key}")
    for key in ("runner", "queue", "journal", "reports", "signals"):
        if night.get(key) and not isinstance(night[key], str):
            found.append(f"night: {key} — путь строкой, а не {night[key]!r}")
        elif night.get(key) and not os.path.exists(os.path.join(base, night[key])):
            found.append(f"night: {key} {night[key]} — файла нет")
    if night.get("queue_by") and night["queue_by"] not in known_people:
        found.append(f"night: очередь пишет {night['queue_by']} — не агент, не роль и не человек")
    cap = night.get("cap")
    if cap is not None:
        if not isinstance(cap, dict) or not all(isinstance(v, (int, float)) and v > 0 for v in cap.values()):
            found.append("night: cap — числа больше нуля")
        elif night.get("runner"):
            code = constants(os.path.join(base, night["runner"]))
            for key, name in NIGHT_CAP.items():
                if key in cap and name in code and float(cap[key]) != code[name]:
                    found.append(f"night: cap.{key} = {cap[key]}, а в {night['runner']} {name} = {code[name]:g}")
    for key in ("builder", "auditor"):  # чьё задание берёт прогонщик (tools/night.py --factory)
        if key in night and (not isinstance(night[key], str) or night[key] not in agents):
            found.append(f"night: {key} {night[key]!r} — такого агента в уставе нет")
    for key in ("class", "check", "plant_text"):
        if key in night and (not isinstance(night[key], str) or not night[key].strip()):
            found.append(f"night: {key} — непустая строка")
    if night.get("branch") and not str(night["branch"]).startswith("night/"):
        found.append("night: ветка ночи — night/…, не main")
    for goal in night.get("goals") or []:
        if goal not in GOALS:
            found.append(f"night: цель {goal} — не из {', '.join(GOALS)}")
    found += check_acceptance(night.get("acceptance"), base)
    return found


def night_against_process(data):
    """Процесс «ночь» и раздел night — об одном и том же: runner и queue совпадают (диск тут ни при чём)."""
    night, rows = data.get("night"), data.get("processes")
    if not isinstance(night, dict) or not isinstance(rows, list):
        return []
    return [f"night и processes:ночь — разные {key}"
            for row in rows if isinstance(row, dict) and row.get("id") == "ночь"
            for key in ("runner", "queue") if row.get(key) != night.get(key)]


ACCEPTANCE_WORDS = {"test_green_on": ("ready",), "test_red_on": ("base", "mutants")}  # что узнаёт holdout.breakage


def check_acceptance(acceptance, base):
    """night.acceptance: действующее правило — с кодом, который его держит; предложенное — помечено и не включено."""
    if acceptance is None:
        return []
    if not isinstance(acceptance, dict):
        return ["night.acceptance: не объект"]
    found = []
    for key in ("enforced_by", "rule"):
        if not acceptance.get(key):
            found.append(f"night.acceptance: нет поля {key}")
    if "spoil" in acceptance and not isinstance(acceptance["spoil"], bool):
        found.append("night.acceptance: spoil — true или false")
    for key, known in ACCEPTANCE_WORDS.items():
        if key not in acceptance:
            continue
        words = acceptance[key]
        unknown = [w for w in words if w not in known] if isinstance(words, list) and words else [words]
        found += [f"night.acceptance: {key} — неизвестное {word}" for word in unknown]
    by = acceptance.get("enforced_by")
    if by and not os.path.exists(os.path.join(base, by)):
        found.append(f"night.acceptance: enforced_by {by} — файла нет")
    proposed = acceptance.get("proposed")
    if proposed is not None and not str((proposed or {}).get("status", "")).startswith("предложено"):
        found.append("night.acceptance.proposed: status «предложено …» — иначе не видно, что правило не включено")
    return found


def check(data, base=ROOT):
    """Список замечаний; пустой — устав цел."""
    found = []
    if not isinstance(data, dict):
        return ["устав — не объект JSON"]
    if data.get("schema") != SCHEMA:
        found.append(f"schema: нужна {SCHEMA}, а не {data.get('schema')!r}")
    if not isinstance(data.get("name"), str) or not data.get("name"):
        found.append("name: пусто")
    for section, (kind, need, paths) in SECTIONS.items():
        rows = data.get(section)
        if not isinstance(rows, kind) or not rows:
            found.append(f"{section}: нет списка")
            continue
        ids = []
        for i, row in enumerate(rows):
            label = f"{section}[{i}]"
            if not isinstance(row, dict):
                found.append(f"{label}: не объект")
                continue
            label = f"{section}:{row.get('id') or row.get('what') or row.get('goal') or i}"
            for key in need:
                if key not in row or row[key] in ("", [], None) and key != "command":
                    found.append(f"{label}: нет поля {key}")
            for key in paths:
                if row.get(key) and not os.path.exists(os.path.join(base, row[key])):
                    found.append(f"{label}: {key} {row[key]} — файла нет")
            ids.append(row.get("id") or row.get("what") or row.get("goal"))
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            found.append(f"{section}: повторы {', '.join(map(str, twice))}")
    agree = night_against_process(data)  # не в found: не глушит проверки ниже и видно, когда путей нет на диске
    if found:
        return found + agree
    found += agree
    agents = {a["id"]: a for a in data["agents"]}
    roles = {r["id"] for r in data["roles"]}
    for agent in data["agents"]:
        head = frontmatter(os.path.join(base, agent["file"]))
        if head.get("name") and head["name"] != agent["id"]:
            found.append(f"agents:{agent['id']}: в файле name {head['name']}")
        if head.get("model") and head["model"] != agent["model"]:
            found.append(f"agents:{agent['id']}: в файле model {head['model']}, в уставе {agent['model']}")
        if not isinstance(agent["signed"], bool):
            found.append(f"agents:{agent['id']}: signed — true или false")
    known = code_roles(base)
    if known:
        signed, holdout = known
        marked = {a for a, row in agents.items() if row["signed"] is True}
        if marked != signed:
            found.append(f"agents: подписанные в уставе {sorted(marked)} ≠ sign.ROLES {sorted(signed)}")
        if roles != holdout:
            found.append(f"roles: {sorted(roles)} ≠ holdout.ROLES {sorted(holdout)}")
    for rule in data["approval"]:
        who = rule["who"] if isinstance(rule["who"], list) else [rule["who"]]
        stray = [w for w in who if w not in agents and w not in roles and w not in PEOPLE]
        if stray:
            found.append(f"approval:{rule['what']}: кто это — {', '.join(stray)}")
    goals = [g["goal"] for g in data["evaluation"]]
    if data.get("name") == "provodnik" and sorted(goals) != list(GOALS):
        found.append(f"evaluation: цели {goals} — нужны {', '.join(GOALS)} (ROADMAP)")
    for goal in data["evaluation"]:
        command = goal.get("command")
        if command is not None and not isinstance(command, str):
            found.append(f"evaluation:{goal['goal']}: command — строка или null")
            continue
        script = re.search(r"\S+\.py\b", command or "")
        if script and not os.path.exists(os.path.join(base, script.group(0))):
            found.append(f"evaluation:{goal['goal']}: {script.group(0)} — файла нет")
    if "night" in data:
        found += check_night(data["night"], base, set(agents) | roles | set(PEOPLE), set(agents))
    fences = data.get("fences")
    if fences is not None:
        if not isinstance(fences, dict):
            found.append("fences: не объект")
        else:
            for key in ("hooks", "journal"):
                if fences.get(key) and not os.path.exists(os.path.join(base, fences[key])):
                    found.append(f"fences: {key} {fences[key]} — файла нет")
            judge = fences.get("judge")  # файлы судьи фабрики: их правка ночью — сигнал (scripts/alarms.py)
            if judge is not None:
                if not isinstance(judge, list) or not all(isinstance(p, str) and p for p in judge):
                    found.append("fences: judge — список путей")
                else:
                    found += [f"fences: judge {p} — файла нет" for p in judge
                              if not os.path.exists(os.path.join(base, p))]
    return found


def show(data):
    print(f"Фабрика {data['name']}: {len(data['agents'])} агентов, {len(data['roles'])} ролей, "
          f"{len(data['processes'])} процессов")
    for agent in data["agents"]:
        print(f"  {agent['id']:18} {agent['model']:7} {'подпись' if agent['signed'] else '       '} {agent['does']}")
    for role in data["roles"]:
        print(f"  {role['id']:18} {'':7} {role['by']:8} {role['does']}")
    print("Процессы:")
    for process in data["processes"]:
        print(f"  {process['id']:12} {process.get('doc') or process.get('runner')}: {process['does']}")
    print("Одобряет:")
    for rule in data["approval"]:
        who = rule["who"] if isinstance(rule["who"], list) else [rule["who"]]
        print(f"  {rule['what']:26} {', '.join(who)}")
    night = data.get("night")
    if isinstance(night, dict):
        cap = night.get("cap") or {}
        print(f"Ночь: {night.get('runner')} по {night.get('queue')} (пишет {night.get('queue_by')}); потолок "
              f"{cap.get('window_points')} пунктов окна, стоп при {cap.get('stop_at_percent')} %, "
              f"{cap.get('rounds')} круга по ${cap.get('builder_usd')}; сигнал — {night.get('on_signal')}; "
              f"пушит: {night.get('pushes')}")
    print("Меряем:")
    for goal in data["evaluation"]:
        print(f"  {goal['goal']} {goal['name']:26} {goal['command'] or '— ' + goal.get('note', '')}")


def main(argv):
    if not argv or argv[0] not in ("check", "show"):
        print(__doc__)
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    path = os.path.abspath(argv[1]) if len(argv) > 1 else DEFAULT
    try:
        data = load(path)
    except (OSError, ValueError) as error:
        print(f"Не сделано: {path} не читается ({error})")
        return 2
    found = check(data, os.path.dirname(path))
    if argv[0] == "show" and not found:
        show(data)
        return 0
    for problem in found:
        print(problem)
    print(f"{path}: {'цел' if not found else f'замечаний {len(found)}'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
