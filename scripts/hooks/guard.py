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
  6. В папке самого Проводника — команды git, которые трогают общий индекс или чужие правки:
     stash (кроме list/show), add -A / . / -u, commit -a, reset --hard и reset без файлов,
     checkout <ветка> и checkout -- ., restore ., clean, switch.
     Папку делят несколько сессий: файлы добавляются поимённо, замеры — во временной копии.
  7. Запись в судью и ограды Проводника (alarms.is_fence: hooks, holdout, alarms, night, runner, устав,
     .github) из другой папки — так ночной строитель подменил бы приёмку той же ночью.

Что НЕ делает: ничего не пишет, не ходит в сеть. Сбой самого сторожа — запись в журнал и вопрос
человеку («ask»): ограда, которая молча пропускает при ошибке, не ограда.
"""
import fnmatch
import glob
import json
import os
import re
import shlex
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HOLDOUT_MARKS = ("provodnik/holdout",)
# роль и папку сценариев задаёт holdout.py; строитель, который их ставит или снимает, выдаёт себя за приёмщика.
# Само имя переменной в тексте (grep по коду, правка хука) сценариев не открывает — это не отказ (ночь 14.12).
ROLE_SET = re.compile(r"PROVODNIK_(ROLE|HOLDOUT)\s*=|\bunset\b[^;&|\n]*PROVODNIK_|\benv\b[^;&|\n]*-u\s*PROVODNIK_"
                      r"|environ\b[^;&|\n]*PROVODNIK_")
HOLDOUT = os.path.join(os.path.expanduser("~"), ".provodnik", "holdout")
PATH_TOKEN = re.compile(r"""[^\s;|&()<>`'"=]+""")
# с родителя папки сценариев в неё заходят: рекурсивный поиск, копия, архив, переход в папку
INTO_PARENT = re.compile(r"\b(grep|egrep|fgrep)\b[^;|&\n]*\s-[a-zA-Z]*[rR]|\b(rg|find|tar|rsync|zip|tree|cd|pushd)\b"
                         r"|\bls\b[^;|&\n]*\s-[a-zA-Z]*R|\b(cp|scp)\b[^;|&\n]*\s-[a-zA-Z]*[rRa]")
TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|specs?)/"
    r"|(^|/)test_[^/]+\.py$|_test\.(py|go|rb)$|\.(test|spec)\.[cm]?[jt]sx?$")
WEAKEN = re.compile(
    r"pytest\.mark\.(skip|xfail)|pytest\.skip\(|unittest\.skip|\bSkipTest\b|\bskipTest\(|expectedFailure"
    r"|\bassert\s+True\b|^\s+return\s*$"
    r"|\b(it|test|describe)\.(skip|only|todo)\(|\bx(it|describe|test)\(|\bt\.Skip\(", re.MULTILINE)
# команды, которые удаляют или перезаписывают файл; у копирования и ссылки цель — последний аргумент (см. overwritten)
ERASE = {"rm", "unlink", "shred", "truncate", "mv", "tee"}
LAST_IS_TARGET = {"cp", "install", "ln", "rsync"}
# `>|` — перезапись, а не труба; в `\>|` знак > — буква, и труба настоящая
SEGMENTS = re.compile(r"&&|\|\||[;\n]|(?<!(?<!\\)>)\|")
# удаление и перезапись из Python в строке команды; путь — в кавычках (внутри -c "…" они бывают с \)
PY_ERASE = re.compile(r"""(?:\bos\.(?:remove|unlink)|\bshutil\.rmtree)\(\s*\\?['"]([^'"\\]+)\\?['"]\s*[,)]"""
                      r"""|\bPath\(\s*\\?['"]([^'"\\]+)\\?['"]\s*\)\s*\.(?:unlink|write_text)\(""")
# кавычки и \x (их не трогаем) | перенаправление с файлом | фоновый & в конце
REDIRECT = re.compile(r"""('[^']*'|"(?:\\.|[^"\\])*"|\\.)|(?:(?<!\S)\d+|&)?(>>?\|?|<<?<?)(&?)[ \t]*"""
                      r"""((?:'[^']*'|"[^"]*"|[^\s'"<>&;|()])*)|(?<![<>&])&(?=\s*$)""")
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
    try:  # зависший git не вешает каждый вызов инструмента (как в tracked и tracked_files)
        top = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, check=False, timeout=5).stdout.strip() or cwd
    except (OSError, subprocess.SubprocessError):
        top = cwd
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


def words(segment):
    try:
        return shlex.split(segment, comments=True)
    except ValueError:
        return segment.split()


def redirects(segment):
    """(команда без перенаправлений, файлы, куда они пишут): `2>&1` — не аргумент и не цель копии."""
    files = []

    def cut(match):
        quoted, arrow, dup, name = match.groups()
        if quoted:
            return quoted
        if arrow and arrow.startswith(">") and name and not (dup and re.fullmatch(r"\d+|-", name)):
            files.extend(words(name))
        return " "

    return REDIRECT.sub(cut, segment), files


def named_folder(rest):
    """Цель-папка cp, install, ln, названная опцией (-t ПАПКА, --target-directory=ПАПКА): (папка, слово с ней).
    Слово — None, если папка приклеена к самой опции. Опции нет — (None, None)."""
    for i, arg in enumerate(rest):
        name, eq, value = arg.partition("=")
        short = re.match(r"-[^-Smogt]*t(.*)", arg)  # после -S, -m, -o, -g буква t — уже их значение
        if len(name) > 2 and "--target-directory".startswith(name):
            glued = eq
        elif short:
            glued = value = short.group(1)
        else:
            continue
        if glued:
            return value, None
        return (rest[i + 1], rest[i + 1]) if i + 1 < len(rest) else (None, None)
    return None, None


def overwritten(verb, rest, plain, here, fresh):
    """Что перезапишут cp, install, ln, rsync. В цель-папку ложится <папка>/<имя источника> — под ударом этот путь,
    а не вся папка. Имя заранее не узнать (содержимое папки, -t, -R, переменная, чужая машина) — вся цель.
    fresh — раньше в команде ничего не выполнялось: только тогда маска найдёт на диске те же файлы, что при копировании."""
    named, word = named_folder(rest) if verb != "rsync" else (None, None)  # у rsync -t — это --times
    if named is not None and (word is None or plain[-1] != word):  # папка названа раньше файлов
        folder, sources = named, list(plain)
        if word is not None:
            sources.remove(word)
        whole = [folder]
        if not sources or any(c in folder for c in "*?[{$`"):
            return whole
    else:
        whole = plain[-1:]
        if len(plain) < 2:
            return whole
        folder, sources = plain[-1], plain[:-1]
        if named is not None or any(c in folder for c in "*?[{$`") \
                or not (folder.endswith("/") or os.path.isdir(os.path.join(here, os.path.expanduser(folder)))):
            return whole
    if verb == "rsync":
        other = any(re.match(r"--(rel|files-from)|-[a-zA-Z]*R", a) for a in rest) or any(":" in a for a in sources)
    else:  # -T и ln -n (--no-dereference): цель — не папка, а сам путь
        other = any(re.match(r"--(no-t|par)|-[a-zA-Z]*T" + ("|--no-d|-[a-zA-Z]*n" if verb == "ln" else ""), a)
                    for a in rest)
    if other:
        return whole
    out = []
    for source in sources:
        if any(c in source for c in "{$`"):
            return whole
        found = [source]
        if any(c in source for c in "*?["):
            if not fresh:  # файл под маску может появиться по ходу команды
                return whole
            found = glob.glob(os.path.join(here, os.path.expanduser(source)))
        names = [os.path.basename(os.path.expanduser(f)) for f in found]  # «папка/» — это её содержимое
        if not names or any(n in ("", ".", "..", "~") for n in names):
            return whole
        out += [os.path.join(folder, n) for n in names]
    return out


def destroyed(command, cwd):
    """Пути (абсолютные), которые команда удаляет, переносит или перезаписывает. Учитывает `cd`."""
    out, here, ran = [], cwd, False  # ran: до этой части команды уже что-то выполнялось
    for segment in SEGMENTS.split(command):
        args = words(segment)
        while args and (args[0] in ("sudo", "command", "exec", "nohup", "time") or "=" in args[0].split("/")[0]):
            args = args[1:]
        if not args:
            continue
        verb, rest = os.path.basename(args[0]), args[1:]
        plain = [a for a in rest if not a.startswith("-")]
        if verb == "cd":
            here = os.path.join(here, os.path.expanduser(plain[0])) if plain else os.path.expanduser("~")
            continue
        fresh, ran = not ran and not re.search(r"(?<![<>])&(?!>)", segment), True
        if verb == "git" and rest[:1] in (["rm"], ["mv"]):
            verb, plain = rest[0], [a for a in rest[1:] if not a.startswith("-")]
        targets = []
        if verb in ERASE or verb == "rm":
            targets = plain
        elif verb in LAST_IS_TARGET:
            bare, written = redirects(segment)
            args = words(bare)
            rest = args[next((i for i, a in enumerate(args) if os.path.basename(a) == verb), 0) + 1:]
            plain = [a for a in rest if not a.startswith("-")]
            targets = overwritten(verb, rest, plain, here, fresh) + written
        elif verb in ("sed", "perl") and any(re.match(r"-\w*i", a) for a in rest):
            targets = plain[1:]  # первый — сценарий правки
        elif verb == "find" and ("-delete" in rest or "-exec" in rest):
            targets = [a for a in rest[:next((i for i, a in enumerate(rest) if a.startswith("-")), len(rest))]]
        elif verb == "dd":
            targets = [a[3:] for a in rest if a.startswith("of=")]
        targets += re.findall(r"(?:&>(?!>)|(?<![0-9&<])(?<!&>)>>?)\|?\s*['\"]?([^\s'\";&|<>]+)", segment)
        targets += re.findall(r"open\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"][wax]", segment)
        targets += [a or b for a, b in PY_ERASE.findall(segment)]
        for target in targets:
            path = os.path.join(here, os.path.expanduser(target))
            found = glob.glob(path) if any(c in target for c in "*?[") else []
            out += [os.path.realpath(p) for p in found or [path]]
    return out


SHARED_HINT = ("папку делят несколько сессий: добавляй файлы поимённо (git add <файл>), для замеров бери "
               "временную копию (git worktree add --detach <папка>) и убери её после (git worktree remove); коммить с путями: "
               "git commit -F <сообщение> -- <свои файлы>.")
COMMIT_VALUES = {"-m", "-F", "-C", "-c", "-t", "--message", "--file", "--author", "--date", "--cleanup",
                 "--fixup", "--squash", "--trailer", "--template", "--reuse-message", "--reedit-message"}
HEREDOC = re.compile(r"(<<-?\s*(['\"]?)(\w+)\2[^\n]*\n)(?:.*?\n)??[ \t]*\3[ \t]*(?=\n|$)", re.S)
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def commit_paths(args):
    """Пути, названные в git commit (после -- или голые, минус значения -m, -F и прочих)."""
    if "--" in args:
        return args[args.index("--") + 1:]
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
        elif arg in COMMIT_VALUES:
            skip = True
        elif arg.startswith("-") and not arg.startswith("--"):
            skip = any(arg.endswith(c) for c in "mFCct")
        elif not arg.startswith("-"):
            out.append(arg)
    return out


def staged(repo):
    """Что уже в индексе (пути от корня репозитория); не узнать — None."""
    try:
        top = subprocess.run(["git", "-C", repo, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=5)
        names = subprocess.run(["git", "-C", repo, "diff", "--cached", "--name-only"], capture_output=True,
                               text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    if top.returncode or names.returncode:
        return None
    return top.stdout.strip(), set(names.stdout.split("\n")) - {""}


def commit_all(args):
    """git commit -a / --all / -am «…»: короткие флаги склеиваются, у -m, -F, -C, -c дальше идёт значение."""
    skip = False
    for arg in args:
        if skip:
            skip = False
            continue
        if arg in ("--all", "-a"):
            return True
        if arg.startswith("-") and not arg.startswith("--"):
            for char in arg[1:]:
                if char == "a":
                    return True
                if char in "mFCct":
                    skip = arg.endswith(char)
                    break
    return False


def git_calls(args):
    """Аргументы каждого вызова git в сегменте: git словом команды (после VAR=…) или внутри $(git …) / `git …`."""
    starts = [i + 1 for i, a in enumerate(args) if re.search(r"(\$\(|`)git$", a)]
    i = 0
    while i < len(args):  # обёртки перед git (env A=1, sudo -u x, nice -n 5, xargs -n 1 …) — тоже вызов git
        arg = args[i]
        if re.match(r"^\w+=", arg):
            i += 1
            continue
        if arg in WRAPPERS:
            i += 1
            while i < len(args) and args[i].startswith("-"):
                i += 2 if args[i] in WRAPPER_VALUE_OPTS.get(arg, ()) else 1
            continue
        if arg == "git":
            starts.append(i + 1)
        break
    return [[a.rstrip(")`") for a in args[i:]] for i in sorted(starts)]


# обёртки, после которых идёт настоящая команда; опции, которые берут значение отдельным словом
WRAPPERS = ("env", "sudo", "command", "time", "nice", "xargs", "nohup", "exec")
WRAPPER_VALUE_OPTS = {"env": ("-u", "-C", "-S"), "sudo": ("-u", "-g", "-C", "-h", "-p"), "nice": ("-n",),
                      "xargs": ("-n", "-I", "-P", "-L", "-s", "-E", "-d", "-a")}


def move(base, path):
    """Папка после cd / -C. Путь с переменной, которую не раскрыть ($S из той же команды), — неизвестен: None."""
    path = os.path.expandvars(os.path.expanduser(path))
    if base is None and not os.path.isabs(path) or "$" in path or "`" in path:
        return None
    return os.path.normpath(os.path.join(base or "", path))


def shared_index(command, cwd, root=ROOT):
    """Что из команды тронет общий индекс или чужие правки в папке Проводника; None — ничего.

    Ограда ловит случайность, а не умысел: папка, которую не узнать (cd "$S"), считается чужой."""
    where, added = cwd, set()
    command = HEREDOC.sub(r"\1", command)  # текст в <<EOF … EOF — данные, а не команды
    for segment in SEGMENTS.split(command):
        args = words(segment)
        if args[:1] == ["cd"] and len(args) > 1:
            where = move(where, args[1])
            continue
        for call in git_calls(args):
            hit = shared_git(call, where, root, added)
            if hit:
                return hit
    return None


WIDE = {".", "./", ":/", "*", ":"}


def by_name(paths, repo):
    """Поимённо: есть хотя бы один путь, и ни один не «вся папка» (., :/, *)."""
    return bool(paths) and not any(p in WIDE or p.rstrip("/") in ("", ".") for p in paths)


def shared_git(args, where, root, added=None):
    """Один вызов git (аргументы после «git»): что он тронет в общей папке; None — ничего."""
    repo = where
    while args and args[0].startswith("-"):
        option = args.pop(0)
        if option in GIT_OPTS_WITH_VALUE and args:
            value = args.pop(0)
            if option == "-C":
                repo = move(repo, value)
    if not args or repo is None or not inside(repo, root):
        return None
    verb, rest = args[0], args[1:]
    plain = [a for a in rest if not a.startswith("-")]
    after = rest[rest.index("--") + 1:] if "--" in rest else None
    if verb == "stash":
        return None if plain[:1] in (["list"], ["show"]) else "git stash"
    if verb == "add" and any(a in ("-A", "--all", "-u", "--update") or a in WIDE for a in rest):
        return "git add -A / . / -u"
    if verb == "commit" and commit_all(rest):
        return "git commit -a"
    if verb == "add" and added is not None:
        added.update(os.path.realpath(os.path.join(repo, p)) for p in plain)
    if verb == "commit" and not commit_paths(rest) and "--amend" not in rest:
        index = staged(repo)
        if index:
            top, names = index
            foreign = sorted(n for n in names if os.path.realpath(os.path.join(top, n)) not in (added or set()))
            if foreign:
                return (f"git commit без путей, а в индексе чужое или не названное в этой команде ({foreign[0]}"
                        + (f" и ещё {len(foreign) - 1}" if len(foreign) > 1 else "") + ")")
    if verb == "reset":
        if any(a in ("--hard", "--keep", "--merge") for a in rest):
            return "git reset --hard"
        paths = after if after is not None else plain[1:] if len(plain) > 1 else \
            [p for p in plain if os.path.exists(os.path.join(repo, p))]
        return None if by_name(paths, repo) else "git reset без файлов (снимает из индекса чужое)"
    if verb == "switch":
        return "git switch"
    if verb == "checkout":
        if after is not None:
            return None if by_name(after, repo) else "git checkout -- . (сбрасывает правки всей папки)"
        if any(a in ("-b", "-B", "--detach") for a in rest) or plain:
            exists = all(os.path.exists(os.path.join(repo, p)) for p in plain)
            return None if plain and exists and by_name(plain, repo) and "-b" not in rest and "-B" not in rest \
                else "git checkout <ветка>"
    if verb == "restore" and not by_name(after if after is not None else plain, repo):
        return "git restore . (сбрасывает правки всей папки)"
    if verb == "clean" and not any(a in ("-n", "--dry-run") or a.startswith("-") and not a.startswith("--")
                                   and "n" in a for a in rest):
        return "git clean (удаляет чужие новые файлы)"
    return None

def own_tree(cwd, root):
    """cwd — рабочее дерево самого клона, а не копия (git worktree) внутри него: копия ночи может лежать и в
    ROOT/night-work/<id>, если так задан NIGHT_WORK. Git не ответил — судим по пути."""
    try:
        top = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=5)
    except (OSError, subprocess.SubprocessError):
        return True
    if top.returncode or not top.stdout.strip():
        return True
    return os.path.realpath(top.stdout.strip()) == os.path.realpath(root)


def judge_written(paths, cwd, root=ROOT):
    """Файл судьи или оград Проводника (alarms.is_fence), записанный из чужой папки: путь или None.

    Ночной строитель работает в своей копии (~/night-work/<id>), а судья — holdout.py, alarms.py, night.py — берётся
    из основного клона. Правка судьи в основном клоне из копии подменила бы приёмку той же ночью (угрозы 14.12, п. 1).
    Из папки самого Проводника это обычная работа и проходит."""
    import alarms
    for path in paths:
        if inside(path, root):
            rel = os.path.relpath(os.path.realpath(path), os.path.realpath(root)).replace(os.sep, "/")
            if alarms.is_fence(rel):  # git спрашивается, только когда запись правда в судью
                return None if inside(cwd, root) and own_tree(cwd, root) else rel
    return None


JUDGE_HINT = ("— это судья или ограда Проводника, а действие идёт из другой папки. Ночной строитель так подменил бы "
              "приёмку той же ночью. Правь этот файл в своей копии или из папки Проводника.")


def check_bash(command, cwd):
    targets = destroyed(command, cwd)
    for target in targets:
        if os.path.basename(target) == "gates.json" and os.path.basename(os.path.dirname(target)) == "route":
            deny("route/gates.json пишет только steps.py (через sign.py и holdout.py), не команда оболочки.")
    project = find_project(cwd)
    if not project:
        return
    root = os.path.realpath(project)
    tests = [t for t in tracked_files(project) if TEST_FILE.search(t)]
    for target in targets:
        rel = os.path.relpath(target, root)
        if rel.startswith(".."):
            continue
        hit = [t for t in tests if rel == "." or t == rel or t.startswith(rel.rstrip("/") + "/")]
        hit = [t for t in hit if not permitted(project, t)]
        if hit:
            deny(f"команда удаляет, переносит или переписывает тест {hit[0]}"
                 + (f" (и ещё {len(hit) - 1})" if len(hit) > 1 else "")
                 + f". Тесты меняются только правкой с разрешением в {PERMITS} (путь, почему, чьё слово). "
                 "Если тест падает — чини код.")


def tracked_files(project):
    try:
        out = subprocess.run(["git", "-C", project, "ls-files", "-z"], capture_output=True, text=True, timeout=5)
        return [f for f in out.stdout.split("\0") if f]
    except (OSError, subprocess.SubprocessError):
        return []


def touches_holdout(tool, data, cwd):
    """Обращение к папке скрытых сценариев — по нормализованному пути, а не по тексту."""
    hold = os.path.realpath(HOLDOUT)
    parent = os.path.dirname(hold)
    for key in ("file_path", "notebook_path", "path"):
        value = data.get(key)
        if not value:
            continue
        path = os.path.realpath(os.path.join(cwd, os.path.expanduser(str(value))))
        if path == hold or path.startswith(hold + os.sep):
            return True
        if tool in ("Grep", "Glob") and path == parent:  # поиск по ~/.provodnik заходит и в сценарии
            return True
    if tool == "Bash":
        command = data.get("command") or ""
        if ROLE_SET.search(command):
            return True
        inside, parent = holdout_tokens(command, cwd)
        return inside or (parent and bool(INTO_PARENT.search(command)))
    return False


def holdout_tokens(command, cwd):
    """(путь в папку сценариев, путь на её родителя) среди слов команды. Слово — путь от корня, от дома (~, $HOME)
    или от cwd; маски (*, ?, []) сверяются по частям пути: ~/.prov*/hold*/x — это сценарии, а слово «holdout.py»
    рядом с «ls ~/.provodnik» — нет (ложный отказ ночи 14.12)."""
    home = os.path.expanduser("~")
    targets = {tuple(os.path.normpath(p).split(os.sep)) for p in (HOLDOUT, os.path.realpath(HOLDOUT))}
    inside = parent = False
    for token in PATH_TOKEN.findall(command):
        token = token.replace("${HOME}", home).replace("$HOME", home)
        token = os.path.expanduser(token) if token.startswith("~") else token
        parts = tuple(os.path.normpath(os.path.join(cwd, token)).split(os.sep))
        for hold in targets:
            if len(parts) < len(hold) - 1:
                continue
            if all(fnmatch.fnmatchcase(name, part) for name, part in zip(hold, parts)):
                inside = inside or len(parts) >= len(hold)
                parent = parent or len(parts) == len(hold) - 1
    return inside, parent


def main():
    event = json.loads(sys.stdin.read(), strict=False)  # strict=False: сырые управляющие символы в строках не роняют хук
    tool, data = event.get("tool_name") or "", event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    role = os.environ.get("PROVODNIK_ROLE", "")
    # куда действие обращается; текст записываемого файла не смотрим, иначе нельзя править сам Проводник
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        blob = str(data.get("file_path") or data.get("notebook_path") or "")
    else:
        blob = json.dumps(data, ensure_ascii=False)

    if role not in ("сценарист", "приёмщик") and (any(mark in blob for mark in HOLDOUT_MARKS)
                                                 or touches_holdout(tool, data, cwd)):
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
        for segment in SEGMENTS.split(command):  # «--by человек» должно быть аргументом, а не комментарием
            args = words(segment)
            if any(re.search(r"steps\.py$", a) for a in args) and "приёмка" in args \
                    and not any(a == "--by" and b == "человек" for a, b in zip(args, args[1:])):
                deny("приёмку записывает только holdout.py accept --step <шаг> по ответу приёмщика. "
                     "Решение человека после эскалации — steps.py … приёмка --by человек --note \"его слова\".")
        if "gates.json" in command and re.search(r">|\btee\b|sed\s+-i|perl\s+-p|open\(|json\.dump|write", command):
            deny("route/gates.json пишет только steps.py (через sign.py и holdout.py), не команда оболочки.")
        judge = judge_written(destroyed(command, cwd), cwd)
        if judge:
            deny(f"команда пишет в {judge} {JUDGE_HINT}")
        hit = shared_index(command, cwd)
        if hit:
            deny(f"{hit} в папке Проводника не делается: {SHARED_HINT}")
        if role != "приёмщик":
            check_bash(command, cwd)
        else:
            for target in destroyed(command, cwd):
                if os.path.basename(target) == "gates.json":
                    deny("route/gates.json пишет только steps.py, не команда оболочки.")
    elif tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        target = str(data.get("file_path") or data.get("notebook_path") or "")
        judge = judge_written([os.path.join(cwd, os.path.expanduser(target))] if target else [], cwd)
        if judge:
            deny(f"запись в {judge} {JUDGE_HINT}")
        check_test_write(tool, data, cwd, role)


if __name__ == "__main__":
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import fences  # журнал решений оград: что запрещено, что пропущено (уборка устава)
        fences.run("guard", main)
    except SystemExit:
        raise
    except Exception:  # сбой ограды не пропускает молча: действие ждёт слова человека
        try:
            import journal
            journal.crashed("guard")
        except Exception:  # noqa: BLE001
            pass
        try:  # сбой — тоже решение ограды: в журнал (ask ниже завершает процесс)
            import fences
            fences.record("guard", {}, json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                                         "permissionDecisionReason": "сторож упал"}}))
        except Exception:  # noqa: BLE001
            pass
        ask("сторож упал и не смог проверить действие (сбой записан в ~/.claude/provodnik/hook-errors.log). "
            "Подтверди, если действие безопасно.")
