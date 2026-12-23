#!/usr/bin/env python3
"""Одна страница по всем проектам Проводника: что идёт, что ждёт слова, расход против бюджета, брак по классам.

Запуск:  python3 tools/page.py [--out page.html] [--project <папка> …] [--note <текст сверху>] [--public] [--json]

Без --project — все проекты, которые знает Проводник (тот же список, что у `steps.py need`).
Цифры берутся из тех же мест и теми же функциями, что у скриптов ядра:
  - что идёт — ROUTE.md (rules.route_info, как status.py), шаги по статусам — таблица шагов;
  - ждёт слова — rules.waiting (как steps.py need);
  - бюджет — строка «Бюджет» в ROUTE.md: потолок N заходов и «Израсходовано N» (если записано);
  - брак — defects.journal (приёмки из файла проверок route/ и история git после них);
    класс задачи — колонка «Класс» таблицы шагов; нет колонки — «без класса».
--public — страница для публичного репозитория: только счётчики, цели и ночные прогоны; без путей, имён
проектов, текста дел и строк бюджета.

Ещё на странице:
  - ночные прогоны — строки docs/runs/night.jsonl из main и с веток night/*, origin/night/* (git show, без fetch);
  - цели Ц1–Ц5 из docs/ROADMAP.md, одна строка на цель: Ц1 — autonomy.streaks (как `autonomy.py streak`),
    Ц2 — price.check по night.ledger_rows (как `night.py runs --jsonl`: без проб и повторов), Ц3 — night.runs
    (как `night.py runs`, но без fetch: только ветки, что уже есть локально), Ц5 — уставы factory.json в папках
    проектов, кроме устава самой оболочки.
Страница — один файл HTML без сети: ничего не загружает (ни скриптов, ни стилей, ни шрифтов, ни картинок);
ссылки на отчёты ночей — обычные ссылки. Ничего в проектах не меняет.
Папки для файла --out нет — «папки нет: <папка>», код 2, страница не собирается.
"""
import datetime
import html
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import autonomy  # noqa: E402
import defects  # noqa: E402
import price  # noqa: E402
import rules  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "tools"))
import night  # noqa: E402

LEDGER = os.path.join("docs", "runs", "night.jsonl")
V1 = os.path.join("docs", "runs", "v1-results.jsonl")
CHARTER = "factory.json"
C1_NEED, C3_NEED, C4_LAST = 59, 10, 5

NUMBER = r"(\d+(?:[.,]\d+)?)"
NO_CLASS = "без класса"


def number(text):
    return float(text.replace(",", ".")) if text else None


def budget_of(line):
    """Потолок и израсходовано (в заходах) из строки «Бюджет»; не записано — None."""
    line = line.replace("*", "")
    ceiling = re.search(r"потолок\s*~?≈?\s*" + NUMBER, line, re.I)
    spent = re.search(r"израсходовано:?\s*~?≈?\s*" + NUMBER, line, re.I)
    return {"text": line, "ceiling": number(ceiling and ceiling.group(1)), "spent": number(spent and spent.group(1))}


def classes(project):
    """Класс задачи по номеру шага — из колонки «Класс» таблиц шагов ROUTE.md."""
    out, head = {}, None
    for row in rules.read(os.path.join(project, "ROUTE.md")).splitlines():
        if not row.lstrip().startswith("|"):
            head = None
            continue
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if "Статус" in cells and cells[0] in ("№", "#"):
            head = {name: i for i, name in enumerate(cells)}
            continue
        if head is None or "Класс" not in head or set(cells[0]) <= set("-: ") or len(cells) < len(head):
            continue
        out[cells[0]] = cells[head["Класс"]] or NO_CLASS
    return out


