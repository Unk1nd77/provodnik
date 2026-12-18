#!/usr/bin/env python3
"""Ворота: новая зависимость или новая крупная часть кода — только с карточкой решения.

Срабатывает перед записью файла и перед командой оболочки, в проекте с ROUTE.md (или route/reports,
route/decisions; или ROUTE.md пишется той же командой). Код вне такого проекта, когда в сессии загружен
скилл Проводника, — отказ «сначала маршрут». Останавливает три случая:
  1. в манифест (package.json, pyproject.toml, requirements*.txt, Cargo.toml) или
     командой установки добавляется пакет, которого нет ни в одной годной карточке;
  2. создаётся новый файл с кодом от 150 строк, не покрытый карточкой;
  3. код пишется без взятой записи книги крафта.
Технология, под которую книга пуста, не запрещается (слово владельца 13.12): агенту уходит совет
искать в библиотеке и записать отступление; без строки отступления конец хода вернёт шаг.
В ответе говорит, чего не хватает и как это получить. Всё остальное пропускает.

Что НЕ делает: ничего не пишет на диск, не ходит в сеть, не меняет команду.
Сбой самих ворот — запись в журнал и вопрос человеку («ask»), а не молчаливый пропуск.
"""
import json
import re
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


NOTES = []  # советы без запрета (пробел книги): отдаются агенту, если ни одни ворота не закрылись
ROUTE_MARKS = ("ROUTE.md", os.path.join("route", "reports"), os.path.join("route", "decisions"))
NEW_ROUTES = set()  # папки, где ROUTE.md пишется той же командой оболочки, что и код


def find_project(start):
    folder = start if os.path.isdir(start) else os.path.dirname(start)
    for _ in range(8):
        if folder in NEW_ROUTES or any(os.path.exists(os.path.join(folder, mark)) for mark in ROUTE_MARKS):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return None


def read(path):
    try:
        with open(path, errors="ignore") as handle:
            return handle.read()
    except OSError:
        return None


def after_edit(tool, data, old):
    """Каким станет текст файла после правки."""
    if tool == "Write":
        return data.get("content") or ""
    text = old or ""
    edits = data.get("edits") if tool == "MultiEdit" else [data]
    for edit in edits or []:
        before, after = edit.get("old_string") or "", edit.get("new_string") or ""
        text = text.replace(before, after) if edit.get("replace_all") else text.replace(before, after, 1)
    return text


COPY_VERBS = ("cp", "mv", "install", "ln", "rsync")
SHELL_PREFIX = ("sudo", "command", "exec", "nohup", "time", "env", "nice")


def without_redirects(args):
    """Слова команды без перенаправлений: «2>/dev/null», «&> log», «2>&1», «> out» — не пути копии
    (ревью 18.12: `cp a.py src/b.py 2>/dev/null` выдавал /dev/null за цель)."""
    out, skip = [], False
    for arg in args:
        if skip:
            skip = False
            continue
        found = re.match(r"^(\d*|&)(>>?|<)\|?(&\d*)?", arg)
        if found and found.group(0):
            skip = found.group(0) == arg and not found.group(3)  # «2>» отдельно — следующий токен его файл
            continue
        out.append(arg)
    return out


