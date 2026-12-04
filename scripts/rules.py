"""Общее для хуков, статуса и проверялки: пределы, чтение маршрута, быстрые проверки.

Один источник: число предела или правило разбора ROUTE.md живёт только здесь.
Модуль ничего не меняет на диске и никуда не ходит по сети.
"""
import glob
import json
import os
import re
import subprocess

LIMITS = {"light_doc": 6000, "full_doc": 10000, "route": 10000}
BAD_COMMIT = re.compile(r"\b(wip|temp|fixup)\b|черновик|ещё правк|еще правк", re.I)
OPEN = ("в работе", "ждёт")
CHECKS = ("ревью", "аудит", "приёмка", "наблюдатель")   # что может требовать колонка «Проверка» у шага
MAX_RETURNS = 3                                # столько возвратов подряд — и дальше решает человек
STATE = os.path.expanduser("~/.claude/provodnik")


def read(path):
    try:
        with open(path, errors="ignore") as handle:
            return handle.read()
    except OSError:
        return ""


def git(project, *args):
    try:
        out = subprocess.run(["git", "-C", project, *args], capture_output=True,
                             text=True, timeout=5)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def line_after(text, label):
    """Значение строки вида «**Метка:** значение» одной строкой."""
    # значение может переноситься на следующие строки — до пустой строки, заголовка или таблицы
    match = re.search(r"\*\*" + re.escape(label) + r":?\*\*:?\s*(.+(?:\n(?![\n#|]|\*\*).+)*)", text)
    return re.sub(r"\s+", " ", match.group(1)).strip() if match else ""


def section(text, title):
    match = re.search(r"(?ms)^## " + re.escape(title) + r"[^\n]*\n(.*?)(?=^## |\Z)", text)
    return match.group(1).strip() if match else ""


def route_info(project):
    """Что записано в ROUTE.md проекта; None, если маршрута нет."""
    route = read(os.path.join(project, "ROUTE.md"))
    if not route:
        return None
    head = route[:800]
    current = ""
    for status in OPEN:
        for row in route.splitlines():
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            if row.lstrip().startswith("|") and len(cells) >= 3 and cells[-1] == status:
                current = f"{cells[0]}. {cells[1]} — {status}"
                break
        if current:
            break
    milestone = section(route, "Текущая веха").splitlines()[:1]
    hired = [r for r in section(route, "Бригада").splitlines()
             if r.startswith("|") and "---" not in r and "Кто" not in r]
    journal = [r for r in section(route, "Журнал").splitlines() if r.strip().startswith(("-", "|"))]
    return {
        "title": (re.search(r"^# (.+)", route, re.M) or [None, ""])[1].strip(),
        "product": "Продукт" in head,
        "light": "лёгкое" in head.lower(),
        "ready": line_after(route, "Готово, когда"),
        "scale": line_after(route, "Масштаб"),
        "budget": line_after(route, "Бюджет первой версии") or line_after(route, "Бюджет"),
        "current": current,
        "milestone": milestone[0].strip() if milestone else "",
        "brigade": len(hired),
        "journal": journal[-3:],
        "size": len(route),
    }