def project_data(project):
    info = rules.route_info(project)
    if info is None:
        return None
    steps = rules.steps_table(project)
    by_status = {}
    for step in steps:
        by_status[step["status"]] = by_status.get(step["status"], 0) + 1
    try:
        journal = defects.journal(project)
        broken = None
    except ValueError as error:  # файл проверок битый — сказать, а не показать нули
        journal, broken = {"accepted": 0, "defects": 0, "unmarked": 0, "steps": []}, str(error)
    kinds = classes(project)
    per_class = {}
    for item in journal["steps"]:
        row = per_class.setdefault(kinds.get(item["step"], NO_CLASS),
                                   {"accepted": 0, "defects": 0, "unmarked": 0})
        row["accepted"] += 1
        row["defects"] += item["status"] == "брак"
        row["unmarked"] += item["status"] == "правка без отметки"
    return {"path": project, "name": os.path.basename(project), "title": info["title"],
            "mode": "Продукт" if info["product"] else "Задача",
            "now": info["current"] or info["milestone"] or "", "steps": len(steps), "by_status": by_status,
            "waiting": rules.waiting(project) or [],
            "budget": budget_of(info["budget"] or ""),
            "defects": {"accepted": journal["accepted"], "defects": journal["defects"],
                        "unmarked": journal["unmarked"], "classes": per_class, "broken": broken}}


def jsonl(text):
    rows = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def night_runs(root=ROOT):
    """Ночные прогоны: журнал в main и на ветках night/* и origin/night/* (там строка своей ночи). Повтор id — одна
    строка. Без fetch: что не скачано, того на странице нет."""
    texts = [rules.read(os.path.join(root, LEDGER))]
    refs = rules.git(root, "for-each-ref", "--format=%(refname)", "refs/heads/night/",
                     "refs/remotes/origin/night/") or ""
    for ref in refs.split():
        texts.append(rules.git(root, "show", f"{ref}:{LEDGER}") or "")
    runs = {}
    for text in texts:
        for row in jsonl(text):
            if row.get("id"):
                runs[row["id"]] = row
    return sorted(runs.values(), key=lambda r: str(r.get("date") or ""))


def run_link(run):
    return run.get("report_url") or run.get("run_url") or ""


SHELL = "provodnik"  # устав самой оболочки: цех, в котором заводятся фабрики, а не фабрика (docs/runs/c5-2026-12-14.md)


def charter_name(folder):
    """name из factory.json папки; нет файла — None, файл не читается — ""."""
    path = os.path.join(folder, CHARTER)
    if not os.path.exists(path):
        return None
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return ""
    return str(data.get("name", "")) if isinstance(data, dict) else ""


def visible(run):
    """Ц4: у прогона есть ссылка (report_url или run_url из tools/night.py), шаг, расход и оценка."""
    return bool(run_link(run) and run.get("step") and isinstance(run.get("usd"), (int, float)) and run.get("score"))


def goals(runs, records, projects, root=ROOT):
    """Ц1–Ц5 одной строкой каждая: (номер, признак, состояние, достигнута ли).
    records — записи задач и ночей для Ц1 (autonomy.load), runs — строки ночных прогонов."""
    classes = autonomy.streaks(records, C1_NEED)
    top = max(classes, key=lambda c: (c["streak"], c["recorded"]), default=None)
    priced = price.check(price.load_rows(night.ledger_rows(root)))  # как `night.py runs --jsonl`: без проб и повторов
    found, reached = night.runs(root)
    audits = {r.get("id"): r.get("audit") for r in night.ledger_rows(root)}  # без проб и повторов
    strict = 0  # строгая серия, как в своде В2: «принять» с чистым теневым аудитом подряд с конца
    for run in reversed(found):
        if run["id"] not in audits:
            continue  # повтор или проба — не в счёте ни там, ни там
        if not (run["ok"] and run["verdict"] == "принять" and audits[run["id"]] == "чисто"):
            break
        strict += 1
    recent = runs[-C4_LAST:]  # тест приёмки В3: «у 5 ночных прогонов»; старые строки без полей не поправить
    seen = sum(1 for r in recent if visible(r))
    charters = [p["path"] for p in projects if charter_name(p["path"]) not in (None, "", SHELL)]  # битый — не устав
    return [
        ("Ц1", "Брак измерен", (f"класс «{top['class']}»: подряд без находок {top['streak']} из {C1_NEED} по аудитам "
         f"с разбором, {top['recorded']} по записи" if top else "записей задач нет"), bool(top and top["done"])),
        ("Ц2", "Цена держится", f"внутри названной вилки {priced['inside']} из последних {priced['total']} ночных "
         f"задач, нужно {priced['need']} из {price.LAST}", priced["inside"] >= priced["need"]),
        ("Ц3", "Цех работает без сессии", f"ночных прогонов подряд до итога с отчётом и расходом: {reached} из "
         f"{C3_NEED} — итог любой, кроме сбоя: «принять», «вернуть», «потолок», «сигнал» (слово владельца 14.12: "
         f"«вернуть» в серии); строго «принять» с чистым аудитом подряд — {strict}; веток ночей {len(found)}", reached >= C3_NEED),
        ("Ц4", "Цех виден", f"у {seen} из последних {len(recent)} прогонов (нужно {C4_LAST}) есть ссылка, шаг, расход "
         "и оценка; «меньше минуты» меряет человек", len(recent) == C4_LAST and seen == C4_LAST),
        ("Ц5", "Фабрика — это код", f"фабрик с уставом ({CHARTER}): {len(charters)} из 2 — videogen и третья; "
         "устав самой оболочки не в счёт", len(charters) >= 2),
    ]