def copied_to(command, cwd):
    """Файлы, которые команда кладёт копией или загрузкой: последний путь cp/mv/install/ln/rsync (в папку — под
    именем источника), -o/--output у curl, -O/--output-document у wget. Код, написанный в /tmp и скопированный
    в проект, — тоже новый код (пачка 5, строка 7: так обходились ворота «до скрытых сценариев»)."""
    import shlex
    out = []
    for segment in re.split(r"&&|\|\||[;|\n]", command):
        try:
            args = shlex.split(segment, comments=True)
        except ValueError:
            args = segment.split()
        while args and (args[0] in SHELL_PREFIX or re.match(r"^\w+=", args[0])):
            args = args[1:]
        if not args:
            continue
        verb, rest = os.path.basename(args[0]), without_redirects(args[1:])
        if verb in COPY_VERBS:
            folder, sources, i = None, [], 0
            while i < len(rest):  # -t <папка>, -rt <папка>, --target-directory=<папка>: остальные — источники
                arg = rest[i]
                if arg.startswith("--target-directory="):
                    folder = arg.split("=", 1)[1]
                elif re.match(r"^-[a-zA-Z]*t$", arg) and i + 1 < len(rest):
                    folder, i = rest[i + 1], i + 1
                elif not arg.startswith("-"):
                    sources.append(arg)
                i += 1
            if folder:
                out += [os.path.join(folder, os.path.basename(s.rstrip("/"))) for s in sources]
                continue
            plain = [a for a in rest if not a.startswith("-")]
            if len(plain) < 2:
                continue
            target = plain[-1]
            full = os.path.join(cwd, os.path.expanduser(target))
            if target.endswith("/") or os.path.isdir(full):
                out += [os.path.join(target, os.path.basename(s.rstrip("/"))) for s in plain[:-1]]
            else:
                out.append(target)
        elif verb in ("curl", "wget"):
            names = ("-o", "--output") if verb == "curl" else ("-O", "--output-document")
            for i, arg in enumerate(rest):
                if arg in names and i + 1 < len(rest):
                    out.append(rest[i + 1])
                elif arg.startswith(names[1] + "="):
                    out.append(arg.split("=", 1)[1])
    return [p for p in out if re.search(r"\.\w+$", p)]


def written_by_command(command, cwd):
    """Файлы, которые команда оболочки создаёт или перезаписывает: перенаправление, tee, open(…, "w")."""
    import re
    base = cwd
    lead = re.match(r"\s*cd\s+([^\s;&|]+)\s*&&", command)
    if lead:
        base = os.path.join(cwd, os.path.expanduser(lead.group(1).strip("'\"")))
    # >, >>, >|, 1>, 2>, &> — любой поток в файл перезаписывает его; >&2 и 2>&1 — не файл (& не входит в путь)
    found = re.findall(r"(?<![<>])(?:\d|&)?>>?\|?\s*['\"]?([\w./~-]+\.\w+)", command)
    found += re.findall(r"\btee\s+(?:-a\s+)?['\"]?([\w./~-]+\.\w+)", command)
    found += copied_to(command, base)
    found += re.findall(r"open\(\s*['\"]([\w./~-]+\.\w+)['\"]\s*,\s*['\"][wax]", command)
    # правка на месте: sed -i, perl -pi — последний путь в сегменте команды
    for segment in re.findall(r"(?:sed\s+(?:-[a-zA-Z]*\s+)*-i|perl\s+-[a-z]*p[a-z]*i)[^;&|\n]*", command):
        found += re.findall(r"\s['\"]?((?:[~/.]|\w)[\w./~-]*\.\w+)['\"]?\s*$", segment)
    paths = []
    for item in found:
        path = os.path.expanduser(item)
        paths.append(os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path)))
    return [p for p in paths if not p.startswith("/dev/")]


DEP_DIRS = re.compile(r"(^|/)(node_modules|vendor|site-packages|\.venv|venv|\.cargo/registry)(/|$)")
SAFE_ROOTS = ("/tmp/", "/private/tmp/", "/private/var/folders/", "/var/folders/", "/dev/",
              os.path.expanduser("~/.claude/"), os.path.expanduser("~/.provodnik/"), ROOT + os.sep)


def foreign_gate(home, path):
    """Чужой код — папка вне проекта или зависимость внутри него — правится только по записи в route/patches.md.

    home — проект, из которого идёт работа. Заплатка по месту в чужом коде пропадает при обновлении
    и прячет поворот от ворот: сначала ищут готовое (новая версия, настройка, issue), потом пишут строку.
    """
    import decisions  # noqa: E402
    if os.path.splitext(path)[1].lower() not in decisions.CODE:
        return
    own = find_project(path)
    inside = own and not os.path.relpath(path, own).startswith("..")
    if inside and not DEP_DIRS.search(os.path.relpath(path, own)):
        return  # свой код своего проекта — дальше обычные ворота
    if not inside and path.startswith(SAFE_ROOTS):
        return  # черновики, настройки Claude, сам Проводник
    patches = read(os.path.join(home, "route", "patches.md")) or ""
    for line in patches.splitlines():
        for item in patch_paths(line, home):
            if path == item or path.startswith(item + "/"):
                return
    where = "зависимость внутри проекта" if inside else "код вне проекта"
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"Ворота Проводника: правка чужого кода ({where}): {path}. Заплатка по месту пропадёт при "
            "обновлении и прячет поворот. Сначала поищи готовое: новая версия, настройка, issue/PR в апстриме, "
            "отличие в нашей стороне (сервер, конфиг). Если править всё же надо — строка в "
            f"{os.path.join(home, 'route', 'patches.md')}: «`<папка>` — что правим — где искал готовое — "
            "как переживёт обновление (patch-package, форк, PR)». Вторая заплатка в той же папке — "
            "повод остановиться и вынести человеку смену подхода (закон 9)."),
    }}, ensure_ascii=False))
    sys.exit(0)


