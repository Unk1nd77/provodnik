#!/usr/bin/env python3
"""Карточки решений: одна на каждый поворот в разработке. Читает и проверяет.

  decisions.py list <папка проекта>     # карточки и их вердикты
  decisions.py check <папка проекта>    # годны ли карточки; что в проекте ими не покрыто
  decisions.py baseline <папка проекта> # режим «Оживление»: записать, что досталось в наследство

Карточка лежит в <проект>/route/decisions/NNN-название.md, форма — в
skills/provodnik/templates/decision.md. Годная карточка — это вердикт из пяти,
дата, строка «Покрывает», не меньше двух рассмотренных вариантов и не меньше двух
ссылок. Модуль ничего не пишет и не ходит в сеть; им пользуются ворота и проверялка.
"""
import datetime
import json
import fnmatch
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import manifests  # noqa: E402

VERDICTS = ("взять готовое", "взять и подогнать", "писать своё", "не решена", "по слову пользователя")
UNSOLVED = ("никто не сталкивался", "решают иначе", "трудно")
CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".rs", ".go", ".java", ".kt", ".swift",
        ".rb", ".php", ".cs", ".vue", ".svelte", ".astro"}
NOT_OURS = re.compile(r"(^|/)(tests?|__tests__|spec|migrations|alembic|docs|route|scripts|node_modules"
                      r"|\.claude|dist|build|vendor)(/|$)|\.(test|spec)\.|(^|/)test_|_test\.|\.d\.ts$|\.config\.")
BIG_FILE = 150  # строк: новый файл такого размера — уже отдельная часть системы


def field(text, label):
    # значение не начинается с двоеточия: иначе у «Убираем:» без значения значением становится «:»
    match = re.search(r"(?mi)^\*{0,2}" + re.escape(label) + r":?\*{0,2}:?[ \t]*([^:\s].*)?$", text)
    return (match.group(1) or "").strip() if match else ""


def table_rows(text, title):
    block = re.search(r"(?ms)^## " + re.escape(title) + r"[^\n]*\n(.*?)(?=^## |\Z)", text)
    rows = [r for r in (block.group(1) if block else "").splitlines() if r.lstrip().startswith("|")]
    return [r for r in rows[2:] if re.sub(r"[|\s<>…—-]", "", r)]  # без шапки и пустых строк шаблона


def parse_card(text, file=""):
    """Поля карточки из её текста (без проверки подписи)."""
    verdict = field(text, "Вердикт").lower().replace("писать свое", "писать своё")
    verdict = next((v for v in VERDICTS if verdict.startswith(v)), verdict)
    covers = [c.strip(" `") for c in re.split(r"[,;]", field(text, "Покрывает")) if c.strip(" `—-")]
    return {"file": file, "job": field(text, "Работа"), "verdict": verdict, "covers": covers,
            "checked": field(text, "Проверено")[:10], "removes": field(text, "Убираем"), "text": text}


def load(project):
    cards = []
    for path in sorted(glob.glob(os.path.join(project, "route", "decisions", "*.md"))):
        try:
            with open(path, errors="ignore") as handle:
                text = handle.read()
        except OSError:
            continue
        card = parse_card(text, os.path.relpath(path, project))
        card["problems"] = problems(card) + signature(project, card)
        cards.append(card)
    return cards + craft_cards(project)


def craft_cards(project):
    """Взятая запись книги крафта — уже решение: её стек («покрывает») не требует отдельной карточки."""
    try:
        import craft  # noqa: E402
        entries, have = craft.book(), craft.taken(project)
    except Exception:  # noqa: BLE001 — книга не должна ломать карточки
        return []
    return [{"file": f"craft:{rid}", "job": entries[rid]["kind"], "verdict": "взять готовое",
             "covers": entries[rid]["covers"], "checked": entries[rid]["checked"], "removes": "",
             "text": "", "problems": []} for rid in have if rid in entries]


def needs_signature(project, card):
    """Не было в git до sign.SINCE. Поле «Проверено» пишет сам строитель, поэтому в репозитории ему не верим."""
    import rules
    import sign
    if rules.git(project, "rev-parse", "--is-inside-work-tree") != "true":
        return card["checked"] >= sign.SINCE  # без git истории нет — остаётся только дата карточки
    # дата коммиттера каждого коммита с этим файлом; пусто (не закоммичен) — карточка новая
    dates = rules.git(project, "log", "--format=%cs", "--", f":(literal){card['file']}").split()
    return not dates or min(dates) >= sign.SINCE


def signature(project, card):
    """С даты подписей карточку пишет разведчик через sign.py, а не строитель; правка после — снимает подпись."""
    import sign
    if card["verdict"] == "по слову пользователя" or not needs_signature(project, card):
        return []
    if sign.verified(project, card["file"]):
        return []
    return ["карточка не подписана разведчиком или изменена после подписи: разведку запускает программа — "
            f"python3 {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sign.py')} run <проект> scout "
            "--task «работа, масштаб, бюджет, платформа, какие файлы или пакеты покрыть»"]


