#!/usr/bin/env python3
"""Одна страница по всем проектам Проводника: что ждёт слова владельца — крупно и сверху, остальное свёрнуто.

Первый экран — счётчик «Ждёт вас: N» и карточки, по одной на решение: вопрос, что будет после, когда нужно.
Карточки собраны по проектам; срочное и давнее — сверху. Ничего не ждёт — одна крупная строка.
Ниже, в свёрнутых блоках со строкой-итогом в заголовке: цели Ц1–Ц5, ночные прогоны, проекты и расход против
бюджета, брак по классам задач. Читается с телефона и в тёмной теме.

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

В свёрнутых блоках:
  - ночные прогоны — строки docs/runs/night.jsonl из main и с веток night/*, origin/night/* (git show, без fetch);
  - цели Ц1–Ц5 из docs/ROADMAP.md, одна строка на цель: Ц1 — autonomy.streaks (как `autonomy.py streak`),
    Ц2 — price.check по night.ledger_rows (как `night.py runs --jsonl`: без проб и повторов), Ц3 — night.runs
    (как `night.py runs`, но без fetch: только ветки, что уже есть локально), Ц5 — уставы factory.json в папках
    проектов, кроме устава самой оболочки.
Страница — один файл HTML без сети: ничего не загружает (ни скриптов, ни стилей, ни шрифтов, ни картинок);
ссылки на отчёты ночей — обычные ссылки. Ничего в проектах не меняет.
Папки для файла --out нет — «папки нет: <папка>», код 2, страница не собирается.
Неизвестная опция или лишнее слово — «неизвестная опция: <слово>» в stderr, код 2, страница не собирается.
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
:root{--bg:#f4f3ef;--card:#fff;--ink:#1a1a1a;--muted:#676767;--line:#e2dfd7;--accent:#b8500a;--soft:#fbeedd;--ok:#1f7a3d;--bad:#b00020}
@media (prefers-color-scheme:dark){:root{--bg:#141414;--card:#1f1f1f;--ink:#ededed;--muted:#a0a0a0;--line:#363636;
--accent:#ffa24a;--soft:#33260f;--ok:#6fcf8e;--bad:#ff8795}}
*{box-sizing:border-box}
body{font:18px/1.5 -apple-system,system-ui,sans-serif;margin:0 auto;max-width:760px;padding:20px 16px 72px;
background:var(--bg);color:var(--ink)}
small,.muted{color:var(--muted)}a{color:var(--accent)}
code{font-size:.9em;background:var(--soft);padding:1px 5px;border-radius:5px}
.top{font-size:14px;color:var(--muted);margin:0}
.wait{background:var(--soft);border-radius:12px;padding:12px 16px;margin:16px 0 0}
.count{font-size:44px;font-weight:700;line-height:1.1;margin:28px 0 8px;letter-spacing:-.01em}
.count b{color:var(--accent)}.count.zero{font-size:36px;color:var(--ok)}
.lead{font-size:20px;color:var(--muted);margin:0}
.group{margin:40px 0 0}.group h2{font-size:24px;line-height:1.2;margin:0}
.group .sub{font-size:15px;color:var(--muted);margin:4px 0 14px}
.card{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--accent);border-radius:14px;
padding:18px 20px;margin:0 0 14px}.card.urgent{border-left-color:var(--bad)}
.card p{margin:0}.card .q{font-size:21px;font-weight:600;line-height:1.35}
.card .then,.card .when{font-size:16px;color:var(--muted);margin-top:10px}.card .when{margin-top:2px}
.badge{display:inline-block;font-size:13px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;
color:var(--card);background:var(--bad);border-radius:6px;padding:2px 9px;margin:0 0 10px}
.more{margin:64px 0 12px;font-size:14px;color:var(--muted);text-transform:uppercase;letter-spacing:.07em}
details{background:var(--card);border:1px solid var(--line);border-radius:14px;margin:0 0 12px;padding:0 18px}
summary{cursor:pointer;padding:16px 0;font-size:18px;font-weight:600}
summary span.sum{display:block;font-size:15px;font-weight:400;color:var(--muted);margin-left:1.1em}
.scroll{overflow-x:auto;margin:0 -18px;padding:0 18px 14px}
table{border-collapse:collapse;width:100%;font-size:15px}table.wide{min-width:640px}
th,td{text-align:left;padding:7px 12px 7px 0;border-bottom:1px solid var(--line);vertical-align:top}
th{font-weight:600;color:var(--muted)}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.over{color:var(--bad);font-weight:600}tr[data-run] td:first-child,td[data-k=date]{white-space:nowrap}
.goals{list-style:none;padding:0;margin:0 0 14px}.goals li{padding:12px 0;border-top:1px solid var(--line);font-size:16px}
.goals b{font-size:17px}.goals .done{color:var(--ok);font-weight:600}.goals .open{color:var(--muted)}
.goals span[data-k=goal]{display:block;color:var(--muted);font-size:15px;margin-top:2px}
.foot{font-size:14px;color:var(--muted);margin:0 0 14px}
@media (min-width:700px){body{padding-top:44px}.count{font-size:60px}.count.zero{font-size:44px}.card{padding:22px 26px}}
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
           f'<p class="top">Проводник — сводка · собрано {e(data["made"])}. Только счётчики: '
           "без путей, имён проектов и текста дел.</p>"]
    if data.get("note"):
        out.append(f'<p class="wait" data-k="note">{e(data["note"])}</p>')
    out.append('<p class="count">Ждёт владельца: ' + f'<b>{c["waiting"]}</b></p>')
    out.append('<p class="more">Счётчики</p><table><tr><th>Счётчик</th><th class="n">Значение</th></tr>')
    for key, label in (("projects", "проектов"), ("waiting", "ждёт слова владельца, пунктов"),
                       ("waiting_projects", "проектов, где ждут"), ("accepted", "принято шагов"),
                       ("defects", "брак"), ("unmarked", "правки без отметки")):
        out.append(f"<tr><td>{label}</td>" + cell(key, c[key], ' class="n"') + "</tr>")
    out.append('</table><p class="more">Цех</p>')
    out += goals_and_runs(data, opened=True)
    out.append("</body></html>")
    return "\n".join(out) + "\n"


def plural(n, one, few, many):
    """1 проект, 2 проекта, 5 проектов."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    return few if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else many