def collect(projects=None, root=ROOT):
    known = sorted(os.path.realpath(os.path.expanduser(p)) for p in (projects or rules.projects()))
    rows = [d for d in (project_data(p) for p in known) if d is not None]
    runs = night_runs(root)
    return {"made": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "projects": rows,
            "waiting": sum(len(p["waiting"]) for p in rows), "runs": runs,
            "goals": goals(runs, records(root), rows, root)}


def records(root=ROOT):
    """Записи для Ц1 — как autonomy.default_records, но от корня root: задачи В1 из рабочей папки и ночи
    autonomy.night_rows (main и ветки night/*: строка ночи с теневым аудитом живёт на ветке до слияния)."""
    return jsonl(rules.read(os.path.join(root, V1))) + autonomy.night_rows(root)


def num(value):
    if value is None:
        return "—"
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def inline(text):
    """Текст строки ROUTE.md для страницы: экранирован, **жирное** и `код` — как в markdown."""
    text = html.escape(text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


def cell(key, value, extra=""):
    return f'<td data-k="{key}"{extra}>{html.escape(str(value))}</td>'


CSS = """
body{font:15px/1.45 -apple-system,system-ui,sans-serif;margin:24px auto;max-width:1100px;padding:0 16px;color:#1b1b1b}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}small,.muted{color:#666}
table{border-collapse:collapse;width:100%;margin:6px 0 4px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid #e3e3e3;vertical-align:top}
th{font-weight:600;color:#444;background:#f6f6f6}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.over{color:#b00020;font-weight:600}.wait{background:#fff6e0}ul{margin:4px 0;padding-left:20px}
@media (prefers-color-scheme:dark){body{background:#151515;color:#e6e6e6}th{background:#222;color:#ccc}
th,td{border-color:#333}.wait{background:#3a2f12}small,.muted{color:#999}}
"""


def public(data):
    """Данные без путей, имён проектов и текста дел: только счётчики по всем проектам, цели и прогоны."""
    sums = {"accepted": 0, "defects": 0, "unmarked": 0}
    for p in data["projects"]:
        for key in sums:
            sums[key] += p["defects"][key]
    keep = ("id", "date", "verdict", "score", "step", "usd", "minutes", "report_url")
    return {"made": data["made"], "note": data.get("note", ""), "public": True,
            "counts": {"projects": len(data["projects"]), "waiting": data["waiting"],
                       "waiting_projects": sum(1 for p in data["projects"] if p["waiting"]), **sums},
            "goals": data.get("goals", []),
            "runs": [{k: r[k] for k in keep if k in r} for r in data.get("runs", [])]}


def render_public(data):
    e, c = html.escape, data["counts"]
    out = ["<!DOCTYPE html>", '<html lang="ru"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>Проводник — сводка</title>", f"<style>{CSS}</style></head><body>",
           "<h1>Проводник — сводка</h1>", f'<p class="muted">Собрано {e(data["made"])}. Только счётчики: '
           "без путей, имён проектов и текста дел.</p>"]
    if data.get("note"):
        out.append(f'<p class="wait" data-k="note">{e(data["note"])}</p>')
    out.append('<table><tr><th>Счётчик</th><th class="n">Значение</th></tr>')
    for key, label in (("projects", "проектов"), ("waiting", "ждёт слова владельца, пунктов"),
                       ("waiting_projects", "проектов, где ждут"), ("accepted", "принято шагов"),
                       ("defects", "брак"), ("unmarked", "правки без отметки")):
        out.append(f"<tr><td>{label}</td>" + cell(key, c[key], ' class="n"') + "</tr>")
    out.append("</table>")
    out += goals_and_runs(data)
    out.append("</body></html>")
    return "\n".join(out) + "\n"


def goals_and_runs(data):
    e, out = html.escape, []
    out.append("<h2>Цели Ц1–Ц5</h2><table><tr><th>№</th><th>Признак</th><th>Сейчас</th><th>Итог</th></tr>")
    for number, name, now, done in data.get("goals", []):
        out.append(f'<tr data-goal="{e(number)}"><td>{e(number)}</td><td>{e(name)}</td>' + cell("goal", now)
                   + cell("done", "достигнута" if done else "нет") + "</tr>")
    out.append("</table>")

    runs = data.get("runs", [])
    out.append(f'<h2>Ночные прогоны — <span data-k="runs-total">{len(runs)}</span></h2>')
    if not runs:
        out.append("<p>Прогонов не записано.</p>")
    else:
        out.append('<table><tr><th>Прогон</th><th>Начало</th><th>Итог</th><th>Оценка</th><th>Шаг</th>'
                   '<th class="n">Расход, $</th><th class="n">Минут</th><th>Отчёт</th></tr>')
        for run in reversed(runs):
            usd = run.get("usd")
            link = run_link(run)
            ref = (f'<a href="{e(link)}">отчёт</a>' if link.startswith("https://")
                   else e(run.get("branch") or "—"))
            out.append(f'<tr data-run="{e(run["id"])}"><td>{e(run["id"])}</td>'
                       + cell("date", str(run.get("date") or "")[:16].replace("T", " "))
                       + cell("verdict", run.get("verdict") or "—") + cell("score", run.get("score") or "—")
                       + cell("step", run.get("step") or "—")
                       + cell("usd", f"{usd:.2f}" if isinstance(usd, (int, float)) else "—", ' class="n"')
                       + cell("minutes", num(run.get("minutes")), ' class="n"') + f"<td>{ref}</td></tr>")
        out.append("</table>")
    return out


def render(data):
    if data.get("public"):
        return render_public(data)
    e = html.escape
    out = ["<!DOCTYPE html>", '<html lang="ru"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>Проводник — все проекты</title>", f"<style>{CSS}</style></head><body>",
           "<h1>Проводник — все проекты</h1>",
           f'<p class="muted">Собрано {e(data["made"])} из ROUTE.md, файлов проверок и git. '
           f'Проектов: <b data-k="projects">{len(data["projects"])}</b>. '
           f'Ждёт твоего слова: <b data-k="waiting-total">{data["waiting"]}</b>.</p>']
    if data.get("note"):
        out.append(f'<p class="wait" data-k="note">{e(data["note"])}</p>')

    out.append(f'<h2>Что от меня нужно — <span data-k="need-total">{data["waiting"]}</span></h2>')
    waiting = sorted((p for p in data["projects"] if p["waiting"]), key=lambda p: -len(p["waiting"]))
    if not waiting:
        out.append("<p>Ничего: ни один проект не ждёт твоего слова.</p>")
    for p in waiting:
        out.append(f'<div class="wait" data-project="{e(p["name"])}"><b>{e(p["name"])}</b> '
                   f'<small>{e(p["path"])}</small> — <span data-k="waiting">{len(p["waiting"])}</span><ul>')
        out += [f"<li>{inline(item)}</li>" for item in p["waiting"]]
        out.append("</ul></div>")

    out += goals_and_runs(data)

    out.append("<h2>Что идёт и расход против бюджета</h2><table><tr><th>Проект</th><th>Режим</th><th>Сейчас</th>"
               '<th class="n">Шагов</th><th class="n">Потолок, заходов</th><th class="n">Израсходовано</th>'
               '<th class="n">Остаток</th><th>Строка бюджета</th></tr>')
    for p in data["projects"]:
        b = p["budget"]
        left = None if b["ceiling"] is None or b["spent"] is None else b["ceiling"] - b["spent"]
        over = ' class="n over"' if left is not None and left < 0 else ' class="n"'
        out.append(f'<tr data-project="{e(p["name"])}"><td><b>{e(p["name"])}</b><br><small>{e(p["title"])}</small></td>'
                   + cell("mode", p["mode"]) + cell("now", p["now"] or "открытых шагов нет")
                   + cell("steps", p["steps"], ' class="n"') + cell("ceiling", num(b["ceiling"]), ' class="n"')
                   + cell("spent", num(b["spent"]), ' class="n"') + cell("left", num(left), over)
                   + f'<td><small>{e(b["text"] or "не записано")}</small></td></tr>')
    out.append("</table>")

    out.append("<h2>Брак по классам задач</h2><table><tr><th>Проект</th><th>Класс</th>"
               '<th class="n">Принято</th><th class="n">Брак</th><th class="n">Правка без отметки</th>'
               '<th class="n">Доля брака</th></tr>')
    for p in data["projects"]:
        d = p["defects"]
        if d["broken"]:
            out.append(f'<tr data-project="{e(p["name"])}"><td>{e(p["name"])}</td><td colspan="5" class="over">'
                       f'{e(d["broken"])}</td></tr>')
            continue
        if not d["classes"]:
            out.append(f'<tr data-project="{e(p["name"])}" data-class=""><td>{e(p["name"])}</td>'
                       '<td class="muted" colspan="5">приёмок не записано</td></tr>')
            continue
        for name, c in sorted(d["classes"].items()):
            share = f"{c['defects'] / c['accepted']:.0%}" + (
                f"–{(c['defects'] + c['unmarked']) / c['accepted']:.0%}" if c["unmarked"] else "")
            out.append(f'<tr data-project="{e(p["name"])}" data-class="{e(name)}"><td>{e(p["name"])}</td>'
                       f"<td>{e(name)}</td>" + cell("accepted", c["accepted"], ' class="n"')
                       + cell("defects", c["defects"], ' class="n"') + cell("unmarked", c["unmarked"], ' class="n"')
                       + cell("share", share, ' class="n"') + "</tr>")
    out.append("</table>")
    out.append('<p class="muted">Доля брака — вилкой: от шагов с отметкой «Брак: шаг N» до них же плюс правки '
               "без отметки. Класс задачи — колонка «Класс» в таблице шагов ROUTE.md.</p></body></html>")
    return "\n".join(out) + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if {"--help", "-h"} & set(argv):
        print(__doc__)
        return 0
    projects, out, note, i = [], None, "", 0
    while i < len(argv):
        if argv[i] in ("--project", "--out", "--note"):
            if i + 1 >= len(argv):
                print(__doc__)
                return 1
            if argv[i] == "--project":
                projects.append(argv[i + 1])
            elif argv[i] == "--note":
                note = argv[i + 1]
            else:
                out = argv[i + 1]
            i += 2
        else:
            i += 1
    folder = os.path.dirname(out or "") or "."
    if not os.path.isdir(folder):  # до сборки: она долгая, а записать страницу будет некуда
        print(f"папки нет: {folder}", file=sys.stderr)
        return 2
    data = collect(projects or None)
    data["note"] = note
    if "--public" in argv:
        data = public(data)
    if "--json" in argv:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    page = render(data)
    if out:
        with open(out, "w") as handle:
            handle.write(page)
        counts = data["counts"] if data.get("public") else {"projects": len(data["projects"]), "waiting": data["waiting"]}
        print(f"Страница: {os.path.realpath(out)} — проектов {counts['projects']}, ждёт слова {counts['waiting']}"
              + (" (публичная)" if data.get("public") else ""))
    else:
        sys.stdout.write(page)
    return 0


if __name__ == "__main__":
    sys.exit(main())
