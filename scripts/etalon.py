#!/usr/bin/env python3
"""Эталон стека: чем каждую работу делают сегодня. Данные с датой и источником, не память.

  etalon.py list [слово]         # строки эталона (с отбором по слову)
  etalon.py find <eco:пакет>     # в какой строке пакет: нынешний стандарт или уже заменён
  etalon.py stale                # строки старше 90 дней — считаются непроверенными
  etalon.py check                # целы ли данные
  etalon.py put < строка.json    # добавить или обновить строку (по полю id)

Строка: id, job (работа простыми словами), now (чем делают сегодня), was (чем делали
раньше), why (одной фразой, почему сменилось), not_when (когда стандарт не нужен),
checked (дата проверки), sources (ссылки, не меньше двух). Пакеты пишутся как
pypi:имя, npm:имя, cargo:имя; не пакет (сервис, приём) — обычным словом.

Строку пишет разведчик по итогам проверки в сети. Строка без двух ссылок и даты
не принимается: эталон по памяти хуже, чем его отсутствие.
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "etalon", "stack.json")
STALE_DAYS = 90


def load():
    try:
        with open(PATH) as handle:
            return json.load(handle).get("rows") or []
    except (OSError, ValueError):
        return []


def many(value):
    """Поле «чем делают» бывает списком пакетов или одной фразой — дальше везде список."""
    return [value] if isinstance(value, str) else list(value or [])


def mentions(value, key):
    """Назван ли пакет «eco:имя» в поле now или was: элементом списка или словом фразы.

    Во фразе пакет пишется как pypi:имя или просто имя; подстрока (pypi:pkg в pypi:pkg-extra) — не пакет.
    """
    name = key.split(":")[-1]
    for text in many(value):
        if text == key or key in re.split(r"[\s,;()«»]+", text) or name in re.split(r"[\s,;()«»]+", text):
            return True
    return False


def age_days(row):
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(row.get("checked", ""))).days
    except ValueError:
        return 10 ** 6


def problems(row):
    found = []
    if not re.fullmatch(r"[a-z0-9-]+", row.get("id", "")):
        found.append("id — латиницей через дефис")
    for key in ("job", "why"):
        if not str(row.get(key, "")).strip():
            found.append(f"нет поля {key}")
    if not row.get("now"):
        found.append("пустое поле now")
    if age_days(row) > 10 ** 5:
        found.append("checked — дата вида ГГГГ-ММ-ДД")
    links = [s for s in row.get("sources") or [] if str(s).startswith("http")]
    if len(links) < 2:
        found.append("нужно не меньше двух ссылок в sources")
    return found


def show(row):
    old = age_days(row) > STALE_DAYS
    print(f"{row['id']}  —  {row['job']}" + ("   [НЕ ПРОВЕРЕНО: старше 90 дней]" if old else ""))
    print(f"    сегодня: {', '.join(many(row['now']))}")
    if row.get("was"):
        print(f"    раньше:  {', '.join(many(row['was']))}")
    print(f"    почему:  {row['why']}")
    if row.get("not_when"):
        print(f"    не нужно, когда: {row['not_when']}")
    print(f"    проверено {row['checked']}: {'  '.join(row.get('sources', []))}")


def main():
    args = sys.argv[1:]
    mode = args[0] if args else ""
    rows = load()
    if mode == "list":
        word = args[1].lower() if len(args) > 1 else ""
        picked = [r for r in rows if word in json.dumps(r, ensure_ascii=False).lower()]
        for row in picked:
            show(row)
        print(f"\nСтрок: {len(picked)} из {len(rows)}. Нет нужной работы — её ищет разведчик и дописывает.")
    elif mode == "find" and len(args) > 1:
        hits = [(k, r) for r in rows for k in ("now", "was")
                if mentions(r.get(k), args[1])]
        for kind, row in hits:
            print("НЫНЕШНИЙ СТАНДАРТ" if kind == "now" else "УЖЕ ЗАМЕНЁН")
            show(row)
        if not hits:
            print(f"{args[1]}: в эталоне нет. Это не оценка — строку ещё никто не проверял.")
    elif mode == "stale":
        old = [r for r in rows if age_days(r) > STALE_DAYS]
        for row in old:
            print(f"{row['id']} — проверено {row['checked']}")
        print(f"Устарело строк: {len(old)} из {len(rows)}")
    elif mode == "check":
        bad = [(r.get("id", "?"), p) for r in rows for p in problems(r)]
        ids = [r.get("id") for r in rows]
        bad += [(i, "повтор id") for i in set(ids) if ids.count(i) > 1]
        for ident, problem in bad:
            print(f"{ident}: {problem}")
        print(f"Строк: {len(rows)}, замечаний: {len(bad)}")
        return 1 if bad else 0
    elif mode == "put":
        try:
            if len(sys.argv) > 2:          # строку дали прямо в команде
                new = json.loads(sys.argv[2])
            elif sys.stdin.isatty():       # ни файла, ни строки: не ждать ввода молча
                raise ValueError
            else:
                new = json.load(sys.stdin)
        except ValueError:
            print("На вход нужен JSON: одна строка или список строк.")
            return 1
        new = new if isinstance(new, list) else [new]
        bad = [(r.get("id", "?"), p) for r in new for p in problems(r)]
        if bad:
            for ident, problem in bad:
                print(f"{ident}: {problem}")
            print("Ничего не записано.")
            return 1
        merged = {r["id"]: r for r in rows}
        merged.update({r["id"]: r for r in new})
        os.makedirs(os.path.dirname(PATH), exist_ok=True)
        with open(PATH, "w") as handle:
            json.dump({"rows": sorted(merged.values(), key=lambda r: r["id"])}, handle,
                      ensure_ascii=False, indent=1)
            handle.write("\n")
        print(f"Записано строк: {len(new)}; всего в эталоне: {len(merged)}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