def fold(title, summary, body, opened=False):
    """Свёрнутый блок: заголовок, строка-итог в заголовке, содержимое — по нажатию."""
    return ([f'<details{" open" if opened else ""}><summary>{title}<span class="sum">{summary}</span></summary>']
            + body + ["</details>"])


def goals_and_runs(data, opened=False):
    e, goals, runs = html.escape, data.get("goals", []), data.get("runs", [])
    body = ['<ul class="goals">']
    for number, name, now, done in goals:
        body.append(f'<li data-goal="{e(number)}"><b>{e(number)}. {e(name)}</b> — '
                    f'<span data-k="done" class="{"done" if done else "open"}">{"достигнута" if done else "нет"}</span>'
                    f'<span data-k="goal">{e(now)}</span></li>')
    body.append("</ul>")
    reached = sum(1 for g in goals if g[3])
    out = fold("Цели Ц1–Ц5", f"достигнуто {reached} из {len(goals)}", body, opened)

    if not runs:
        body, summary = ["<p>Прогонов не записано.</p>"], "прогонов не записано"
    else:
        spent = sum(r["usd"] for r in runs if isinstance(r.get("usd"), (int, float)))
        summary = f'последний — «{e(str(runs[-1].get("verdict") or "—"))}», всего ${spent:.2f}'
        body = ['<div class="scroll"><table class="wide"><tr><th>Прогон</th><th>Начало</th><th>Итог</th><th>Оценка</th>'
                '<th>Шаг</th><th class="n">Расход, $</th><th class="n">Минут</th><th>Отчёт</th></tr>']
        for run in reversed(runs):
            usd = run.get("usd")
            link = run_link(run)
            ref = (f'<a href="{e(link)}">отчёт</a>' if link.startswith("https://")
                   else e(run.get("branch") or "—"))
            body.append(f'<tr data-run="{e(run["id"])}"><td>{e(run["id"])}</td>'
                        + cell("date", str(run.get("date") or "")[:16].replace("T", " "))
                        + cell("verdict", run.get("verdict") or "—") + cell("score", run.get("score") or "—")
                        + cell("step", run.get("step") or "—")
                        + cell("usd", f"{usd:.2f}" if isinstance(usd, (int, float)) else "—", ' class="n"')
                        + cell("minutes", num(run.get("minutes")), ' class="n"') + f"<td>{ref}</td></tr>")
        body.append("</table></div>")
    return out + fold(f'Ночные прогоны — <span data-k="runs-total">{len(runs)}</span>', summary, body)


