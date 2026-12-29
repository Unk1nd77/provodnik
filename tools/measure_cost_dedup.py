#!/usr/bin/env python3
"""Расход проекта по cost.py с повторным счётом копий и без — чтобы цифру «$246 → $83» из 14faf36 можно было повторить.

Запуск:  python3 tools/measure_cost_dedup.py <папка проекта> [--until 2026-12-12T13:27:34Z] [--json]

Считает так же, как cost.collect, двумя способами:
  «с копиями» — id ответа помнится только внутри одного разговора: продолжение разговора копирует старые
                сообщения, и они считаются ещё раз (так считал первый вариант 14faf36);
  «без копий» — id помнится на весь отчёт (как cost.py сейчас).
--until — не считать ответы позже этой отметки (UTC, как в записях): записи с тех пор выросли, и без отсечки
цифра будет больше той, что в коммите. Печатает доллары и число ответов обоими способами.
Ничего не меняет и никуда не отправляет. Числа зависят от таблицы цен (Langfuse или etalon/prices.json).
"""
import json
import sys
from contextlib import contextmanager
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cost  # noqa: E402


@contextmanager
def patched(until, copies):
    """cost.collect с отсечкой по времени и, если copies, без общего на отчёт списка id."""
    turns_of, tally = cost.turns_of, cost.tally_turns

    def cut(path, found=None):
        turns = turns_of(path, found)
        if until:
            for turn in turns:
                turn["answers"] = [a for a in turn["answers"] if a["ts"] <= until]
        return turns

    def fresh(turns, since, table, unpriced, keep, seen):
        return tally(turns, since, table, unpriced, keep, set())  # turns_of уже убрал повторы внутри записи

    cost.turns_of = cut
    if copies:
        cost.tally_turns = fresh
    try:
        yield
    finally:
        cost.turns_of, cost.tally_turns = turns_of, tally


def measure(project, until=None, table=None, projects=None):
    out = {}
    for name, copies in (("с_копиями", True), ("без_копий", False)):
        with patched(until, copies):
            kwargs = {"projects": projects} if projects else {}
            report = cost.collect(project, None, table, **kwargs)
        total = cost.zero()
        for item in report["sessions"]:
            total = cost.merge(total, cost.merge(item["main"], item["subs"]))
        out[name] = {"usd": round(total["usd"], 2), "ответов": total["answers"],
                     "разговоров": len(report["sessions"]),
                     "из_других_папок": sum(1 for s in report["sessions"] if not s["own"])}
    return {"проект": os.path.realpath(os.path.expanduser(project)), "до": until, **out}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or {"--help", "-h"} & set(argv):
        print(__doc__)
        return 0 if argv else 1
    until = None
    if "--until" in argv:
        i = argv.index("--until")
        if i + 1 >= len(argv):
            print(__doc__)
            return 1
        until = argv[i + 1].replace("+00:00", "Z")
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    result = measure(args[0], until)
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False))
    else:
        a, b = result["с_копиями"], result["без_копий"]
        print(f"{result['проект']}" + (f" (до {until})" if until else ""))
        print(f"  с копиями: ${a['usd']}, ответов {a['ответов']}")
        print(f"  без копий: ${b['usd']}, ответов {b['ответов']}, разговоров {b['разговоров']} "
              f"(из других папок {b['из_других_папок']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
