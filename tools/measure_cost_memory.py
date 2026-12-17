#!/usr/bin/env python3
"""Пик памяти cost.py на одной записи разговора — чтобы цифру из коммита можно было повторить.

Запуск:  python3 tools/measure_cost_memory.py <запись.jsonl> [--project <папка>] [--old]

Считает расход записи так же, как cost.session (с её субагентами), и печатает итог счёта и пик RSS
процесса в МБ (resource.getrusage). --project — считать только ходы с путём этой папки (как для
разговора из другой папки); без него — всю запись. --old — прежний счёт через trace.parse, с выводами
инструментов в памяти: для сравнения «до / после». Каждый замер — отдельный запуск: пик RSS за весь процесс.
Ничего не меняет и никуда не отправляет. 215d8ab: запись 394 МБ — 226 МБ (--old) → 56 МБ.
"""
import json
import os
import resource
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import cost  # noqa: E402

tracing = cost.tracing


def old_session(path, table, found):
    """Счёт до 215d8ab: trace.parse держит выводы инструментов, путь ищется в json входа вызова."""
    def touches(turn):
        return any(found.search(json.dumps(tool["input"], ensure_ascii=False)) for tool in turn["tools"])
    keep = (lambda turn: True) if found is None else touches
    seen, unpriced = set(), set()
    main, _, _ = cost.tally_turns(tracing.parse(path), None, table, unpriced, keep, seen)
    subs = cost.zero()
    for _, sub in tracing.subagents(path):
        if found is not None and not cost.mentions(sub, found):
            continue
        subs = cost.merge(subs, cost.tally_turns(tracing.parse(sub), None, table, unpriced, keep, seen)[0])
    return main, subs


def peak_mb():
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / 2 ** 20 if sys.platform == "darwin" else peak / 2 ** 10  # macOS — байты, Linux — КБ


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or {"--help", "-h"} & set(argv):
        print(__doc__)
        return 0 if argv else 1
    old = "--old" in argv
    project = None
    if "--project" in argv:
        i = argv.index("--project")
        if i + 1 >= len(argv):
            print(__doc__)
            return 1
        project = argv[i + 1]
        del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    path = args[0]
    if not os.path.exists(path):
        print(f"measure_cost_memory: нет такого файла: {path}", file=sys.stderr)
        return 2
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        print(f"measure_cost_memory: не читается как файл: {path}", file=sys.stderr)
        return 2
    table = tracing.prices(tracing.config())
    found = cost.pattern_for(project) if project else None
    if old:
        main_acc, subs = old_session(path, table, found)
    else:
        item = cost.session(path, None, table, set(), set(), found)
        main_acc, subs = item["main"], item["subs"]
    print(json.dumps({"способ": "trace.parse (до 215d8ab)" if old else "cost.turns_of",
                      "размер_МБ": round(os.path.getsize(path) / 2 ** 20, 1),
                      "ответов": main_acc["answers"] + subs["answers"],
                      "токены": cost.merge(main_acc, subs)["tokens"],
                      "usd": round(main_acc["usd"] + subs["usd"], 6),
                      "пик_RSS_МБ": round(peak_mb(), 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