def quick_checks(project, only_fixable=False):
    """Нарушения, которые видно без записи диалога. Список строк; пустой — всё в порядке.

    only_fixable: для хуков — про гит смотреть только последний коммит, потому что
    старую историю не переписать и напоминать о ней бесполезно.
    """
    info = route_info(project)
    if info is None:
        return []
    found = []
    if not info["scale"]:
        found.append("в ROUTE.md не назван масштаб (закон 1)")
    if not info["budget"]:
        found.append("в ROUTE.md не записан бюджет (закон 3)")
    if info["size"] > LIMITS["route"]:
        found.append(f"ROUTE.md — {info['size']} знаков при пределе {LIMITS['route']}: "
                     "завершённое перенести в route/archive/ (закон 2)")
    limit = LIMITS["light_doc"] if info["light"] else LIMITS["full_doc"]
    for path in sorted(glob.glob(os.path.join(project, "docs", "product", "*.md"))):
        name = os.path.basename(path)
        if name == "costs.md":
            continue
        size = len(read(path))
        if size > limit:
            found.append(f"{name} — {size} знаков при пределе {limit}: "
                         "оставить решения, убрать рассуждения (закон 2)")
    route = read(os.path.join(project, "ROUTE.md"))
    new_style = "Порог цены разговора" in route or any(step["need"] for step in steps_table(project))
    if new_style and not line_after(route, "Хорошо, когда"):
        found.append("в ROUTE.md нет строки «Хорошо, когда»: кто этим пользуется и по чему человек поймёт, "
                     "что результат хороший, а не просто работает (закон 5)")
    found += gate_checks(project)
    found += work_checks(project, route)
    depth = "-1" if only_fixable else "-20"
    bad = [s for s in git(project, "log", depth, "--format=%s").splitlines() if BAD_COMMIT.search(s)]
    if bad:
        found.append(f"в истории {len(bad)} коммит(ов) с черновиком или мусорным названием, "
                     f"например «{bad[0][:50]}» (закон 8)")
    tracked = git(project, "ls-files").splitlines()
    secrets = [f for f in tracked if re.search(r"(^|/)\.env$|\.pem$|\.key$", f)]
    if secrets:
        found.append(f"в репозитории лежит файл с секретами: {secrets[0]} (закон 8)")
    return found


CODE_EXT = re.compile(r"\.(py|js|mjs|cjs|ts|tsx|jsx|rs|go|java|kt|swift|rb|php|cs|vue|svelte|astro|sh)$")
PATCH_LOOP = (5, 12)
STEP_REF = re.compile(r"шаг\s*\d|\bAC-\d", re.IGNORECASE)   # файл кода в 5 из последних 12 коммитов — латание, а не работа


def nested_route(project, rel):
    """Файл принадлежит вложенному проекту со своим ROUTE.md — его проверяют по его маршруту."""
    folder = os.path.dirname(rel)
    while folder:
        if os.path.exists(os.path.join(project, folder, "ROUTE.md")):
            return True
        folder = os.path.dirname(folder)
    return False


def work_checks(project, route):
    """Работа, которую не видно по шагам: таблица без проверок, код без открытого шага, латание одного файла."""
    found = []
    tables = re.findall(r"(?m)^\|\s*(?:№|#)\s*\|\s*Шаг\s*\|.*Статус.*$", route)
    if any("Проверка" not in head for head in tables):
        found.append("в ROUTE.md таблица шагов без колонки «Проверка»: такие шаги закрываются без ревью и "
                     "аудита и невидимы для хуков — добавь колонку «Кто» и «Проверка» (закон 5)")
    log = git(project, "log", f"-{PATCH_LOOP[1]}", "--format=tformat:__C__%s", "--name-only", "--relative", "--", ".")
    blocks = [block.split("\n") for block in log.split("__C__")[1:]]
    subjects = [b[0] for b in blocks]
    commits = [[f for f in b[1:] if f.strip() and not nested_route(project, f)] for b in blocks]
    if (commits and any(CODE_EXT.search(f) and not f.startswith("route/") for f in commits[0])
            and not any(s["status"].lower().startswith("в работе") for s in steps_table(project))):
            found.append("код меняется, а ни один шаг в ROUTE.md не «в работе»: работа идёт вне маршрута — "
                         "заведи шаг с проверкой или скажи человеку, что это вне маршрута и сколько стоит (закон 8)")
    counts = {}
    if any("route/gates.json" in files for files in commits):
        return found  # шаги проходят проверки — частые правки одного файла здесь обычная работа
    for subject, files in zip(subjects, commits):
        if STEP_REF.search(subject):
            continue  # правка по шагу маршрута — не заплатка
        for name in set(files):
            if CODE_EXT.search(name):
                counts[name] = counts.get(name, 0) + 1
    hot = sorted((n for n, c in counts.items() if c >= PATCH_LOOP[0]), key=lambda n: -counts[n])
    if hot:
        found.append(f"{hot[0]} правился в {counts[hot[0]]} из последних {len(commits)} коммитов — это латание: "
                     "остановись, разбери, почему заплатки не держатся, и вынеси человеку смену подхода "
                     "или разведку готового (закон 9)")
    return found


