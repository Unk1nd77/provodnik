#!/usr/bin/env python3
"""В6 «наблюдатель»: по оценкам ночных прогонов и журналу оград — предложения к уставу (factory.json) и очереди.

  observe.py [--rows <ночи.jsonl>] [--fences <журнал.jsonl>] [--date ГГГГ-ММ-ДД] [--tag <метка>] [--fetch] [--print]

Строки ночей (как пишет tools/night.py): verdict, rounds (круги), usd против forecast (вилка),
alarms (сигналы), audit («чисто»/«брак»), stop, window. Без --rows — последние строки веток night/*
(своих и origin) и docs/runs/night.jsonl, по одной на id. Пробы (id …-test, planted) не считаются.
С --fetch перед чтением веток — git fetch origin night/* (timeout 60, без запроса пароля); сбой — строка
«ветки не обновлены: <причина>» в отчёте, разбор идёт по тому, что есть.
Журнал оград — ~/.claude/provodnik/fences.jsonl (scripts/hooks/fences.py).

Пишет только docs/runs/observer-<дата>[-<метка>].md (с --print — только на экран); метка — буквы, цифры, «-». Устав и очередь не правит:
каждое предложение — с доводом из данных, принимает человек.
Код выхода: 0 — записано (или предложений нет), 2 — ошибка входа.
"""
import datetime
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LEDGER = os.path.join("docs", "runs", "night.jsonl")
CHARTER = "factory.json"
OUT = os.path.join(ROOT, "docs", "runs")  # куда пишется отчёт; тесты подставляют временную папку
OFTEN = 20  # отказов одного правила — повод проверить, не мешает ли оно обычной работе


def read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError as error:
                    raise ValueError(f"{path}:{number}: не JSON ({error})") from error
    return rows


def last_per_id(rows):
    """Одна строка на прогон: последняя с этим id (журнал дописывается, ветки повторяют main)."""
    out = {}
    for row in rows:
        if isinstance(row, dict) and row.get("id"):
            out[row["id"]] = row
    return sorted(out.values(), key=lambda r: str(r.get("date") or ""))


def branch_rows(root=ROOT):
    """Последние строки журнала ночей с веток night/* (свои и origin) и из рабочей папки."""
    rows = []
    try:
        rows += read_jsonl(os.path.join(root, LEDGER))
    except (OSError, ValueError):
        pass
    try:
        refs = subprocess.run(["git", "for-each-ref", "--format=%(refname)", "refs/heads/night/", "refs/remotes/"],
                              cwd=root, capture_output=True, text=True, timeout=30).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        refs = []  # веток не видно — разбор идёт по рабочей папке
    for ref in refs:
        if "/night/" not in ref:
            continue
        try:
            text = subprocess.run(["git", "show", f"{ref}:{LEDGER}"], cwd=root, capture_output=True, text=True,
                                  timeout=30).stdout
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in text.splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return last_per_id(rows)


