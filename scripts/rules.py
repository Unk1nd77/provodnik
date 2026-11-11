"""Общее для хуков, статуса и проверялки: пределы, чтение маршрута, быстрые проверки.

Один источник: число предела или правило разбора ROUTE.md живёт только здесь.
Модуль ничего не меняет на диске и никуда не ходит по сети.
"""
import glob
import os
import re
import subprocess

LIMITS = {"light_doc": 6000, "full_doc": 10000, "route": 10000}
BAD_COMMIT = re.compile(r"\b(wip|temp|fixup)\b|черновик|ещё правк|еще правк", re.I)
OPEN = ("в работе", "ждёт")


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
