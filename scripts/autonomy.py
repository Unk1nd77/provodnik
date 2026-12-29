#!/usr/bin/env python3
"""Калибровка автономии: сколько контроля человека нужно классу задач.

  autonomy.py state [--class К] [--need 59] [--every 10] [--json] [файл.jsonl ...]
  autonomy.py streak [--need 59] [--json] [файл.jsonl ...]   — счётчик Ц1 по всем классам
  autonomy.py report [--need 59] [файл.jsonl ...]            — строка на класс для ночного свода

Источники по умолчанию — docs/runs/v1-results.jsonl (задачи В1, из main) и ночи так же, как их считает
`night.py runs --jsonl`: журнал main и ветки night/* (свои и origin), без проб, подложек и повторов задачи.
Ветки облака видны после `git fetch origin '+refs/heads/night/*:refs/remotes/origin/night/*'`.
У записи `verdict` («принять» / «вернуть»), `audit` теневого аудита («чисто» / «брак»), `date`,
`n` (задача) или `id` (ночь), необязательные `class` (по умолчанию «правка скрипта» — класс задач В1
и ночей) и `planted`. Ночь без поля `audit` — принятое без аудита.

Правило (ROADMAP, В4):
  - класс, у которого `need` принятых подряд прошли теневой аудит без находок, переходит
    на выборочный контроль: человек читает 1 задачу из `every`;
  - любая находка (аудит «брак», в том числе поздняя — отдельной записью) возвращает класс
    на полный контроль, и счёт подряд начинается с нуля.
Подложенные задачи (`planted`) — проверка судьи, а не работа класса: в счёт не идут.
Принятое без теневого аудита счёт не двигает и не сбрасывает: о нём ничего не известно.
«Чисто» без разбора — тоже: в серию идёт только аудит, в тексте которого названы проверенные файлы кода
(В1: у 9 из 15 аудитов в файле остался лишь ответ хуку и строка «ИТОГ»). Текст аудита — поле
`audit_text`, иначе файл `audit_file` (путь от корня репозитория), иначе для задачи В1 —
docs/runs/v1-audits/audit-t<n>.md. Серия «по записи» (все «чисто») показывается рядом, правило её не берёт.
`need` по умолчанию 59: 0 находок из 59 — брак < 5 % с уверенностью 95 % (Ц1).
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(ROOT, "docs", "runs", "v1-results.jsonl")
NIGHT = os.path.join(ROOT, "docs", "runs", "night.jsonl")
AUDITS = os.path.join(ROOT, "docs", "runs", "v1-audits")
CODE = re.compile(r"[\w./-]+\.(?:py|js|ts|sh|toml|json)\b")
DEFAULT_CLASS = "правка скрипта"
NEED = 59
EVERY = 10
FULL, SAMPLE = "полный", "выборочный"


def load(paths, skipped=None):
    """Записи из JSONL. Строка, которая не JSON-объект, пропускается; в список skipped, если он дан,
    попадает её место «файл:номер»."""
    records = []
    for path in paths:
        with open(path, "rb") as f:  # по строке: обрыв посреди буквы портит одну строку, а не весь файл
            for number, line in enumerate(f, 1):
                try:
                    text = line.decode("utf-8")
                    if not text.strip():
                        continue
                    record = json.loads(text)
                except ValueError:
                    record = None
                if isinstance(record, dict):
                    records.append(record)
                elif skipped is not None:
                    skipped.append(f"{path}:{number}")
    return records


def sources():
    return [p for p in (RESULTS, NIGHT) if os.path.exists(p)]


def night_rows(root=None):
    """Ночи для Ц1 — тот же источник, что у `night.py runs --jsonl` (night.ledger_rows): журнал docs/runs/night.jsonl
    папки root и последняя строка каждой ветки night/* (своей и origin), одна строка на ночь, без проб и подложек,
    повтор задачи — по первому прогону. Строка ночи живёт на своей ветке до слияния: без веток принятая ночь
    с теневым аудитом в серию не попала бы. Вне git — только файл. По умолчанию root — корень оболочки."""
    tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
    sys.path.insert(0, tools)
    try:
        import night
    finally:
        sys.path.remove(tools)
    return night.ledger_rows(root or ROOT)


def default_records(skipped=None):
    """Записи по умолчанию: задачи В1 из рабочей папки (RESULTS) и ночи с веток (night_rows)."""
    return (load([RESULTS], skipped) if os.path.exists(RESULTS) else []) + night_rows()


def ref(record):
    if record.get("n") is not None:
        return f"задача {record['n']}"
    return f"ночь {record.get('id', '—')}"


def audit_text(record):
    if record.get("audit_text"):
        return record["audit_text"]
    path = record.get("audit_file")
    if not path and isinstance(record.get("n"), int):
        path = os.path.join(AUDITS, f"audit-t{record['n']:02d}.md")
    if path:
        path = path if os.path.isabs(path) else os.path.join(ROOT, path)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                return f.read()
    return ""


def reviewed(text):
    """Аудит с разбором: вне строк «ИТОГ» назван хотя бы один проверенный файл кода.

    Текст — весь, что собран у аудитора: старый формат (одно последнее сообщение) или новый (все сообщения
    подряд, runner.audit_answer). Вердикт записи (поле audit) — последний «ИТОГ», его ставит тот, кто пишет строку."""
    body = re.sub(r"(?m)^\s*ИТОГ:.*$", "", text or "")
    return bool(CODE.search(body))


def klass(record):
    return record.get("class") or DEFAULT_CLASS


def last_runs(records):
    """Перегон задачи (`v1.py run --again`) заменяет прежний прогон: из записей одной задачи (класс и `n`) с вердиктом
    остаётся последняя по файлу (как у v1.latest), прежние строки в файле живут. Поздняя находка — запись
    без вердикта — не прогон и остаётся. Ночи (без `n`) не трогаются: повторы отсеяны в night_rows."""
    run = lambda r: isinstance(r.get("n"), int) and r.get("verdict")  # noqa: E731
    last = {(klass(r), r["n"]): i for i, r in enumerate(records) if run(r)}
    return [r for i, r in enumerate(records) if not run(r) or last[(klass(r), r["n"])] == i]


def state(records, cls=DEFAULT_CLASS, need=NEED, every=EVERY):
    """Счёт подряд, режим контроля и нужно ли человеку читать следующую принятую задачу."""
    mine = [r for r in last_runs(records) if klass(r) == cls and not r.get("planted")]
    mine.sort(key=lambda r: (r.get("date") or "", r.get("n") if isinstance(r.get("n"), int) else 0))
    streak, recorded, thin, unaudited, findings, last = 0, 0, 0, 0, 0, None
    for r in mine:
        if r.get("audit") == "брак":  # находка сбрасывает и без разбора: осторожность дешевле
            streak, recorded, findings, last = 0, 0, findings + 1, r
        elif r.get("verdict") != "принять":
            continue
        elif r.get("audit") == "чисто":
            recorded += 1
            if reviewed(audit_text(r)):
                streak += 1
            else:
                thin += 1
        else:
            unaudited += 1
    mode = SAMPLE if streak >= need else FULL
    # В выборочном режиме читается каждая every-я принятая задача после перехода.
    read_next = mode == FULL or (streak - need + 1) % every == 0
    return {"class": cls, "streak": streak, "recorded": recorded, "need": need, "every": every, "mode": mode,
            "read_next": read_next, "findings": findings, "unaudited": unaudited, "thin": thin,
            "last_finding": ({"n": last.get("n"), "ref": ref(last), "date": last.get("date")} if last else None)}


def say(st):
    lines = [f"Класс «{st['class']}»: принято подряд без находок {st['recorded']} из {st['need']} по записи, "
             f"{st['streak']} из {st['need']} по аудитам с разбором."]
    if st["mode"] == FULL:
        lines.append("Контроль: полный — каждую принятую задачу читает человек.")
    else:
        lines.append(f"Контроль: выборочный — человек читает 1 задачу из {st['every']}; "
                     f"следующую {'читать' if st['read_next'] else 'не читать'}.")
    if st["last_finding"]:
        lf = st["last_finding"]
        lines.append(f"Последняя находка: {lf['ref']}, {lf['date']} (всего находок {st['findings']}).")
    if st["thin"]:
        lines.append(f"«Чисто» без разбора: {st['thin']} — в серию не идут.")
    if st["unaudited"]:
        lines.append(f"Принято без теневого аудита: {st['unaudited']} — в счёт не идут.")
    return "\n".join(lines)


def streaks(records, need=NEED):
    """Счётчик Ц1: для каждого класса — принятые подряд без находок и сколько осталось до need."""
    out = []
    for cls in sorted({klass(r) for r in records if not r.get("planted")}):
        st = state(records, cls, need)
        out.append({"class": cls, "streak": st["streak"], "recorded": st["recorded"], "need": need,
                    "left": max(0, need - st["streak"]), "done": st["streak"] >= need})
    return out


def say_streaks(rows):
    if not rows:
        return "Ц1: записей нет."
    lines = []
    for r in rows:
        tail = "Ц1 выполнен" if r["done"] else f"осталось {r['left']}"
        lines.append(f"Ц1, класс «{r['class']}»: принято подряд без находок {r['recorded']} из {r['need']} по записи, "
                     f"{r['streak']} из {r['need']} по аудитам с разбором — {tail}.")
    return "\n".join(lines)


def report(records, need=NEED, every=EVERY):
    """Для ночного свода: по строке на класс — счёт, контроль и что вернуло на полный."""
    classes = sorted({klass(r) for r in records if not r.get("planted")})
    if not classes:
        return "Автономия: записей нет."
    lines = []
    for cls in classes:
        st = state(records, cls, need, every)
        lf = st["last_finding"]
        back = f"на полный вернула находка: {lf['ref']}, {lf['date']}" if lf else "находок не было"
        lines.append(f"Класс «{cls}»: подряд без находок {st['recorded']} из {need} по записи, {st['streak']} "
                     f"из {need} по аудитам с разбором, контроль {st['mode']}; {back}.")
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="autonomy.py", description="Калибровка автономии класса задач")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("state", help="режим контроля класса")
    s.add_argument("files", nargs="*")
    s.add_argument("--class", dest="cls", default=DEFAULT_CLASS)
    s.add_argument("--need", type=int, default=NEED)
    s.add_argument("--every", type=int, default=EVERY)
    s.add_argument("--json", action="store_true")
    c = sub.add_parser("streak", help="счётчик Ц1 по всем классам")
    c.add_argument("files", nargs="*")
    c.add_argument("--need", type=int, default=NEED)
    c.add_argument("--json", action="store_true")
    r = sub.add_parser("report", help="строка на класс для ночного свода")
    r.add_argument("files", nargs="*")
    r.add_argument("--need", type=int, default=NEED)
    a = p.parse_args(argv)
    if a.need < 1:
        print("--need ждёт число больше нуля", file=sys.stderr)
        return 2
    skipped = []
    records = [] if a.files else default_records(skipped)
    for path in a.files:
        try:
            records += load([path], skipped)
        except OSError:
            print(f"Не сделано: {path} не читается")
            return 2
    note = f"пропущено строк: {len(skipped)}" if skipped else ""
    if note and (a.cmd != "streak" or a.json):  # stdout тут разбирают или вставляют в свод: пометка — в stderr
        print(note, file=sys.stderr)
    if a.cmd == "report":
        print(report(records, a.need))
        return 0
    if a.cmd == "streak":
        rows = streaks(records, a.need)
        print(json.dumps(rows, ensure_ascii=False) if a.json else say_streaks(rows))
        if note and not a.json:
            print(note)
        return 0
    st = state(records, a.cls, a.need, a.every)
    print(json.dumps(st, ensure_ascii=False) if a.json else say(st))
    return 0


if __name__ == "__main__":
    sys.exit(main())