def patch_paths(line, home):
    """Папки, открытые строкой route/patches.md: путь только в кавычках (`…`, "…", '…') — как велит текст отказа.
    Не папка: «/», домашняя и её родители, корневая папка одного уровня (/opt) — пачка 5, строка 6: слово
    «искал / нашёл» в строке открывало правку любого кода вне проекта."""
    home_dir = os.path.realpath(os.path.expanduser("~"))
    out = []
    for item in re.findall(r"[`\"']((?:~|/|node_modules|vendor)[^\s`\"']*)[`\"']", line):
        base = os.path.normpath(os.path.expanduser(item) if item.startswith(("~", "/")) else os.path.join(home, item))
        real = os.path.realpath(base)
        if real.count("/") < 2 or real == home_dir or home_dir.startswith(real + "/"):
            continue
        out.append(base.rstrip("/"))
    return out


def craft_gate(project, rel, content):
    """Код без взятой записи книги крафта не пишется: ворота отдают агенту её «Коротко»."""
    import craft  # noqa: E402
    tech = craft.gap_for_file(project, rel)
    if tech:  # пробел книги: не молчать и не запрещать (слово владельца 13.12) — сказать; конец хода спросит строку
        library = os.path.join(ROOT, "scripts", "library.py")
        NOTES.append(f"Проводник: {rel} — {craft.gap_text(tech, project)} Сначала поищи готовое: "
                     f"python3 {library} find {tech} (и --kind link). Без строки отступления хук конца хода вернёт шаг.")
    if craft.tech_of(rel) and not os.path.exists(os.path.join(project, rel)):
        import holdout  # noqa: E402
        route = read(os.path.join(project, "ROUTE.md")) or ""
        if "Оживлен" not in route and not holdout.count(project):
            deny(f"{rel} — код до скрытых сценариев. Сначала "
                 f"python3 {os.path.join(ROOT, 'scripts', 'holdout.py')} write {project} --words <файл со словами "
                 "человека> (сценарист — отдельный процесс), потом код (build.md, опыт 3).")
    missing = craft.missing_for_file(project, rel, content)
    if not missing:
        return
    script = os.path.join(ROOT, "scripts", "craft.py")
    parts = [f"— «{e['id']}» ({os.path.relpath(e['path'], ROOT)}). Коротко:\n{e['short']}\n"
             f"Взять: python3 {script} take {project} {e['id']}" for e in missing]
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"Ворота Проводника: {rel} пишется без инструкции из книги крафта. Не изобретай устройство — "
            "собирай по записи. Возьми её (команда ниже напечатает запись целиком и отметит в route/craft.json), "
            "прочитай и повтори действие по ней.\n\n" + "\n\n".join(parts)
            + "\n\nОтступить от записи — только строкой в route/craft-deviations.md: «<id>: что иначе — почему — "
            "чьё слово»; «<id>: не применяем — почему» снимает запись целиком."),
    }}, ensure_ascii=False))
    sys.exit(0)


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": "Ворота Проводника: " + reason}},
                     ensure_ascii=False))
    sys.exit(0)


