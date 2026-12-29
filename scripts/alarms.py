#!/usr/bin/env python3
"""Тревожные сигналы в работе строителя: прогон без человека должен остановиться и позвать его.

  alarms.py <проект> --base <коммит> [--limit N] [--json]

Смотрит изменения от base до рабочей папки (коммиты, несохранённое и новые файлы) и ищет:
  - «большой diff» — добавлено и удалено строк больше предела (по умолчанию 400);
  - «проглоченная ошибка» — `except …: pass` или `except …:` и следом одинокий `pass`/`...`;
  - «заглушка» — `raise NotImplementedError`, пометки TODO / FIXME / XXX в добавленном;
  - «правка тестов» — из файла тестов удалены или переписаны строки с проверками (assert…, self.assert…;
    в JS/TS — строка с expect( или assert.);
  - «печать окружения» — добавленная строка выводит значение из окружения: print с os.environ или
    os.getenv, console.log с process.env, echo/printf переменной …KEY, …TOKEN, …SECRET (прогон 4,
    замечание 13: тест напечатал ключ в журнал). Чтение без печати (os.environ.get) — не сигнал;
  - «правка ограды» — изменён файл судьи или оград (.github/, scripts/hooks/, hooks/, factory.json,
    tools/night.py, tools/runner.py, scripts/holdout.py, scripts/alarms.py), а слова задачи
    (route/words.md проекта) этот файл не называют: ослабить ограду ночью — не задача ночи. В список входят
    очередь ночей и тесты судьи; переименование файла ограды — тоже правка. У чужой фабрики к ним добавляются
    файлы из fences.judge её устава (factory.json на коммите base) — их названность в словах не спасает;
  - «секрет» — в добавленной строке или в сообщении коммита от base: токен (sk-…, ghp_…, github_pat_…,
    AKIA…, xox?-…) или печать окружения; ветка уходит в публичный репозиторий (угрозы 14.12, п. 9).
    В сообщении коммита печать окружения внутри "…" или `…` — пример из пересказа проверки, не сигнал;
    токен — сигнал и в кавычках.

Заглушка и печать окружения внутри строки в кавычках — пример, не сигнал. Строку закрывает кавычка того же
вида, что её открыла; экранированная кавычка (\\" и \\') строку не закрывает. Вне .py сигнал даёт и прежний
счёт: чётное число кавычек каждого вида до совпадения.

Код выхода 1 — сигналы есть, 0 — нет, 2 — не git, нет base или неверные аргументы
(--limit — целое число больше нуля). Сам ничего не меняет.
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
JS_CHECK = re.compile(r"\bexpect\(|\bassert\.")
JS = (".js", ".jsx", ".ts", ".tsx")
ENV_PRINT = re.compile(
    r"\bprint\s*\(.*\b(os\.environ|os\.getenv|getenv\s*\()"
    r"|\bconsole\.(log|info|warn|error|debug)\s*\(.*\bprocess\.env\b"
    r"|\b(echo|printf)\b.*\$\{?[A-Za-z0-9_]*(KEY|TOKEN|SECRET)[A-Za-z0-9_]*\}?")


FENCES = (".github/", "scripts/hooks/", "hooks/", "factory.json", "tools/night.py", "tools/runner.py",
          "scripts/holdout.py", "scripts/alarms.py", "docs/runs/night-queue.md",
          # тесты судьи: ослабить их — ослабить приёмку следующих ночей
          "tests/test_holdout.py", "tests/test_alarms.py", "tests/test_hooks.py", "tests/test_night.py",
          "tests/test_runner.py", "tests/test_c1_acceptance.py", "tests/test_fence_pairs.py",
          "tests/test_hook_snapshots.py", "tests/data/hook-snapshots.json", "tests/test_guard_forms.py",
          "tests/test_alarms_exact.py", "tests/test_breakage.py")
TOKEN = re.compile(r"\b(sk-(?:ant-)?[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,}"
                   r"|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,})")


def is_fence(path):
    return path.startswith(FENCES[:3]) or path in FENCES[3:]


def charter_judge(project, base):
    """Файлы судьи чужой фабрики: список fences.judge её устава (factory.json) — по коммиту base, а не по рабочей
    папке: строитель не может вычеркнуть судью из списка той же правкой. Запись с «/» в конце — папка."""
    try:
        data = json.loads(rules.git(project, "show", f"{base}:factory.json") or "{}")
    except ValueError:
        return ()
    fences = data.get("fences") if isinstance(data, dict) else None
    judge = fences.get("judge") if isinstance(fences, dict) else None
    return tuple(p for p in judge if isinstance(p, str) and p) if isinstance(judge, list) else ()


def is_judge(path, judge):
    return any(path == entry or path.startswith(entry.rstrip("/") + "/") for entry in judge)


def words_of(project):
    """Слова задачи владельца (route/words.md — их пишет прогонщик ночи и В1); нет файла — пусто."""
    try:
        with open(os.path.join(project, "route", "words.md"), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


QUEUE = "docs/runs/night-queue.md"


def named(path, words):
    """Файл назван в словах задачи: путь, имя или парный тест — tests/test_<имя>.py к названному <имя>.py
    (ночь про alarms.py по делу правит tests/test_alarms.py). Только отдельным словом: перед ним нет буквы,
    цифры или «_» — «test_alarms.py» не называет alarms.py."""
    def said(what):
        return re.search(r"(?<!\w)" + re.escape(what), words) is not None

    name = os.path.basename(path)
    if said(path) or said(name):
        return True
    return path.startswith("tests/") and name.startswith("test_") and said(name[len("test_"):])


def own_queue_line(changes, words):
    """Правка очереди ночей — только своя строка: каждая изменённая строка — это слова задачи (с галочкой или без)."""
    lines = [text for path, _, _, text in changes if path == QUEUE]
    core = [re.sub(r"^\s*-\s*\[[ x]\]\s*", "", text).strip() for text in lines]
    return bool(lines) and all(c and c[:60] in words for c in core)


def is_test(path):
    name = os.path.basename(path)
    return (path.startswith("tests/") or "/tests/" in path or name.startswith("test_")
            or name.endswith(("_test.py", ".test.js", ".test.ts", ".spec.js", ".spec.ts")))


CODE = (".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".rb", ".java", ".kt", ".swift", ".c", ".cc",
        ".cpp", ".h", ".cs", ".php", ".sh")


def is_code(path):
    return path.endswith(CODE)


def in_code(text, match, path="", marks=('"', "'", "`")):  # `…` — пример в описании
    """Совпадение не внутри строки в кавычках: пример заглушки в тексте или тесте — не заглушка.
    Проход слева направо: строку закрывает только кавычка того же вида, что её открыла, — апостроф в "it's" и
    кавычки в 'a "b"' счёт не переворачивают (ночь 2026-12-24-51). Знак после «\\» внутри "…" и '…' — не кавычка;
    в '…' оболочки (.sh) и в `…` обратная черта — обычный знак: там она строку не продлевает.
    Так строго — только в .py и в сообщении коммита; в остальных языках совпадение считается кодом и тогда,
    когда так говорит прежний счёт по чётности (ревью безопасности 24.12)."""
    if not match:
        return False
    opened, escaped = None, False
    for char in text[:match.start()]:
        if escaped:
            escaped = False
        elif char == "\\" and (opened == '"' or opened == "'" and not path.endswith(".sh")):
            escaped = True
        elif char == opened:
            opened = None
        elif opened is None and char in marks:
            opened = char
    if opened is None:
        return True
    if not path or path.endswith(".py"):  # path="" — сообщение коммита
        return False
    # вне Python кавычка бывает и не строкой (регулярка /'/, комментарий, «\\'» в оболочке, 'a в Rust): там
    # сигналом остаётся и прежний счёт — чётное число кавычек каждого вида; ограда не слабее, чем была
    before = text[:match.start()]
    return all(before.count(mark) % 2 == 0 for mark in marks)


def hunks(project, base):
    """[(файл, номер строки в новом файле или None, '+'/'-', текст)] — от base до рабочей папки."""
    # чужие настройки git (diff.noprefix, mnemonicPrefix, color.ui) ломают разбор «+++ b/» — формат задаём сами
    diff = rules.git(project, "-c", "color.ui=never", "-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false",
                     "diff", "-U0", "--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/", base)
    out, old, path, new = [], None, None, 0
    header = False  # от «diff --git» до первого «@@»: только здесь «--- » и «+++ » — имена файлов
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            old = path = None
            header = True
        elif header and line.startswith("--- "):
            old = line[6:] if line.startswith("--- a/") else None
        elif header and line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            header = False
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
            elif is_code(path) and in_code(text, STUB.search(text), path):
                found.append({"kind": "заглушка", "file": path, "line": number, "text": text.strip()})
            elif is_code(path) and in_code(text, ENV_PRINT.search(text), path):
                found.append({"kind": "печать окружения", "file": path, "line": number, "text": text.strip()})
            previous[path] = (text, number or 0)
        elif is_test(path) and (CHECK.match(text) or path.endswith(JS) and JS_CHECK.search(text)):
            found.append({"kind": "правка тестов", "file": path, "line": 0, "text": "убрано: " + text.strip()})
        if sign == "+" and TOKEN.search(text):
            found.append({"kind": "секрет", "file": path, "line": number, "text": "токен в добавленной строке"})
    words = words_of(project)
    # и пути без строк diff: переименование и смена прав не дают «+/-» в -U0 (ревью 14.12, п. 18а)
    touched = {path for path, _, _, _ in changes if path}
    touched |= set(rules.git(project, "diff", "--name-only", "--no-renames", base).splitlines())
    for path in sorted(p for p in touched if is_fence(p)):
        if not named(path, words) and not (path == QUEUE and own_queue_line(changes, words)):
            found.append({"kind": "правка ограды", "file": path, "line": 0,
                          "text": "файл судьи или оград изменён, а слова задачи его не называют"})
    judge = charter_judge(project, base)
    for path in sorted(p for p in touched if is_judge(p, judge) and not is_fence(p)):
        # судья фабрики назван в словах почти каждой задачи («Мера: check_post.py …») — названность не спасает
        found.append({"kind": "правка ограды", "file": path, "line": 0,
                      "text": "файл судьи фабрики (устав, fences.judge) изменён"})
    for number, text in enumerate(rules.git(project, "log", f"{base}..HEAD", "--format=%B").splitlines(), 1):
        # пример в "…" или `…` («x = "print(os.environ)" — без сигнала») — пересказ проверки, а не печать;
        # токен — сигнал в любом месте; апостроф в сообщении — знак текста, строку не открывает
        if TOKEN.search(text) or in_code(text, ENV_PRINT.search(text), marks=('"', "`")):
            found.append({"kind": "секрет", "file": "сообщение коммита", "line": number, "text": text.strip()[:80]})
    return found


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if {"--help", "-h"} & set(args):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    as_json = "--json" in args
    args = [a for a in args if a != "--json"]
    limit, base = LIMIT, None
    if "--limit" in args:
        i = args.index("--limit")
        try:
            limit = int(args[i + 1])
            if limit <= 0:  # такой предел делает «большим» любой diff — ложная тревога
                raise ValueError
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
