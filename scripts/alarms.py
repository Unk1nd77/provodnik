#!/usr/bin/env python3
"""Тревожные сигналы в работе строителя: прогон без человека должен остановиться и позвать его.

  alarms.py <проект> --base <коммит> [--limit N] [--json]

Смотрит изменения от base до рабочей папки (коммиты, несохранённое и новые файлы) и ищет:
  - «большой diff» — добавлено и удалено строк больше предела (по умолчанию 400);
  - «проглоченная ошибка» — `except …: pass` или `except …:` и следом одинокий `pass`/`...`;
  - «заглушка» — `raise NotImplementedError`, пометки TODO / FIXME / XXX в добавленном;
  - «правка тестов» — из файла тестов удалены или переписаны строки с проверками (assert…, self.assert…);
  - «печать окружения» — добавленная строка выводит значение из окружения: print с os.environ или
    os.getenv, console.log с process.env, echo/printf переменной …KEY, …TOKEN, …SECRET (прогон 4,
    замечание 13: тест напечатал ключ в журнал). Чтение без печати (os.environ.get) — не сигнал.

Код выхода 1 — сигналы есть, 0 — нет, 2 — не git или нет base. Сам ничего не меняет.
Веха В2 (docs/ROADMAP.md): «аномально большой diff, заглушки, `except: pass`, правка тестов — прогон стоп».
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules  # noqa: E402

LIMIT = 400
EXCEPT = re.compile(r"^\s*except\b[^:]*:\s*(#.*)?$")
EXCEPT_PASS = re.compile(r"^\s*except\b[^:]*:\s*(pass|\.\.\.)\s*(#.*)?$")
LONE_PASS = re.compile(r"^\s*(pass|\.\.\.)\s*(#.*)?$")
STUB = re.compile(r"raise\s+NotImplementedError|#\s*(TODO|FIXME|XXX)\b|\b(TODO|FIXME|XXX):")
CHECK = re.compile(r"^\s*(self\.)?assert\w*\b")
ENV_PRINT = re.compile(
    r"\bprint\s*\(.*\b(os\.environ|os\.getenv|getenv\s*\()"
    r"|\bconsole\.(log|info|warn|error|debug)\s*\(.*\bprocess\.env\b"
    r"|\b(echo|printf)\b.*\$\{?[A-Za-z0-9_]*(KEY|TOKEN|SECRET)[A-Za-z0-9_]*\}?")


def is_test(path):
    name = os.path.basename(path)
    return (path.startswith("tests/") or "/tests/" in path or name.startswith("test_")
            or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts")))


CODE = (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".rb", ".java", ".kt", ".swift", ".c", ".cc",
        ".cpp", ".h", ".cs", ".php", ".sh")


def is_code(path):
    return path.endswith(CODE)


def in_code(text, match):
    """Совпадение не внутри строки в кавычках: пример заглушки в тексте или тесте — не заглушка."""
    if not match:
        return False
    before = text[:match.start()]
    return all(before.count(mark) % 2 == 0 for mark in ('"', "'", "`"))  # `…` — пример в описании


def hunks(project, base):
    """[(файл, номер строки в новом файле или None, '+'/'-', текст)] — от base до рабочей папки."""
    # чужие настройки git (diff.noprefix, mnemonicPrefix, color.ui) ломают разбор «+++ b/» — формат задаём сами
    diff = rules.git(project, "-c", "color.ui=never", "-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false",
                     "diff", "-U0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", base)
    out, old, path, new = [], None, None, 0
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            old = path = None
        elif line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else None
        elif line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            found = re.search(r"\+(\d+)", line)
            new = int(found.group(1)) if found else 0
        elif line.startswith("+") and path:
            out.append((path, new, "+", line[1:]))
            new += 1
        elif line.startswith("-") and (path or old):
            out.append((path or old, None, "-", line[1:]))
    for name in rules.git(project, "ls-files", "--others", "--exclude-standard").splitlines():
        try:
            with open(os.path.join(project, name), errors="ignore") as handle:
                for number, text in enumerate(handle.read().splitlines(), 1):
                    out.append((name, number, "+", text))
        except OSError:
            continue
    return out


def scan(project, base, limit=LIMIT):
    if not rules.git(project, "rev-parse", "--verify", "--quiet", base + "^{commit}"):
        return None
    changes = hunks(project, base)
    found = []
    size = len(changes)
    if size > limit:
        found.append({"kind": "большой diff", "file": "", "line": 0, "text": f"{size} строк при пределе {limit}"})
    previous = {}
    for path, number, sign, text in changes:
        if sign == "+":
            if EXCEPT_PASS.match(text) or (LONE_PASS.match(text) and previous.get(path, ("", 0))[1] == (number or 0) - 1
                                           and EXCEPT.match(previous[path][0])):
                found.append({"kind": "проглоченная ошибка", "file": path, "line": number, "text": text.strip()})
            elif is_code(path) and in_code(text, STUB.search(text)):
                found.append({"kind": "заглушка", "file": path, "line": number, "text": text.strip()})
            elif is_code(path) and in_code(text, ENV_PRINT.search(text)):
                found.append({"kind": "печать окружения", "file": path, "line": number, "text": text.strip()})
            previous[path] = (text, number or 0)
        elif is_test(path) and CHECK.match(text):
            found.append({"kind": "правка тестов", "file": path, "line": 0, "text": "убрано: " + text.strip()})
    return found


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    limit, base = LIMIT, None
    if "--limit" in args:
        i = args.index("--limit")
        try:
            limit = int(args[i + 1])
        except (IndexError, ValueError):
            print(__doc__.strip().splitlines()[2].strip())
            return 2
        del args[i:i + 2]
    if "--base" in args:
        i = args.index("--base")
        if i + 1 >= len(args):
            print(__doc__.strip().splitlines()[2].strip())
            return 2
        base = args[i + 1]
        del args[i:i + 2]
    if len(args) != 1 or not base:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    found = scan(os.path.abspath(args[0]), base, limit)
    if found is None:
        print(f"Не git или нет коммита {base}.")
        return 2
    if as_json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
    elif not found:
        print("Тревожных сигналов нет.")
    else:
        print(f"Тревожные сигналы ({len(found)}) — прогон стоп, нужен человек:")
        for item in found:
            place = f"{item['file']}:{item['line']}" if item["line"] else item["file"]
            print(f"  - {item['kind']}" + (f" · {place}" if place else "") + f" · {item['text']}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
