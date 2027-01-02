#!/usr/bin/env python3
"""Фактический расход по проекту — для сметы Проводника.

Запуск:  python3 cost.py <папка проекта> [--since 2026-11-10T20:00:00] [--json]

Где ищет расход:
  1. Разговоры, открытые в папке проекта, — целиком, вместе с субагентами.
  2. Разговоры, открытые в других папках, — только ходы, где инструменты работали с файлами проекта
     (путь проекта в вызове), и субагенты, в записи которых встречается путь проекта. Это нижняя граница:
     ход, где агент работал относительными путями после `cd`, сюда не попадёт.

Доллары — «сколько это стоило бы по ценам API» по таблице цен моделей (та же, что у trace.py:
Langfuse или снимок `etalon/prices.json`). На подписке это расход лимита, а не деньги.
Время в --since — UTC (как в записях), формат YYYY-MM-DD[(T или пробел)HH:MM[:SS]], после времени можно смещение (Z, +03:00, +0300);
смещение переводится в UTC. Ничего не меняет и никуда не отправляет.
"""
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import trace as tracing  # noqa: E402

KEYS = (("input", "ввод"), ("output", "вывод"),
        ("input_cache_creation", "запись в кэш"), ("input_cache_read", "чтение из кэша"))
PROJECTS = os.path.expanduser("~/.claude/projects")


def folder_name(path):
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def pattern_for(project):
    """Путь проекта в тексте вызова: полный или через ~, но не начало другого имени (proj ≠ proj-tests)."""
    forms = {project}
    home = os.path.expanduser("~")
    if project.startswith(home + os.sep):
        forms.add("~" + project[len(home):])
    alt = os.path.abspath(os.path.expanduser(project))
    forms.add(alt)
    body = "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True))
    return re.compile(f"(?:{body})(?![\\w.-])")


def zero():
    return {"tokens": dict.fromkeys((k for k, _ in KEYS), 0), "usd": 0.0, "answers": 0}


def add_answer(acc, answer, table, unpriced):
    acc["answers"] += 1
    for key, _ in KEYS:
        acc["tokens"][key] += answer["usage"].get(key, 0)
    price = table.get(answer["model"] or "")
    if price is None:
        if answer["model"] and answer["model"] != "<synthetic>":
            unpriced.add(answer["model"])
        return
    acc["usd"] += tracing.answer_cost(answer["usage"], price)


def merge(a, b):
    out = zero()
    out["answers"] = a["answers"] + b["answers"]
    out["usd"] = a["usd"] + b["usd"]
    for key, _ in KEYS:
        out["tokens"][key] = a["tokens"][key] + b["tokens"][key]
    return out


_SINCE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2}))?"
                    r"(Z|[+-]\d{2}:?\d{2})?)?$")


def normalize_since(value):
    """--since в вид, который честно сравнивается с метками записей («2026-12-01T08:00:00.000Z»):
    UTC, «YYYY-MM-DDTHH:MM:SS» без хвоста — он короче любой метки того же момента, так что граница входит.
    Принимает YYYY-MM-DD[THH:MM[:SS]] и необязательное смещение (Z, +03:00, +0300): смещение переводится в UTC.
    Время без смещения — уже UTC. Остальное — ValueError."""
    match = _SINCE.match(value.strip()) if isinstance(value, str) else None
    if not match:
        raise ValueError(f"--since: не понял «{value}»")
    y, mo, d, h, mi, sec, zone = match.groups()
    if zone and h is None:
        raise ValueError(f"--since: смещение без времени: «{value}»")
    try:
        moment = datetime.datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(sec or 0))
    except ValueError:
        raise ValueError(f"--since: нет такого времени: «{value}»") from None
    if zone and zone != "Z":
        digits = zone[1:].replace(":", "")
        if int(digits[:2]) > 23 or int(digits[2:]) > 59:
            raise ValueError(f"--since: нет такого смещения: «{value}»")
        offset = datetime.timedelta(hours=int(digits[:2]), minutes=int(digits[2:]))
        try:
            moment = moment - offset if zone[0] == "+" else moment + offset
        except OverflowError:
            raise ValueError(f"--since: после перевода в UTC дата вне допустимых: «{value}»") from None
    return moment.strftime("%Y-%m-%dT%H:%M:%S")