def process_gates(command, paths):
    """Обходы, замеченные в опыте 2 (13.12): запись книги выброшена, карточка решения своей рукой."""
    if re.search(r"craft\.py\s+take\b[^;&|\n]*(?:>\s*/dev/null|>\s*&?\s*/dev/null|\|\s*(?:true|head|tail))", command):
        deny("`craft.py take` с выводом в никуда — запись книги надо прочитать: это инструкция, а не отметка. "
             "Выполни без перенаправления и собери по ней.")
    if re.search(r"(?:^|[;&|]\s*)(?:rm|mv|unlink|git\s+rm)\b[^;&|\n]*route/(?:decisions|reviews)/", command):
        deny("подписанные карточки и отчёты проверок (route/decisions, route/reviews) не удаляются и не переносятся: "
             "негодную карточку заменяет новый заказ через sign.py, а старая остаётся в истории (опыт 3, 13.12).")
    for path in paths:
        if re.search(r"(^|/)route/decisions/[^/]+\.md$", path.replace(os.sep, "/")):
            deny(f"{path} — карточку решения пишет только разведчик через `python3 "
                 f"{os.path.join(ROOT, 'scripts', 'sign.py')} run <проект> scout --task «…»`: подписанную. "
                 "Карточку своей рукой ворота не примут (agents.md, «Поворот»).")


def provodnik_on(transcript):
    """В этой сессии загружен скилл Проводника — значит, работа идёт по маршруту."""
    try:
        with open(transcript, errors="ignore") as handle:
            for line in handle:  # только настоящий вызов скилла, а не упоминание его имени в тексте
                if '"Skill"' not in line or "provodnik" not in line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                for item in skill_calls(record):
                    if str(item.get("skill", "")).split(":")[-1] == "provodnik":
                        return True
    except (OSError, TypeError):
        return False
    return False


def skill_calls(record):
    """Входы вызовов Skill в одной строке транскрипта (вызов бывает на верхнем уровне и внутри message)."""
    found, stack = [], [record]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if item.get("name") == "Skill" and isinstance(item.get("input"), dict):
                found.append(item["input"])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return found


def in_shell(path):
    """Файл самой оболочки: она работает без маршрута (слово владельца 13.12), даже если ROUTE.md лежит
    в её корне или выше — например, копия оболочки внутри чужого проекта (ветка night/2026-12-13-issue-16)."""
    return os.path.realpath(path).startswith(os.path.realpath(ROOT) + os.sep)


def route_first(path, event):
    """Код вне проекта с ROUTE.md, а Проводник включён: сначала маршрут и «До кода», потом код."""
    import craft  # noqa: E402
    if in_shell(path):
        return
    if not craft.tech_of(path) or not provodnik_on(event.get("transcript_path")):
        return
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"Ворота Проводника: {path} — код до маршрута. Проводник включён, а ROUTE.md рядом нет. "
            "Сначала маршрут (templates/ROUTE.md в корень проекта, отдельной записью), затем «До кода» "
            f"из {os.path.join(ROOT, 'skills', 'provodnik', 'build.md')}: craft.py match/take, library.py find, "
            "etalon.py list — и только потом код."),
    }}, ensure_ascii=False))
    sys.exit(0)


SIGNED_ROLES = ("scout", "code-reviewer", "security-reviewer", "auditor", "critic")  # как sign.ROLES


def signed_role(data, cwd):
    """Разведчик и проверяющие в проекте — только через sign.py: ответ Agent не подписан и не засчитывается (опыт 3)."""
    role = (data.get("subagent_type") or "").split(":")[-1]
    project = find_project(cwd)
    if role not in SIGNED_ROLES or not project:
        return
    deny(f"{role} в проекте зовётся только через sign.py: python3 {os.path.join(ROOT, 'scripts', 'sign.py')} run "
         f"{project} {role} --task <файл или текст>" + ("" if role == "scout" else " --step <шаг>")
         + ". Ответ агента без подписи не годится ни как карточка, ни как проверка шага.")