def fetch_branches(root=ROOT):
    """git fetch веток night/*. Возвращает None при успехе, иначе причину сбоя (разбор идёт по тому, что есть)."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    try:
        done = subprocess.run(["git", "fetch", "origin", "+refs/heads/night/*:refs/remotes/origin/night/*"],
                              cwd=root, capture_output=True, text=True, timeout=60, env=env)
    except subprocess.TimeoutExpired:
        return "git fetch не уложился в 60 с"
    except OSError as error:
        return f"git fetch не запустился ({error})"
    if done.returncode != 0:
        lines = (done.stderr or "").strip().splitlines()
        return lines[-1] if lines else f"git fetch вернул код {done.returncode}"
    return None


def mark_repeats(rows):
    """То же правило, что tools/night.py mark_repeats: вторая строка с той же задачей — повтор (repeat = id первой),
    «потолок» и «очередь пуста» не в счёт. Повтор не считается прогоном, но сам — повод для предложения."""
    first = {}
    for row in rows:
        task = row.get("task")
        if not task or row.get("verdict") in ("потолок", "очередь пуста"):
            continue
        if task in first:
            row["repeat"] = first[task]
        else:
            first[task] = row.get("id", "")
    return rows


def is_probe(row):
    import price  # одно определение пробы на всю оболочку
    return price.is_probe(row)


def charter(root=ROOT):
    try:
        with open(os.path.join(root, CHARTER), encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def fork_of(row):
    forecast = row.get("forecast") or {}
    low, high = forecast.get("low"), forecast.get("high")
    if isinstance(low, (int, float)) and isinstance(high, (int, float)) and 0 <= low <= high:
        return low, high
    return None


def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def propose(rows, fence_rows, data):
    """Предложения: (куда, что предложить, довод). Ничего не меняет."""
    out = []
    every = mark_repeats([dict(r) for r in rows if not is_probe(r)])
    runs = [r for r in every if not r.get("repeat")]
    n = len(runs)
    night = data.get("night") if isinstance(data.get("night"), dict) else {}
    cap = night.get("cap") if isinstance(night.get("cap"), dict) else {}

    priced = [(r, fork_of(r)) for r in runs if fork_of(r) and isinstance(r.get("usd"), (int, float))]
    above = [r for r, (low, high) in priced if r["usd"] > high]
    below = [r for r, (low, high) in priced if r["usd"] < low]
    if len(priced) >= 2 and len(above) * 2 >= len(priced):
        top = max(r["usd"] for r in above)
        out.append(("вилка (price.py spread)", f"вилка занижена: {len(above)} из {len(priced)} выше — поднять верх "
                    f"хотя бы до ${top:.2f} или брать вилку по ночам, а не по В1",
                    ", ".join(f"{r['id']} ${r['usd']:.2f}" for r in above)))
    if len(priced) >= 2 and len(below) * 2 >= len(priced):
        low = min(r["usd"] for r in below)
        out.append(("вилка (price.py spread)", f"вилка завышена: {len(below)} из {len(priced)} ниже — опустить низ "
                    f"до ${low:.2f}", ", ".join(f"{r['id']} ${r['usd']:.2f}" for r in below)))
    unnamed = [r for r in runs if isinstance(r.get("usd"), (int, float)) and not fork_of(r)]
    if unnamed:
        out.append(("factory.json → night", f"вилка не названа до работы у {len(unnamed)} из {n} прогонов — "
                    "Ц2 их не считает", ", ".join(r["id"] for r in unnamed)))

    limit = cap.get("rounds")
    if isinstance(limit, (int, float)) and limit > 0:
        full = [r for r in runs if len(r.get("rounds") or []) >= limit]
        if full and len(full) * 3 >= n:
            out.append(("factory.json → night.cap.rounds / очередь", f"до последнего круга ({limit:g}) дошли "
                        f"{len(full)} из {n} — дробить задачи очереди или поднять rounds",
                        ", ".join(r["id"] for r in full)))

    failed = [r for r in runs if r.get("verdict") not in ("принять", None, "")]
    if failed:
        out.append(("очередь", f"не приняты {len(failed)} из {n}: переформулировать или разбить задачу",
                    ", ".join(f"{r['id']} ({r.get('verdict')}: {r.get('stop') or 'без причины'})" for r in failed)))

    stop_at = cap.get("stop_at_percent")
    tight = [r for r in runs if isinstance(stop_at, (int, float)) and r.get("verdict") == "потолок"]
    if tight:
        out.append(("factory.json → night.cap", f"потолок окна остановил {len(tight)} из {n} — ставить ночь на "
                    f"начало окна или снизить объём задачи (стоп при {stop_at:g} %)",
                    ", ".join(r["id"] for r in tight)))

    kinds = {}
    for r in runs:
        for alarm in r.get("alarms") or []:
            kinds.setdefault(alarm.get("kind") or "?", []).append(r["id"])
    for kind, ids in sorted(kinds.items()):
        out.append(("factory.json → night.signals", f"сигнал «{kind}» в настоящих прогонах: {len(ids)} — разобрать "
                    "находку; ложная тревога — сузить правило в scripts/alarms.py", ", ".join(ids)))

    defect = [r for r in runs if str(r.get("audit", "")).startswith("брак")]
    audited = [r for r in runs if r.get("audit") and r.get("audit") != "нет"]
    missed = [r for r in defect if r.get("verdict") == "принять"]
    if missed:
        out.append(("factory.json → night.acceptance", f"приёмщик принял, а аудит нашёл брак: {len(missed)} из "
                    f"{len([r for r in audited if r.get('verdict') == 'принять'])} принятых с аудитом — до «принять» "
                    "проверять сам новый тест подменой: он должен падать на базе (код до правки) и на мутанте "
                    "изменённых строк (tools/measure_mutants.py по файлу задачи); тест, зелёный при сломанном коде, "
                    "— «вернуть» с этой причиной", ", ".join(r["id"] for r in missed)))
    if defect:
        out.append(("очередь", f"аудит нашёл брак в {len(defect)} из {len(audited)} — задача на починку в очередь "
                    "и сценарий приёмки на этот случай", ", ".join(r["id"] for r in defect)))

    repeats = {}
    for r in every:
        if r.get("repeat"):
            repeats.setdefault(r["repeat"], [r["repeat"]]).append(r["id"])
    for ids in repeats.values():
        out.append(("очередь", f"задача шла {len(ids)} {plural(len(ids), 'раз', 'раза', 'раз')} — вычеркнуть "
                    "сделанное из очереди до запуска", ", ".join(ids)))

    out += propose_fences(fence_rows, n)
    return out


def propose_fences(fence_rows, runs):
    sys.path.insert(0, os.path.join(HERE, "hooks"))
    import fences
    if not fence_rows:
        return []
    out = []
    idle = fences.unused(fence_rows)
    if idle:
        out.append(("factory.json → fences", f"правил не сработало ни разу: {len(idle)} из {len(fences.RULES)} "
                    f"за {len(fence_rows)} решений журнала и {runs} {plural(runs, 'прогон', 'прогона', 'прогонов')} "
                    "— разобрать: редкое правило может стеречь редкую беду", ", ".join(idle)))
    counts = fences.counts(fence_rows)
    for (rule, decision), count in sorted(counts.items(), key=lambda kv: -kv[1]):
        if decision in ("deny", "ask", "block") and count >= OFTEN and rule != "прочее":
            out.append(("factory.json → fences", f"правило «{rule}» дало {decision} {count} раз — проверить, не "
                        "мешает ли обычной работе", fences.RULES.get(rule, ("", "", rule))[2]))
    other = sum(c for (rule, decision), c in counts.items() if rule == "прочее")
    if other:
        out.append(("scripts/hooks/fences.py → RULES", f"решений без имени правила («прочее»): {other} — дать им "
                    "подпись, иначе их не посчитать", ""))
    return out


def render(found, day, rows, fence_rows, notes=()):
    every = mark_repeats([dict(r) for r in rows if not is_probe(r)])
    runs = [r for r in every if not r.get("repeat")]
    lines = [f"# Наблюдатель {day}: предложения к уставу и очереди", "",
             f"Прогонов ночи: {len(runs)} (проб не считали: {len(rows) - len(every)}, повторов: "
             f"{len(every) - len(runs)}); решений оград: {len(fence_rows)}.",
             "Это предложения: устав (factory.json) и очередь не правились. Принимает человек.", ""]
    if notes:
        lines[5:5] = [*notes, ""]
    if not found:
        lines.append("Предложений нет: данные не дают довода менять устав или очередь.")
    for number, (where, what, why) in enumerate(found, 1):
        lines.append(f"{number}. **{where}** — {what}." + (f" Довод: {why}." if why else ""))
    return "\n".join(lines) + "\n"


def main(argv):
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    opts = {"--rows": None, "--fences": None, "--date": datetime.date.today().isoformat(), "--tag": ""}
    show = "--print" in argv
    fetch = "--fetch" in argv
    args = [a for a in argv if a not in ("--print", "--fetch")]
    while args:
        key = args.pop(0)
        if key not in opts or not args:
            print(f"Не сделано: непонятный ключ {key}" if key not in opts else f"Не сделано: {key} ждёт значение")
            return 2
        opts[key] = args.pop(0)
    try:
        datetime.date.fromisoformat(opts["--date"])
    except ValueError:
        print(f"Не сделано: --date ждёт ГГГГ-ММ-ДД, а не {opts['--date']}")
        return 2
    if opts["--tag"] and not re.fullmatch(r"[\w-]+", opts["--tag"]):
        print(f"Не сделано: --tag — буквы, цифры и «-», а не {opts['--tag']}")
        return 2
    notes = []
    if fetch and opts["--rows"] is None:  # ветки читает только branch_rows
        reason = fetch_branches()
        if reason:
            notes.append(f"ветки не обновлены: {reason}")
    try:
        rows = last_per_id(read_jsonl(opts["--rows"])) if opts["--rows"] else branch_rows()
        if opts["--fences"]:
            fence_rows = read_jsonl(opts["--fences"])
        else:
            sys.path.insert(0, os.path.join(HERE, "hooks"))
            import fences
            fence_rows = fences.load()
    except (OSError, ValueError) as error:
        print(f"Не сделано: {error}")
        return 2
    text = render(propose(rows, fence_rows, charter()), opts["--date"], rows, fence_rows, notes)
    if show:
        print(text, end="")
        return 0
    tag = f"-{opts['--tag']}" if opts["--tag"] else ""
    target = os.path.join(OUT, f"observer-{opts['--date']}{tag}.md")
    with open(target, "w", encoding="utf-8") as handle:
        handle.write(text)
    print(text, end="")
    shown = os.path.relpath(target, ROOT) if target.startswith(ROOT + os.sep) else target
    print(f"\nЗаписано: {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
