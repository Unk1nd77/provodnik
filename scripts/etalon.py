#!/usr/bin/env python3
"""Эталон стека: чем каждую работу делают сегодня. Данные с датой и источником, не память.

  etalon.py list [слово]         # строки эталона (с отбором по слову)
  etalon.py find <eco:пакет>     # в какой строке пакет: нынешний стандарт или уже заменён;
                                 # и карточка пакета в эталоне технологий (stack_library.py)
  etalon.py versions <проект>    # зависимости проекта против последних версий эталона технологий
  etalon.py stale                # строки старше 90 дней — считаются непроверенными
  etalon.py check                # целы ли данные
  etalon.py put < строка.json    # добавить или обновить строку (по полю id)
  etalon.py solved [слово]       # эталон решений: что уже решали, на чём, что сработало
  etalon.py solve < строка.json  # добавить или обновить решение (по полю id)

Строка: id, job (работа простыми словами), now (чем делают сегодня), was (чем делали
раньше), why (одной фразой, почему сменилось), not_when (когда стандарт не нужен),
checked (дата проверки), sources (ссылки, не меньше двух). Пакеты пишутся как
pypi:имя, npm:имя, cargo:имя; не пакет (сервис, приём) — обычным словом.

Строку пишет разведчик по итогам проверки в сети. Строка без двух ссылок и даты
не принимается: эталон по памяти хуже, чем его отсутствие.

Эталон решений (etalon/solutions.json) — не «чем делают все», а что уже решали в
конкретных проектах: id, task (что решали), project (где), worked (что сработало),
failed (что нет; хотя бы одно из двух не пустое), checked, refs (на чём держится
вывод: commit:<хеш>, run:<путь к записи прогона> или ссылка; не меньше одной);
по желанию why, not_when, sources (ссылки), stack_row (данные строки, перенесённой
из эталона стека). Находки под один проект сюда, а не в stack.json: исполнитель
сверяет с ними свой план, архитектор — с общим эталоном.
"""
import datetime
import json
import os
import re
import sys
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "etalon", "stack.json")
SOLUTIONS = os.path.join(ROOT, "etalon", "solutions.json")
STALE_DAYS = 90
REF = re.compile(r"(commit:[0-9a-f]{7,40}|run:\S+|https?://\S+)")
# Страницы реестров пакетов: показывают, что пакет есть и когда вышел, но не почему
# его выбирают сегодня. Строка только на них — без независимого источника (прогон 4, зам. 5).
REGISTRIES = ("pypi.org", "npmjs.com", "npmjs.org", "crates.io", "pkg.go.dev", "hex.pm",
              "rubygems.org", "packagist.org", "nuget.org")


def is_registry(url):
    host = (urlparse(str(url)).hostname or "").lower()
    return any(host == r or host.endswith("." + r) for r in REGISTRIES)


def load(path=None):
    try:
        with open(path or PATH) as handle:
            rows = json.load(handle).get("rows") or []
        return rows if isinstance(rows, list) else []
    except (OSError, ValueError, AttributeError):
        return []


def load_solutions():
    return load(SOLUTIONS)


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
    elif all(is_registry(s) for s in links):
        found.append("нет независимого источника: все ссылки — страницы реестров пакетов")
    return found


def solution_problems(row):
    """Чего не хватает строке эталона решений, чтобы на неё можно было опереться."""
    found = []
    if not re.fullmatch(r"[a-z0-9-]+", str(row.get("id", ""))):
        found.append("id — латиницей через дефис")
    for key in ("task", "project"):
        if not str(row.get(key, "")).strip():
            found.append(f"нет поля {key}")
    outcome = [str(x).strip() for key in ("worked", "failed") for x in many(row.get(key))]
    if not any(outcome):
        found.append("пусты и worked, и failed: неясно, чем кончилось")
    if age_days(row) > 10 ** 5:
        found.append("checked — дата вида ГГГГ-ММ-ДД")
    refs = row.get("refs")
    refs = refs if isinstance(refs, list) else []
    if not refs:
        found.append("нужна хотя бы одна ссылка в refs: commit:<хеш>, run:<путь> или http")
    found += [f"refs: «{r}» — не commit:<хеш>, не run:<путь> и не ссылка"
              for r in refs if not REF.fullmatch(str(r))]
    sources = row.get("sources") or []
    found += [f"sources: «{s}» — не ссылка" for s in sources if not str(s).startswith("http")]
    return found


def check_all(rows, solved):
    """Замечания по обоим файлам: строки, повторы id, одна работа в двух эталонах сразу."""
    bad = [(r.get("id", "?"), p) for r in rows for p in problems(r)]
    bad += [(r.get("id", "?"), "решение: " + p) for r in solved for p in solution_problems(r)]
    for kind, group in (("повтор id", rows), ("повтор id в решениях", solved)):
        ids = [r.get("id") for r in group]
        bad += [(i, kind) for i in sorted(set(ids), key=str) if ids.count(i) > 1]
    both = {r.get("id") for r in rows} & {r.get("id") for r in solved}
    bad += [(i, "id и в stack.json, и в solutions.json") for i in sorted(both, key=str)]
    return bad


def read_new(args):
    """Строки для put/solve: из аргумента команды или из stdin. None — не JSON."""
    try:
        if len(args) > 1:              # строку дали прямо в команде
            new = json.loads(args[1])
        elif sys.stdin.isatty():       # ни файла, ни строки: не ждать ввода молча
            return None
        else:
            new = json.load(sys.stdin)
    except ValueError:
        return None
    return new if isinstance(new, list) else [new]