ACCEPT = re.compile(r"^шаг (\S+) «(.*)» ждёт твоей приёмки$")  # строка rules.waiting о шаге «ждёт приёмки»
STEP_REF = re.compile(r"(?<!не )\bк (шагу|этапу|вехе) (\d+(?:\.\d+)?)")
STEP_WORD = {"шагу": "шаг", "этапу": "этап", "вехе": "веха"}
SINCE = re.compile(r"ждёт с (\d{1,2})\.(\d{1,2})")
WHEN = re.compile(r"(?i)^(к |сейчас|срочно|ждёт|до |после |перед |когда )")
URGENT = re.compile(r"(?i)сейчас|срочно|блокирует")


def card(item):
    """Пункт «ждёт слова» (строка rules.waiting) → карточка: вопрос q, что будет после (then), когда (when),
    срочно ли и место в очереди order: срочное и стоящее — 0, приёмка и «ждёт с ДД.ММ» (давнее раньше) — 1,
    «к шагу N» (ближний раньше) — 2, остальное — 3."""
    accept = ACCEPT.match(item)
    if accept:
        return {"q": f"Принять шаг {accept.group(1)} «{accept.group(2)}»?", "when": "", "urgent": False,
                "then": "шаг закроется, работа пойдёт дальше", "order": (1, 0)}
    if "вынеси человеку" in item:  # ворота: работа стоит, пока человек не выберет
        return {"q": item.split(" — ")[0], "when": "", "urgent": True, "order": (0, 0),
                "then": "работа продолжится — сейчас она стоит и ждёт вашего выбора"}
    head, dash, tail = item.rpartition(" — ")
    if not dash or not WHEN.match(tail):
        head, tail = item, ""
    ref, since, urgent = STEP_REF.search(tail), SINCE.search(tail), bool(URGENT.search(tail))
    first = re.search(r"[^\W\d_]", head)
    if first:
        head = head[:first.start()] + first.group().upper() + head[first.end():]
    order = ((0, 0) if urgent else (1, int(since.group(2)) * 100 + int(since.group(1))) if since
             else (2, float(ref.group(2))) if ref else (3, 0))
    return {"q": head, "when": "" if ref and tail == ref.group(0) else tail, "urgent": urgent, "order": order,
            "then": f"пойдёт {STEP_WORD[ref.group(1)]} {ref.group(2)}" if ref else "пункт закроется, проект пойдёт дальше"}


def need(data):
    """Первый экран: счётчик и карточки — по одной на решение, по проектам, срочное и давнее сверху."""
    e, groups = html.escape, []
    for p in data["projects"]:
        cards = sorted((card(item) for item in p["waiting"]), key=lambda c: c["order"])
        if cards:
            groups.append((p, cards))
    groups.sort(key=lambda g: (g[1][0]["order"], -len(g[1])))
    total = data["waiting"]
    if not groups:
        return ['<p class="count zero">Сейчас от вас ничего не нужно</p>',
                f'<p class="lead">Ждёт вас: <b data-k="waiting-total">{total}</b>. Проекты идут сами.</p>']
    out = [f'<p class="count">Ждёт вас: <b data-k="waiting-total">{total}</b></p>',
           f'<p class="lead">{plural(total, "решение", "решения", "решений")} в {len(groups)} '
           f'{plural(len(groups), "проекте", "проектах", "проектах")}. Самое срочное — сверху.</p>']
    for p, cards in groups:
        title = re.sub(r"^Маршрут:\s*", "", p["title"] or "")
        out.append(f'<div class="group" data-project="{e(p["name"])}"><h2>{e(p["name"])}</h2>'
                   f'<p class="sub">{e(title)} · ждёт: <span data-k="waiting">{len(cards)}</span></p>')
        for c in cards:  # внутри группы — без <div>: сверка measure_page.py считает его концом проекта
            out.append(f'<article class="card{" urgent" if c["urgent"] else ""}">'
                       + ('<span class="badge">срочно</span>' if c["urgent"] else "")
                       + f'<p class="q">{inline(c["q"])}</p><p class="then">После этого: {e(c["then"])}</p>'
                       + (f'<p class="when">Когда: {inline(c["when"])}</p>' if c["when"] else "") + "</article>")
        out.append("</div>")
    return out


