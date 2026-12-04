#!/usr/bin/env python3
"""Сторож проверки: строитель не видит скрытые сценарии и не ослабляет тесты.

Перед каждым действием агента останавливает:
  1. Любое обращение к папке скрытых сценариев (~/.provodnik/holdout) — кроме
     отдельного процесса сценариста или приёмщика (переменная PROVODNIK_ROLE задаётся
     скриптом holdout.py при запуске процесса; командой в оболочке её не подделать —
     хук смотрит на своё окружение, а не на текст команды).
  2. Самовольную запись приёмки: `steps.py pass … приёмка` пишет только holdout.py.
  3. В проекте с ROUTE.md: изменение или удаление теста, который уже есть в гите, и
     добавление пропуска теста (skip, only, xfail, assert True). Дописывать новые
     тесты можно. Тест правда устарел — строка в route/test-changes.md: путь, почему,
     чьё слово. Её видят ревьюер, аудитор и человек.
  4. Приёмщику и проверяющим sign.py — правки в проекте (аудитору можно route/show/).
     Строителю — запись в route/gates.json и в подписи ~/.provodnik/signed: переходы
     шагов пишет только программа по подписанному отчёту.
  5. Личное человека — история браузера и оболочки, cookie, пароли, связка ключей, почта,
     `.env` чужих проектов, остановка Docker-контейнеров — только с его подтверждением
     в окне Claude Code («ask»): согласие на одно не распространяется на соседнее.

Что НЕ делает: ничего не пишет, не ходит в сеть. Любая ошибка — тихий пропуск с записью в журнал.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOLDOUT_MARKS = ("provodnik/holdout", "PROVODNIK_ROLE", "PROVODNIK_HOLDOUT")
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|specs?)/"
    r"|(^|/)test_[^/]+\.py$|_test\.(py|go|rb)$|\.(test|spec)\.[cm]?[jt]sx?$")
WEAKEN = re.compile(
    r"@pytest\.mark\.(skip|xfail)|pytest\.skip\(|unittest\.skip|\bassert\s+True\b"
    r"|\b(it|test|describe)\.(skip|only|todo)\(|\bx(it|describe|test)\(|\bt\.Skip\(")
BASH_DESTROY = re.compile(
    r"(?:^|[;&|(]\s*|\s)((?:git\s+rm|rm|mv|truncate|sed\s+-i|perl\s+-pi)\s[^;&|]*|>>?\s*[\w./-]+)")
PERMITS = os.path.join("route", "test-changes.md")
CHECKERS = ("code-reviewer", "security-reviewer", "auditor", "critic", "scout")  # роли sign.py
PRIVATE = re.compile(
    r"Library/Application\\* ?Support/[^\"']*/(History|Cookies|Login Data|Web Data|Ya Passman Data"
    r"|Bookmarks|Local State)\b|Library/Safari/|Library/Cookies/|\.binarycookies|Library/Keychains/"
    r"|\bsecurity\s+(find-(generic|internet)-password|dump-keychain)|\.(zsh|bash)_history\b"
    r"|Library/(Messages|Mail)/|Firefox/Profiles/", re.IGNORECASE)
CONTAINERS = re.compile(r"\bdocker\s+(stop|kill|rm|update|pause)\b|\bdocker[\s-]compose\b[^;&|]*\b(down|stop|rm)\b")
ENV_FILE = re.compile(r"((?:~|/)[^\s\"'`;|&]*?/\.env(?:\.[\w-]+)?)(?=$|[\s\"'`;|&])")


def ask(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "Сторож Проводника: " + reason,
    }}, ensure_ascii=False))
    sys.exit(0)


def check_private(tool, blob, cwd):
    """Личные данные и чужие проекты — только с подтверждением человека (Read, Grep, Glob, Bash)."""
    if PRIVATE.search(blob):
        ask("действие читает личные данные человека (история браузера или оболочки, cookie, пароли, "
            "связка ключей, почта). Это решает он сам, по одному случаю: согласие «поищи в папках» "
            "сюда не распространяется. Подтверди, если просил именно это.")
    if tool == "Bash" and CONTAINERS.search(blob):
        ask("команда останавливает или меняет Docker-контейнеры — возможно, чужого проекта. Подтверди.")
    top = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True,
                         text=True, check=False).stdout.strip() or cwd
    for path in ENV_FILE.findall(blob):
        full = os.path.normpath(os.path.expanduser(path))
        if not full.startswith(top.rstrip("/") + "/"):
            ask(f"чтение {path} — секреты другого проекта. Имена ключей можно спросить у человека; "
                "значения не читаются. Подтверди, если это нужно.")


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "Сторож Проводника: " + reason,
    }}, ensure_ascii=False))
    sys.exit(0)


def find_project(start):
    folder = start if os.path.isdir(start) else os.path.dirname(start)
    for _ in range(8):
        if os.path.exists(os.path.join(folder, "ROUTE.md")):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return None


def tracked(project, rel):
    try:
        return subprocess.run(["git", "-C", project, "ls-files", "--error-unmatch", rel],
                              capture_output=True, timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def permitted(project, rel):
    try:
        with open(os.path.join(project, PERMITS), errors="ignore") as handle:
            return any(rel in line for line in handle)
    except OSError:
        return False


def only_added(old, new):
    """Новый текст содержит все строки старого: тест дописан, а не переписан."""
    left = old.splitlines()
    pool = {}
    for line in new.splitlines():
        pool[line] = pool.get(line, 0) + 1
    for line in left:
        if not pool.get(line):
            return False
        pool[line] -= 1
    return True


def check_test_write(tool, data, cwd, role):
    import gate  # noqa: E402  — та же сборка «текста после правки»
    path = data.get("file_path") or data.get("notebook_path") or ""
    path = path if os.path.isabs(path) else os.path.join(cwd, path)
    project = find_project(path)
    if not project:
        return
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(project))
    if role == "приёмщик" and not rel.startswith(".."):
        deny("приёмщик проект не правит: он запускает и описывает, что видит.")
    if role in CHECKERS and not rel.startswith(("..", "route/show/")):
        deny(f"{role} проект не правит: он проверяет и пишет ответ; показ — только в route/show/.")
    if rel == os.path.join("route", "gates.json"):
        deny("route/gates.json пишет только steps.py (через sign.py и holdout.py): переход шага — "
             "по подписанному отчёту проверяющего, а не рукой.")
    if not TEST_FILE.search(rel) or permitted(project, rel):
        return
    old = gate.read(path)
    new = gate.after_edit(tool, data, old) if tool != "NotebookEdit" else None
    how = (f"Если тест правда устарел (поменялось требование), добавь строку в {PERMITS}: "
           f"«{rel} — что меняется и почему — чьё слово» и повтори. Эту строку увидят ревьюер, "
           "аудитор и человек. Если тест падает из-за кода — чини код, а не тест.")
    if new is not None and len(WEAKEN.findall(new)) > len(WEAKEN.findall(old or "")):
        deny(f"в {rel} добавляется пропуск теста или пустая проверка (skip / only / xfail / assert True). "
             "Так проверка становится зелёной, а ошибка остаётся. " + how)
    if old is not None and tracked(project, rel) and (new is None or not only_added(old, new)):
        deny(f"{rel} — тест, который уже есть в гите, а правка меняет или удаляет его строки. "
             "Дописывать новые проверки можно, менять старые — нет. " + how)


def check_bash(command, cwd):
    project = find_project(cwd)
    if not project:
        return
    targets = []  # только то, что команда удаляет, переносит или перезаписывает
    for segment in BASH_DESTROY.findall(command):
        targets += re.findall(r"[\w./-]+", segment)
    for token in targets:
        rel = os.path.relpath(os.path.realpath(os.path.join(cwd, token)), os.path.realpath(project))
        if TEST_FILE.search(rel) and not rel.startswith("..") and os.path.exists(os.path.join(project, rel)) \
                and tracked(project, rel) and not permitted(project, rel):
            deny(f"команда удаляет, переносит или переписывает тест {rel}. Тесты меняются только правкой "
                 f"с разрешением в {PERMITS} (путь, почему, чьё слово). Если тест падает — чини код.")


def main():
    event = json.load(sys.stdin)
    tool, data = event.get("tool_name") or "", event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    role = os.environ.get("PROVODNIK_ROLE", "")
    # куда действие обращается; текст записываемого файла не смотрим, иначе нельзя править сам Проводник
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        blob = str(data.get("file_path") or data.get("notebook_path") or "")
    else:
        blob = json.dumps(data, ensure_ascii=False)

    if role not in ("сценарист", "приёмщик") and any(mark in blob for mark in HOLDOUT_MARKS):
        deny("скрытые сценарии приёмки видит только приёмщик. Строитель получает от него «пройдено N из M» "
             "и описание провалов. Приёмка: python3 " + os.path.join(ROOT, "scripts", "holdout.py")
             + " accept <проект> --step <шаг>; сколько сценариев: holdout.py count <проект>.")

    if tool in ("Read", "Grep", "Glob", "Bash"):
        check_private(tool, blob, cwd)

    if tool != "Read" and "provodnik/signed" in blob.replace("\\", ""):
        deny("подписи проверок пишет только sign.py. Что подписано — python3 "
             + os.path.join(ROOT, "scripts", "sign.py") + " list <проект>.")

    if tool == "Bash":
        command = data.get("command") or ""
        if re.search(r"steps\.py\b.*\bприёмка\b", command) and "--by человек" not in command:
            deny("приёмку записывает только holdout.py accept --step <шаг> по ответу приёмщика. "
                 "Решение человека после эскалации — steps.py … приёмка --by человек --note \"его слова\".")
        if "gates.json" in command and re.search(r">|\btee\b|sed\s+-i|perl\s+-p|open\(|json\.dump|write", command):
            deny("route/gates.json пишет только steps.py (через sign.py и holdout.py), не команда оболочки.")
        if role != "приёмщик":
            check_bash(command, cwd)
    elif tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        check_test_write(tool, data, cwd, role)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # хук никогда не должен ломать работу
        try:
            import journal
            journal.crashed("guard")
        except Exception:  # noqa: BLE001
            pass