# ---------- переходы шагов ----------

def steps_table(project):
    """Строки таблиц шагов из ROUTE.md: номер, название, кто, статус, требуемые проверки."""
    out, head = [], None
    for row in read(os.path.join(project, "ROUTE.md")).splitlines():
        if not row.lstrip().startswith("|"):
            head = None
            continue
        cells = [c.strip() for c in row.strip().strip("|").split("|")]
        if "Статус" in cells and cells[0] in ("№", "#"):
            head = {name: i for i, name in enumerate(cells)}
            continue
        if head is None or set(cells[0]) <= set("-: ") or len(cells) < len(head):
            continue
        need = cells[head["Проверка"]].lower() if "Проверка" in head else ""
        out.append({"id": cells[0], "name": cells[1] if len(cells) > 1 else "",
                    "who": cells[head["Кто"]] if "Кто" in head else "",
                    "status": cells[head["Статус"]],
                    "need": [k for k in CHECKS if k in need]})
    return out


def gates(project):
    """Записанные проверки шагов. Файла нет — пусто; файл битый — ошибка, а не «проверок не было»."""
    path = os.path.join(project, "route", "gates.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as handle:
            data = json.load(handle)
    except ValueError as error:
        raise ValueError(f"route/gates.json не читается ({error}) — восстанови файл из гита") from error
    return data if isinstance(data, dict) else {}


def returns_in_a_row(history):
    count = 0
    for row in reversed(history):
        if row.get("result") != "return":
            break
        count += 1
    return count


def gate_checks(project):
    """Шаг «готово» без записанной проверки; проверка, вернувшая работу MAX_RETURNS раз подряд."""
    try:
        done = gates(project).get("steps", {})
    except (OSError, ValueError):
        return ["route/gates.json не читается — записи о проверках шагов потеряны, восстанови файл из гита"]
    found = []
    for step in steps_table(project):
        for kind in step["need"]:
            history = done.get(step["id"], {}).get(kind, [])
            if returns_in_a_row(history) >= MAX_RETURNS:
                found.append(f"шаг {step['id']}: {kind} вернуло работу {MAX_RETURNS} раза подряд — не чини дальше, "
                             "вынеси человеку с вариантами (steps.py)")
            elif step["status"].lower().startswith("готово") and not (history and history[-1].get("result") == "pass"):
                found.append(f"шаг {step['id']} отмечен «готово», но {kind} не пройдено: проведи и запиши "
                             f"`steps.py pass <проект> {step['id']} {kind} …` или верни статус «в работе»")
    return found


# ---------- что ждёт человека ----------

def projects(save=None):
    """Проекты, в которых работал Проводник (их запоминает хук начала сессии)."""
    path = os.path.join(STATE, "projects.json")
    if save is not None:
        os.makedirs(STATE, exist_ok=True)
        with open(path, "w") as handle:
            json.dump(sorted(save), handle, ensure_ascii=False, indent=1)
        return set(save)
    try:
        with open(path) as handle:
            return {p for p in json.load(handle) if isinstance(p, str)}
    except (OSError, ValueError):
        return set()


def waiting(project):
    """Что в проекте ждёт человека. None — проекта больше нет."""
    route = read(os.path.join(project, "ROUTE.md"))
    if not route:
        return None
    out = [re.sub(r"^- \[ \]\s*", "", line.strip()) for line in section(route, "Понадобится от тебя").splitlines()
           if line.strip().startswith("- [ ]") and "<" not in line]
    for step in steps_table(project):
        status = step["status"].lower()
        if "ждёт приёмки" in status or "need me" in status or "нужен ты" in status:
            out.append(f"шаг {step['id']} «{step['name'][:60]}» ждёт твоей приёмки")
    out += [p for p in gate_checks(project) if "вынеси человеку" in p]
    return out