def problems(card):
    found, text = [], card["text"]
    if card["verdict"] not in VERDICTS:
        found.append("вердикт должен быть одним из: " + ", ".join(VERDICTS))
    if not card["covers"]:
        found.append("пустая строка «Покрывает»")
    if card["verdict"] == "по слову пользователя":
        if len(field(text, "Слова пользователя")) < 5:
            found.append("нет строки «Слова пользователя» с его словами")
        return found
    try:
        datetime.date.fromisoformat(card["checked"])
    except ValueError:
        found.append("нет даты «Проверено» вида ГГГГ-ММ-ДД")
    if len(set(re.findall(r"https?://[^\s)|>\]]+", text))) < 2:
        found.append("меньше двух ссылок на источники")
    if len(table_rows(text, "Что смотрел")) < 2:
        found.append("в таблице «Что смотрел» меньше двух вариантов")
    if card["verdict"] != "не решена" and not table_rows(text, "Чужие грабли"):
        found.append("таблица «Чужие грабли» пуста: на чём обожглись другие")
    if card["verdict"] == "не решена" and not any(u in field(text, "Почему не решена").lower() for u in UNSOLVED):
        found.append("«Почему не решена» — одно из: " + ", ".join(UNSOLVED))
    sources = [r.strip().strip("|").split("|")[-1] for r in
               table_rows(text, "Что смотрел") + table_rows(text, "Чужие грабли")]
    if any(re.search(r"по памяти|не проверено", s, re.IGNORECASE) for s in sources):
        found.append("источник в «Что смотрел» или «Чужие грабли» — «по памяти / не проверено»: это догадка, "
                     "а не разведка; открой источник и поставь ссылку или убери строку")
    if not card["removes"]:
        found.append("нет строки «Убираем» (что удаляется из проекта; если ничего — «ничего»)")
    return found


def covered(cards, key=None, path=None):
    """Покрыта ли зависимость (eco:имя) или файл годной карточкой."""
    for card in cards:
        if card["problems"]:
            continue
        for item in card["covers"]:
            if key and item.lower() == key.lower():
                return True
            if path and ":" not in item and (fnmatch.fnmatch(path, item) or path == item
                                             or path.startswith(item.rstrip("/") + "/")):
                return True
    return False


def is_big_new_part(rel_path, content):
    """Новый файл с кодом, достаточно большой, чтобы считаться отдельной частью системы."""
    if os.path.splitext(rel_path)[1].lower() not in CODE or NOT_OURS.search(rel_path):
        return False
    return content.count("\n") + 1 >= BIG_FILE


def baseline(project):
    """Что досталось в наследство от чужого проекта: за это карточки не спрашиваются."""
    try:
        with open(os.path.join(project, "route", "baseline.json")) as handle:
            data = json.load(handle)
        return {"deps": set(data.get("deps") or []), "files": set(data.get("files") or [])}
    except (OSError, ValueError):
        return {"deps": set(), "files": set()}


def uncovered(project, cards=None):
    """Зависимости и большие файлы с кодом, на которые нет годной карточки."""
    cards = load(project) if cards is None else cards
    inherited = baseline(project)
    deps = [f"{d['eco']}:{d['name']}" for d in manifests.project_deps(project)
            if not covered(cards, key=f"{d['eco']}:{d['name']}")
            and f"{d['eco']}:{d['name']}" not in inherited["deps"]]
    files = []
    for folder, dirs, names in os.walk(project):
        dirs[:] = [d for d in dirs if d not in manifests.SKIP_DIRS]
        for name in names:
            rel = os.path.relpath(os.path.join(folder, name), project)
            try:
                with open(os.path.join(folder, name), errors="ignore") as handle:
                    content = handle.read(400000)
            except OSError:
                continue
            if is_big_new_part(rel, content) and not covered(cards, path=rel) and rel not in inherited["files"]:
                files.append(rel)
    return deps, sorted(files)


def main():
    if {"--help", "-h"} & set(sys.argv[1:]):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    if len(sys.argv) < 3 or sys.argv[1] not in ("list", "check", "baseline"):
        print(__doc__)
        return 1
    project = os.path.realpath(os.path.expanduser(sys.argv[2]))
    if not os.path.isdir(project):
        print(f"Папки нет: {project}")
        return 1
    if sys.argv[1] == "baseline":
        target = os.path.join(project, "route", "baseline.json")
        if os.path.exists(target):
            print(f"Наследство уже записано: {target}. Второй раз не переписывается — иначе новое сойдёт за старое.")
            return 1
        deps, files = uncovered(project, [])
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w") as handle:
            json.dump({"date": datetime.date.today().isoformat(), "deps": deps, "files": files},
                      handle, ensure_ascii=False, indent=1)
        print(f"Наследство записано: зависимостей {len(deps)}, крупных файлов с кодом {len(files)}. Файл: {target}")
        return 0
    cards = load(project)
    for card in cards:
        state = "годна" if not card["problems"] else "НЕ ГОДНА"
        print(f"[{state}] {card['file']} — {card['job'] or '?'} → {card['verdict'] or '?'}"
              f" · покрывает: {', '.join(card['covers']) or '—'}")
        for problem in card["problems"]:
            print(f"         {problem}")
    if not cards:
        print("Карточек решений нет.")
    if sys.argv[1] == "check":
        deps, files = uncovered(project, cards)
        own = sum(1 for c in cards if c["verdict"] == "писать своё")
        word = sum(1 for c in cards if c["verdict"] == "по слову пользователя")
        print(f"\nКарточек: {len(cards)}, из них «писать своё»: {own}, «по слову пользователя»: {word}")
        print(f"Зависимостей без карточки: {len(deps)}" + (": " + ", ".join(deps[:12]) if deps else ""))
        print(f"Больших файлов с кодом без карточки: {len(files)}" + (": " + ", ".join(files[:12]) if files else ""))
        return 1 if deps or files or any(c["problems"] for c in cards) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
