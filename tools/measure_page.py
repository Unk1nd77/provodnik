#!/usr/bin/env python3
"""Сверка страницы tools/page.py с исходными файлами проектов — тест приёмки В3 на настоящих проектах.

Запуск:  python3 tools/measure_page.py <папка проекта> [<папка проекта> …] [--json]

Для каждого проекта считает те же числа заново и другим путём, не через page.py:
  - ждёт слова — открытые «- [ ]» в разделе «Понадобится от тебя» и строки шагов со статусом
    «ждёт приёмки» (прямым разбором текста ROUTE.md);
  - бюджет — потолок и «Израсходовано» из строки «Бюджет» (своим разбором);
  - приёмки — записи «приёмка: pass» в файле проверок route/ (json напрямую);
  - брак и правки без отметки — `scripts/defects.py <проект> --json` отдельным процессом.
Потом собирает страницу page.render и читает числа из её ячеек data-k. Печатает расхождения;
код выхода 1, если они есть, 2 — если переданного пути нет. Только читает папки проектов, ничего не меняет и никуда не отправляет.
"""
import json
import os
import re
import subprocess
import sys
import time
from html.parser import HTMLParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import page  # noqa: E402

CHECKS = os.path.join("route", "gates" + ".json")


class Cells(HTMLParser):
    """Ячейки data-k страницы: {(имя проекта, класс или None): {ключ: текст}}."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.key = {}, None, None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-project" in a:
            self.row = self.rows.setdefault((a["data-project"], a.get("data-class")), {})
        if "data-k" in a:
            self.key = a["data-k"]

    def handle_endtag(self, tag):
        if tag in ("tr", "div"):
            self.row = None

    def handle_data(self, text):
        if self.key and self.row is not None:
            self.row[self.key] = text.strip()
        self.key = None


def shown(value):
    if value is None:
        return "—"
    return str(int(value)) if float(value).is_integer() else f"{value:g}"


def from_files(project):
    """Числа проекта прямо из файлов — без rules, defects и page."""
    with open(os.path.join(project, "ROUTE.md")) as handle:
        route = handle.read()
    part = re.search(r"(?ms)^## Понадобится от тебя\s*$(.*?)(?=^## |\Z)", route)
    asks = [l for l in (part.group(1) if part else "").splitlines()
            if l.strip().startswith("- [ ]") and "<" not in l]
    review = [l for l in route.splitlines() if l.lstrip().startswith("|")
              and l.strip().strip("|").split("|")[-1].strip().lower().startswith("ждёт приёмки")]
    line = re.search(r"(?m)^\*\*Бюджет(?: первой версии)?:\*\*(.*)$", route)
    line = (line.group(1) if line else "").replace("*", "")
    ceiling = re.search(r"потолок\s*[~≈]?\s*(\d+(?:[.,]\d+)?)", line, re.I)
    spent = re.search(r"израсходовано:?\s*[~≈]?\s*(\d+(?:[.,]\d+)?)", line, re.I)
    accepted = 0
    path = os.path.join(project, CHECKS)
    if os.path.exists(path):
        with open(path) as handle:
            for kinds in json.load(handle).get("steps", {}).values():
                accepted += any(r.get("result") == "pass" for r in kinds.get("приёмка", []))
    report = json.loads(subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "defects.py"), project,
                                        "--json"], capture_output=True, text=True, check=True).stdout)
    num = lambda m: shown(float(m.group(1).replace(",", "."))) if m else "—"  # noqa: E731
    return {"waiting": len(asks) + len(review), "ceiling": num(ceiling), "spent": num(spent),
            "accepted": accepted, "journal_accepted": report["accepted"], "defects": report["defects"],
            "unmarked": report["unmarked"]}


def compare(projects):
    projects = [os.path.realpath(os.path.expanduser(p)) for p in projects]
    started = time.monotonic()
    text = page.render(page.collect(projects))
    seconds = round(time.monotonic() - started, 3)
    parser = Cells()
    parser.feed(text)
    out = []
    for project in projects:
        name = os.path.basename(project)
        want = from_files(project)
        row = parser.rows.get((name, None), {})
        classes = [r for (p, c), r in parser.rows.items() if p == name and c]
        got = {"waiting": int(row.get("waiting", "0")),  # ячейка есть, только если проект чего-то ждёт
               "ceiling": row.get("ceiling"), "spent": row.get("spent"),
               "accepted": sum(int(r["accepted"]) for r in classes),
               "defects": sum(int(r["defects"]) for r in classes),
               "unmarked": sum(int(r["unmarked"]) for r in classes)}
        diffs = []
        for key, mine in (("waiting", want["waiting"]), ("ceiling", want["ceiling"]), ("spent", want["spent"]),
                          ("accepted", want["accepted"]), ("accepted", want["journal_accepted"]),
                          ("defects", want["defects"]), ("unmarked", want["unmarked"])):
            if got[key] != mine:
                diffs.append(f"{key}: страница {got[key]!r}, файлы {mine!r}")
        out.append({"project": project, "files": want, "page": got, "diffs": diffs})
    return {"seconds": seconds, "projects": out}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    args = [a for a in argv if not a.startswith("--")]
    if not args or {"--help", "-h"} & set(argv):
        print(__doc__)
        return 0 if {"--help", "-h"} & set(argv) else 1
    for path in args:
        if not os.path.exists(os.path.expanduser(path)):
            print(f"файла нет: {path}", file=sys.stderr)
            return 2
    result = compare(args)
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        for item in result["projects"]:
            f = item["files"]
            print(f"{os.path.basename(item['project'])}: ждёт {f['waiting']}, потолок {f['ceiling']}, "
                  f"израсходовано {f['spent']}, принято {f['accepted']}, брак {f['defects']}, "
                  f"без отметки {f['unmarked']} — " + ("совпадает" if not item["diffs"] else
                                                       "РАСХОЖДЕНИЯ: " + "; ".join(item["diffs"])))
        print(f"Страница собрана за {result['seconds']} с.")
    return 1 if any(i["diffs"] for i in result["projects"]) else 0


if __name__ == "__main__":
    sys.exit(main())