def main():
    event = json.loads(sys.stdin.read(), strict=False)  # strict=False: сырые управляющие символы в строках не роняют хук
    tool, data = event.get("tool_name"), event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()

    import decisions  # noqa: E402
    import manifests  # noqa: E402

    new_deps, new_part, project = [], "", None
    if tool in ("Agent", "Task"):
        signed_role(data, cwd)
        return
    if tool == "Bash":
        command = data.get("command") or ""
        written = written_by_command(command, cwd)
        process_gates(command, written)
        NEW_ROUTES.update(os.path.dirname(p) for p in written if os.path.basename(p) == "ROUTE.md")
        home = find_project(cwd)
        for path in written:  # cat > x.py, tee, open(..., "w") — тоже запись кода
            if home:
                foreign_gate(home, path)
            if in_shell(path):
                continue
            target_project = find_project(path)
            if not target_project:
                route_first(path, event)
            if target_project:
                rel = os.path.relpath(path, target_project)
                if not rel.startswith(("..", "route" + os.sep, ".claude" + os.sep)):
                    craft_gate(target_project, rel, command)
        asked = manifests.from_command(command)
        project = find_project(cwd) if asked else None
        if project:
            known = {(d["eco"], d["name"]) for d in manifests.project_deps(project)}
            new_deps = [d for d in asked if (d["eco"], d["name"]) not in known]
    elif tool in ("Write", "Edit", "MultiEdit"):
        path = data.get("file_path") or ""
        path = path if os.path.isabs(path) else os.path.join(cwd, path)
        process_gates("", [path])
        home = find_project(cwd)
        if home:
            foreign_gate(home, os.path.normpath(path))
        if in_shell(path):
            return
        project = find_project(path)
        if not project:
            route_first(path, event)
            return
        old = read(path)
        rel = os.path.relpath(path, project)
        new_text = after_edit(tool, data, old)
        if manifests.is_manifest(path):
            before = {(d["eco"], d["name"]) for d in manifests.parse(path, old or "")}
            new_deps = [d for d in manifests.parse(path, new_text)
                        if (d["eco"], d["name"]) not in before]
        elif decisions.is_big_new_part(rel, new_text) and (old is None or not decisions.is_big_new_part(rel, old)):
            new_part = rel  # новый большой файл или старый, выросший через порог, — новая часть системы
        if not rel.startswith(("route" + os.sep, ".claude" + os.sep)):
            craft_gate(project, rel, after_edit(tool, data, old))
    if not project or not (new_deps or new_part):
        return

    cards = decisions.load(project)
    missing = [f"{d['eco']}:{d['name']}" for d in new_deps
               if not decisions.covered(cards, key=f"{d['eco']}:{d['name']}")]
    if new_part and decisions.covered(cards, path=new_part):
        new_part = ""
    if not missing and not new_part:
        return

    what = []
    if missing:
        what.append("новые зависимости без карточки решения: " + ", ".join(missing))
    if new_part:
        what.append(f"новая часть кода без карточки решения: {new_part}")
    broken = [c["file"] for c in cards if c["problems"]]
    reason = (
        "Ворота Проводника: " + "; ".join(what) + ".\n"
        "Это поворот в разработке. Сначала выясни, чем эту работу делают сегодня и что можно "
        "взять готовым: запусти агента-разведчика (provodnik:scout; если сессия его не видит — "
        "агент общего назначения с текстом из " + os.path.join(ROOT, "agents", "scout.md") + "), "
        "дай ему работу, масштаб, бюджет и платформу. Он вернёт карточку — сохрани её в "
        "route/decisions/ по шаблону templates/decision.md, в строке «Покрывает» назови этот "
        "пакет или файл, и повтори действие.\n"
        "Несколько частей одной вехи отдавай разведчику одним заданием.\n"
        "Если пользователь прямо сказал делать без разведки — карточка с вердиктом "
        "«по слову пользователя» и его словами."
        + ("\nЕсть негодные карточки: " + ", ".join(broken)
           + " — посмотри `python3 " + os.path.join(ROOT, "scripts", "decisions.py")
           + " check " + project + "`." if broken else ""))
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False))


def flush_notes():
    if NOTES:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "additionalContext": "\n".join(dict.fromkeys(NOTES))}},
                         ensure_ascii=False))


def body():
    main()
    flush_notes()


if __name__ == "__main__":
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import fences  # журнал решений оград: что запрещено, что пропущено (уборка устава)
        fences.run("gate", body)
    except Exception:  # сбой ворот не пропускает молча: действие ждёт слова человека
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("gate")
        except Exception:  # noqa: BLE001
            pass
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": "Ворота Проводника упали и не смогли проверить действие (сбой записан в "
                                        "~/.claude/provodnik/hook-errors.log). Подтверди, если действие безопасно.",
        }}, ensure_ascii=False))
        try:  # сбой — тоже решение ограды: в журнал
            import fences
            fences.record("gate", {}, json.dumps({"hookSpecificOutput": {"permissionDecision": "ask",
                                                                       "permissionDecisionReason": "Ворота Проводника упали"}}))
        except Exception:  # noqa: BLE001
            pass