def save(path, rows, new):
    merged = {r["id"]: r for r in rows}
    merged.update({r["id"]: r for r in new})
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as handle:
        json.dump({"rows": sorted(merged.values(), key=lambda r: r["id"])}, handle,
                  ensure_ascii=False, indent=1)
        handle.write("\n")
    return len(merged)


def show_solution(row):
    print(f"{row['id']}  —  {row['task']}  [{row['project']}]")
    if many(row.get("worked")):
        print(f"    сработало:    {'; '.join(many(row['worked']))}")
    if many(row.get("failed")):
        print(f"    не сработало: {'; '.join(many(row['failed']))}")
    if row.get("why"):
        print(f"    почему:  {row['why']}")
    print(f"    проверено {row.get('checked', '?')}: {'  '.join(row.get('refs', []))}")


def tech_cards():
    """Эталон технологий (etalon/tech/, stack_library.py) по id: только чтение, своих копий нет."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import stack_library
    return stack_library, {c["id"]: c for c in stack_library.load()}


def tech_id(eco, name):
    """id карточки эталона технологий для зависимости из манифеста (manifests.py)."""
    eco = {"packagist": "composer", "rubygems": "gem"}.get(eco, eco)
    if eco == "pypi":
        name = re.sub(r"[-_.]+", "-", name.lower())
    return f"{eco}:{name}"


def major(version):
    found = re.match(r"v?(\d+)(?:\.(\d+))?", version or "")
    if not found:
        return None
    first = int(found.group(1))
    return (0, int(found.group(2) or 0)) if first == 0 else (first,)  # 0.x: несовместимость — по второй цифре


def versions(project):
    """[(id, своя версия, последняя, состояние карточки, вывод)] по зависимостям проекта."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import manifests
    lib, cards = tech_cards()
    out = []
    for dep in manifests.project_deps(project):
        ident = tech_id(dep["eco"], dep["name"])
        card = cards.get(ident)
        if not card:
            out.append((ident, dep.get("version") or "", "", "", "нет карточки — разведчик заводит"))
            continue
        latest = (card.get("latest") or {}).get("version") or ""
        mine = dep.get("version") or ""
        if not mine or not latest:
            verdict = "версия не закреплена" if not mine else "в эталоне нет версии"
        elif major(mine) != major(latest):
            verdict = "отстаёт на мажорную версию — проверь журнал изменений"
        else:
            verdict = "в ряду последней"
        out.append((ident, mine, latest, lib.status(card), verdict))
    return out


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
    if {"--help", "-h"} & set(args):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    mode = args[0] if args else ""
    rows = load()
    if mode == "list":
        unknown = [a for a in args[1:] if a.startswith("-")]
        if unknown:  # иначе опечатка в опции читается как «такой работы нет»
            print(f"неизвестная опция: {unknown[0]}")
            return 2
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
        lib, cards = tech_cards()
        card = cards.get(args[1])
        print("\nЭталон технологий: " + (lib.line(card) if card else
              f"карточки {args[1]} нет — `stack_library.py find <слова>`; нет и там — разведчик"))
    elif mode == "versions" and len(args) > 1:
        if not os.path.isdir(args[1]):  # иначе опечатка в пути выглядит как проект без зависимостей
            print(f"папки нет: {args[1]}")
            return 1
        rows_ = versions(args[1])
        for ident, mine, latest, state, verdict in rows_:
            print(f"{ident:40} {mine or '—':>12} → {latest or '?':12} {state:13} {verdict}")
        print(f"\nЗависимостей: {len(rows_)}. Версия из реестра — не проверка: «не проверено» сверяет разведчик "
              "(`stack_library.py mark`).")
    elif mode == "stale":
        old = [r for r in rows if age_days(r) > STALE_DAYS]
        for row in old:
            print(f"{row['id']} — проверено {row['checked']}")
        print(f"Устарело строк: {len(old)} из {len(rows)}")
    elif mode == "check":
        solved = load_solutions()
        bad = check_all(rows, solved)
        for ident, problem in bad:
            print(f"{ident}: {problem}")
        print(f"Строк: {len(rows)}, решений: {len(solved)}, замечаний: {len(bad)}")
        _, cards = tech_cards()
        keys = sorted({k for r in rows for k in many(r.get("now")) if re.fullmatch(r"[a-z]+:\S+", k)})
        loose = [k for k in keys if k not in cards]
        if loose:  # предупреждение, не ошибка: эталон технологий собирает машина, не каждый пакет в нём есть
            print(f"Пакеты «сегодня» без карточки в эталоне технологий ({len(loose)}): " + ", ".join(loose[:10]))
        return 1 if bad else 0
    elif mode == "solved":
        unknown = [a for a in args[1:] if a.startswith("-")]
        if unknown:  # иначе опечатка в опции читается как «такого не решали»
            print(f"неизвестная опция: {unknown[0]}")
            return 2
        solved = load_solutions()
        word = args[1].lower() if len(args) > 1 else ""
        picked = [r for r in solved if word in json.dumps(r, ensure_ascii=False).lower()]
        for row in picked:
            show_solution(row)
        print(f"\nРешений: {len(picked)} из {len(solved)}.")
    elif mode in ("put", "solve"):
        new = read_new(args)
        if new is None or not all(isinstance(r, dict) for r in new):
            print("На вход нужен JSON: одна строка или список строк.")
            return 1
        check = problems if mode == "put" else solution_problems
        bad = [(r.get("id", "?"), p) for r in new for p in check(r)]
        if bad:
            for ident, problem in bad:
                print(f"{ident}: {problem}")
            print("Ничего не записано.")
            return 1
        if mode == "put":
            total = save(PATH, rows, new)
        else:
            total = save(SOLUTIONS, load_solutions(), new)
        print(f"Записано строк: {len(new)}; всего: {total}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
