#!/usr/bin/env python3
"""Цель Ц2 «Цена держится»: на последних N задачах факт расхода внутри названной до работы вилки.

  price.py check <задачи.jsonl> [--last 20] [--need 16]   сколько из последних N внутри вилки
  price.py spread <задачи.jsonl> [--last 20] [--need 16]  какая вилка удержала бы need из N (подсказка, не цель)

Задача — строка JSON: usd (факт, доллары по ценам API), date (для порядка) и вилка, названная ДО работы:
  "forecast": {"low": 0.5, "high": 2.0, "named": "2026-12-14T10:00"}
Вилку называют до первого шага задачи; «named» позже «date» — вилка задним числом, она не считается.
Задача без вилки — не «внутри»: цель меряет, держится ли названная цена, а не расход сам по себе.
Ничего не меняет и никуда не отправляет. Код выхода check: 0 — цель достигнута, 1 — нет, 2 — ошибка входа.
"""
import json
import sys

LAST, NEED = 20, 16


def load(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError as error:
                    raise ValueError(f"{path}:{number}: не JSON ({error})") from error
    return load_rows(rows)


def load_rows(rows):
    """Задачи по порядку начала: «последние N» — по дате, а не по месту в файле."""
    return sorted(rows, key=lambda r: str(r.get("date") or ""))


def fork(row):
    """(low, high) названной вилки или причина, почему её нет."""
    f = row.get("forecast")
    if not isinstance(f, dict):
        return None, "вилку не называли"
    low, high = f.get("low"), f.get("high")
    if not all(isinstance(v, (int, float)) for v in (low, high)) or low < 0 or high < low:
        return None, "вилка без чисел low ≤ high"
    if f.get("named") and row.get("date") and str(f["named"]) > str(row["date"]):
        return None, "вилка названа после начала работы"
    return (float(low), float(high)), ""


def check(rows, last=LAST, need=NEED):
    """{'inside', 'total', 'need', 'rows': [(задача, usd, вилка, итог)]} по последним last задачам."""
    out = []
    for row in rows[-last:]:
        usd = row.get("usd")
        name = row.get("words") or row.get("task") or str(row.get("n", "?"))
        bounds, why = fork(row)
        if not isinstance(usd, (int, float)):
            out.append((name, None, bounds, "нет факта расхода"))
        elif bounds is None:
            out.append((name, usd, None, why))
        elif bounds[0] <= usd <= bounds[1]:
            out.append((name, usd, bounds, "внутри"))
        else:
            out.append((name, usd, bounds, "выше" if usd > bounds[1] else "ниже"))
    inside = sum(1 for r in out if r[3] == "внутри")
    return {"inside": inside, "total": len(out), "need": need, "rows": out}


def spread(rows, last=LAST, need=NEED):
    """Самая узкая вилка из фактов, которая накрыла бы need из последних last задач (по прошлому, не обещание)."""
    facts = sorted(r["usd"] for r in rows[-last:] if isinstance(r.get("usd"), (int, float)))
    if len(facts) < need:
        return None
    best = min(range(len(facts) - need + 1), key=lambda i: facts[i + need - 1] - facts[i])
    return facts[best], facts[best + need - 1], facts


def options(args):
    opts, rest = {"last": LAST, "need": NEED}, []
    it = iter(args)
    for arg in it:
        if arg in ("--last", "--need"):
            value = next(it, "")
            if not value.isdigit() or int(value) < 1:
                raise ValueError(f"{arg} ждёт число больше нуля")
            opts[arg[2:]] = int(value)
        else:
            rest.append(arg)
    return opts, rest


def main(argv):
    if len(argv) < 2 or argv[0] not in ("check", "spread"):
        print(__doc__)
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    try:
        opts, rest = options(argv[1:])
        rows = load(rest[0])
    except (ValueError, OSError, IndexError) as error:
        print(f"Не сделано: {error}")
        return 2
    if argv[0] == "spread":
        found = spread(rows, opts["last"], opts["need"])
        if not found:
            print(f"фактов меньше {opts['need']} — вилку не из чего подсказать")
            return 1
        low, high, facts = found
        print(f"по {len(facts)} последним задачам {opts['need']} уложились бы в ${low:.2f}–${high:.2f}; "
              f"медиана ${facts[len(facts) // 2]:.2f}. Это прошлое, а не вилка: вилку называют до работы.")
        return 0
    result = check(rows, opts["last"], opts["need"])
    for name, usd, bounds, verdict in result["rows"]:
        fact = f"${usd:.2f}" if isinstance(usd, (int, float)) else "—"
        named = f"${bounds[0]:.2f}–${bounds[1]:.2f}" if bounds else "—"
        print(f"{fact:>8}  {named:>15}  {verdict:<32} {str(name)[:70]}")
    ok = result["total"] >= opts["last"] and result["inside"] >= opts["need"]
    print(f"\nЦ2: {result['inside']} из последних {result['total']} внутри вилки (нужно ≥ {opts['need']} из "
          f"{opts['last']}) — {'достигнута' if ok else 'не достигнута'}.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