def tally_turns(turns, since, table, unpriced, keep, seen):
    """seen — id уже посчитанных ответов: продолжение разговора копирует старые сообщения, их не считаем дважды."""
    acc, first, last = zero(), None, None
    for turn in turns:
        if not keep(turn):
            continue
        for answer in turn["answers"]:
            if since and answer["ts"] < since or answer["id"] in seen:
                continue
            seen.add(answer["id"])
            add_answer(acc, answer, table, unpriced)
            first = first or answer["ts"]
            last = answer["ts"]
    return acc, first, last


def turns_of(path, found=None):
    """Ходы для счёта: только ответы модели (id, время, модель, токены) и метка «в вызовах есть путь проекта».
    Выводы инструментов и тексты не хранятся: trace.parse держит их все, а для расхода они не нужны
    (запись в 394 МБ — это в основном выводы). Границы ходов и ответы — те же, что у trace.parse:
    это сверяет тест."""
    turns, seen, cur = [], set(), None
    for row in tracing.rows_of(path):
        ts, message = row.get("timestamp"), tracing.message_of(row)
        if not ts:
            continue
        content = message.get("content")
        prompt = tracing.is_prompt(row, content)
        if cur is None and not prompt and row.get("type") != "assistant":
            continue
        if prompt or cur is None:
            cur = {"answers": [], "hit": False}
            turns.append(cur)
        if row.get("type") != "assistant" or not isinstance(content, list):
            continue
        ident = message.get("id") or row.get("uuid")
        if ident not in seen:
            seen.add(ident)
            usage = message.get("usage") or {}
            cur["answers"].append({"id": ident, "ts": ts, "model": message.get("model"), "usage": {
                "input": usage.get("input_tokens", 0), "output": usage.get("output_tokens", 0),
                "input_cache_read": usage.get("cache_read_input_tokens", 0),
                "input_cache_creation": usage.get("cache_creation_input_tokens", 0),
                "input_cache_creation_1h": (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens", 0)}})
        if found is not None and not cur["hit"]:
            cur["hit"] = any(touches_input(block.get("input"), found) for block in content
                             if isinstance(block, dict) and block.get("type") == "tool_use")
    return turns


def touches_input(given, found):
    """Вход вызова так же, как его видит trace.parse: не словарь — {"значение": ...}, пусто — {}."""
    given = given if isinstance(given, dict) else {"значение": given} if given else {}
    return bool(found.search(json.dumps(given, ensure_ascii=False)))


def mentions(path, found):
    try:
        with open(path, errors="ignore") as handle:  # по строке: файл бывает в сотни мегабайт
            return any(found.search(line) for line in handle)
    except OSError:
        return False


def session(path, since, table, unpriced, seen, found=None):
    """Расход одного разговора. found=None — разговор свой, считаем всё; иначе только ходы с путём проекта
    (и у главного агента, и у субагентов)."""
    keep = (lambda turn: True) if found is None else (lambda turn: turn["hit"])
    main_acc, first, last = tally_turns(turns_of(path, found), since, table, unpriced, keep, seen)
    sub_acc, counted = zero(), 0
    for _, sub in tracing.subagents(path):
        if found is not None and not mentions(sub, found):
            continue
        acc, f, l = tally_turns(turns_of(sub, found), since, table, unpriced, keep, seen)
        if acc["answers"]:
            counted += 1
            sub_acc = merge(sub_acc, acc)
            first = min(filter(None, (first, f))) if f else first
            last = max(filter(None, (last, l))) if l else last
    return {"id": os.path.basename(path)[:-6], "own": found is None, "main": main_acc, "subs": sub_acc,
            "subagents": counted, "first": first, "last": last}


def collect(project, since=None, table=None, projects=PROJECTS):
    """Все разговоры, где шла работа с проектом: свои целиком, чужие — по ходам с путём проекта."""
    project = os.path.realpath(os.path.expanduser(project))
    since = normalize_since(since) if since else None
    table = tracing.prices(tracing.config()) if table is None else table
    found, unpriced, out, seen = pattern_for(project), set(), [], set()
    own = os.path.join(projects, folder_name(project))
    paths = sorted(glob.glob(os.path.join(projects, "*", "*.jsonl")),
                   key=lambda p: (os.path.dirname(p) != own, os.path.getmtime(p)))  # свои первыми, потом по времени
    for path in paths:
        is_own = os.path.dirname(path) == own
        if since and not is_own and os.path.getmtime(path) < _epoch(since):
            continue
        if not is_own:
            subs = [s for _, s in tracing.subagents(path)]
            if not any(mentions(p, found) for p in [path] + subs):
                continue
        item = session(path, since, table, unpriced, seen, None if is_own else found)
        if item["main"]["answers"] or item["subs"]["answers"]:
            item["folder"] = os.path.basename(os.path.dirname(path))
            out.append(item)
    return {"project": project, "since": since, "sessions": out, "unpriced": sorted(unpriced),
            "priced": bool(table)}


def _epoch(since):
    """since — UTC; смещение, если оно есть, переводится, а не отбрасывается."""
    try:
        moment = datetime.datetime.fromisoformat(since.replace("Z", "+00:00"))
    except ValueError:
        return 0
    return moment.replace(tzinfo=moment.tzinfo or datetime.timezone.utc).timestamp()


def totals(report):
    own, other = zero(), zero()
    for item in report["sessions"]:
        both = merge(item["main"], item["subs"])
        if item["own"]:
            own = merge(own, both)
        else:
            other = merge(other, both)
    return own, other, merge(own, other)


def fmt(n):
    return f"{n:,}".replace(",", " ")


def show(report):
    own, other, both = totals(report)
    since = report["since"]
    print(f"Проект: {report['project']}" + (f"  (с {since} UTC)" if since else ""))
    print(f"Разговоров с работой по проекту: {len(report['sessions'])}"
          f" (своих {sum(1 for s in report['sessions'] if s['own'])},"
          f" из других папок {sum(1 for s in report['sessions'] if not s['own'])})\n")
    for item in report["sessions"]:
        where = "своя папка" if item["own"] else f"из {item['folder']}, только ходы с проектом"
        end = item["last"][11:16] if item["last"] else "?"
        span = f"{(item['first'] or '?')[:16]} … {end}"
        cost = item["main"]["usd"] + item["subs"]["usd"]
        print(f"- {item['id'][:8]}  {span}  {where}  ≈${cost:.2f}  субагентов: {item['subagents']}")
    print("\nИтого по проекту:")
    for key, name in KEYS:
        print(f"  {name:>15}: {fmt(both['tokens'][key])}")
    print(f"\nПо ценам API: ≈${both['usd']:.2f}  (своя папка ≈${own['usd']:.2f}, другие папки ≈${other['usd']:.2f})"
          " — на подписке это расход лимита, не деньги.")
    if other["answers"]:
        print("Расход из других папок — нижняя граница: ходы с относительными путями не видны.")
    if not report["priced"]:
        print("Таблицы цен нет: доллары не посчитаны, только токены.")
    if report["unpriced"]:
        print("Цена не посчитана для моделей: " + ", ".join(report["unpriced"]) + " — доллары занижены.")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if {"--help", "-h"} & set(argv):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    for a in argv:  # опечатка в опции не должна молча давать отчёт без неё
        if a.startswith("-") and a not in ("--since", "--json") and not a.startswith("--since="):
            print(f"неизвестная опция: {a}; есть --since, --json", file=sys.stderr)
            return 1
    since, broken = None, False
    if "--since" in argv:
        i = argv.index("--since")
        since = argv[i + 1] if i + 1 < len(argv) else None
        broken = since is None or since.startswith("--")
        del argv[i:i + 2]
    else:
        for i, a in enumerate(argv):
            if a.startswith("--since="):  # та же запись одним словом
                since, broken = a[len("--since="):], False
                del argv[i]
                break
    as_json = "--json" in argv
    args = [a for a in argv if not a.startswith("--")]
    if not args or broken:
        print(__doc__)
        return 1
    if since is not None:  # пустая строка — тоже мусор
        try:
            normalize_since(since)  # только проверка: collect приведёт сам
        except ValueError as err:
            print(err, file=sys.stderr)
            print(__doc__)
            return 1
    report = collect(args[0], since)
    if as_json:
        own, other, both = totals(report)
        report["total"], report["own_total"], report["other_total"] = both, own, other
        print(json.dumps(report, ensure_ascii=False, indent=1))
    elif not report["sessions"]:
        print(f"Работы с проектом {report['project']} в записях разговоров не найдено ({PROJECTS}).")
    else:
        show(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