def render(data):
    if data.get("public"):
        return render_public(data)
    e, projects = html.escape, data["projects"]
    out = ["<!DOCTYPE html>", '<html lang="ru"><head><meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width,initial-scale=1">',
           "<title>Проводник — что от меня нужно</title>", f"<style>{CSS}</style></head><body>",
           f'<p class="top">Проводник · собрано {e(data["made"])}</p>']
    if data.get("note"):
        out.append(f'<p class="wait" data-k="note">{e(data["note"])}</p>')
    out += need(data)

    out.append('<p class="more">Остальное — смотреть не обязательно</p>')
    out += goals_and_runs(data)

    over, body = 0, ['<div class="scroll"><table class="wide"><tr><th>Проект</th><th>Режим</th><th>Сейчас</th>'
                     '<th class="n">Шагов</th><th class="n">Потолок, заходов</th><th class="n">Израсходовано</th>'
                     '<th class="n">Остаток</th><th>Строка бюджета</th></tr>']
    for p in projects:
        b = p["budget"]
        left = None if b["ceiling"] is None or b["spent"] is None else b["ceiling"] - b["spent"]
        over += left is not None and left < 0
        mark = ' class="n over"' if left is not None and left < 0 else ' class="n"'
        body.append(f'<tr data-project="{e(p["name"])}"><td><b>{e(p["name"])}</b><br><small>{e(p["title"])}<br>'
                    f'{e(p["path"])}</small></td>'
                    + cell("mode", p["mode"]) + cell("now", p["now"] or "открытых шагов нет")
                    + cell("steps", p["steps"], ' class="n"') + cell("ceiling", num(b["ceiling"]), ' class="n"')
                    + cell("spent", num(b["spent"]), ' class="n"') + cell("left", num(left), mark)
                    + f'<td><small>{e(b["text"] or "не записано")}</small></td></tr>')
    body.append("</table></div>")
    out += fold(f'Проекты и расход — <span data-k="projects">{len(projects)}</span>',
                f"сверх бюджета: {over}" if over else "сверх бюджета никого", body)

    sums, broken = {"accepted": 0, "defects": 0, "unmarked": 0}, 0
    body = ['<div class="scroll"><table><tr><th>Проект</th><th>Класс</th>'
            '<th class="n">Принято</th><th class="n">Брак</th><th class="n">Правка без отметки</th>'
            '<th class="n">Доля брака</th></tr>']
    for p in projects:
        d = p["defects"]
        if d["broken"]:
            broken += 1
            body.append(f'<tr data-project="{e(p["name"])}"><td>{e(p["name"])}</td><td colspan="5" class="over">'
                        f'{e(d["broken"])}</td></tr>')
            continue
        for key in sums:
            sums[key] += d[key]
        if not d["classes"]:
            body.append(f'<tr data-project="{e(p["name"])}" data-class=""><td>{e(p["name"])}</td>'
                        '<td class="muted" colspan="5">приёмок не записано</td></tr>')
            continue
        for name, c in sorted(d["classes"].items()):
            share = f"{c['defects'] / c['accepted']:.0%}" + (
                f"–{(c['defects'] + c['unmarked']) / c['accepted']:.0%}" if c["unmarked"] else "")
            body.append(f'<tr data-project="{e(p["name"])}" data-class="{e(name)}"><td>{e(p["name"])}</td>'
                        f"<td>{e(name)}</td>" + cell("accepted", c["accepted"], ' class="n"')
                        + cell("defects", c["defects"], ' class="n"') + cell("unmarked", c["unmarked"], ' class="n"')
                        + cell("share", share, ' class="n"') + "</tr>")
    body.append('</table></div><p class="foot">Доля брака — вилкой: от шагов с отметкой «Брак: шаг N» до них же плюс '
                "правки без отметки. Класс задачи — колонка «Класс» в таблице шагов ROUTE.md.</p>")
    out += fold("Брак по классам задач", f'принято шагов {sums["accepted"]}, брак {sums["defects"]}, правок без '
                f'отметки {sums["unmarked"]}' + (f"; файл проверок не читается: {broken}" if broken else ""), body,
                opened=bool(broken))
    out.append("</body></html>")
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
        elif argv[i] in ("--public", "--json"):
            i += 1
        else:
            print(f"неизвестная опция: {argv[i]}", file=sys.stderr)
            return 2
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
