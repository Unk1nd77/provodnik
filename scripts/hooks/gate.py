#!/usr/bin/env python3
"""Ворота: новая зависимость или новая крупная часть кода — только с карточкой решения.

Срабатывает перед записью файла и перед командой оболочки, и только в проекте,
где есть ROUTE.md. Останавливает два случая:
  1. в манифест (package.json, pyproject.toml, requirements*.txt, Cargo.toml) или
     командой установки добавляется пакет, которого нет ни в одной годной карточке;
  2. создаётся новый файл с кодом от 150 строк, не покрытый карточкой.
В ответе говорит, чего не хватает и как это получить. Всё остальное пропускает.

Что НЕ делает: ничего не пишет на диск, не ходит в сеть, не меняет команду.
Любая ошибка — тихий пропуск: работа не должна зависеть от хука.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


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


def written_by_command(command, cwd):
    """Файлы, которые команда оболочки создаёт или перезаписывает: перенаправление, tee, open(…, "w")."""
    import re
    base = cwd
    lead = re.match(r"\s*cd\s+([^\s;&|]+)\s*&&", command)
    if lead:
        base = os.path.join(cwd, os.path.expanduser(lead.group(1).strip("'\"")))
    found = re.findall(r"(?<![0-9&])>>?\s*['\"]?([\w./~-]+\.\w+)", command)
    found += re.findall(r"\btee\s+(?:-a\s+)?['\"]?([\w./~-]+\.\w+)", command)
    found += re.findall(r"open\(\s*['\"]([\w./~-]+\.\w+)['\"]\s*,\s*['\"][wax]", command)
    paths = []
    for item in found:
        path = os.path.expanduser(item)
        paths.append(os.path.normpath(path if os.path.isabs(path) else os.path.join(base, path)))
    return [p for p in paths if not p.startswith("/dev/")]


def craft_gate(project, rel, content):
    """Код без взятой записи книги крафта не пишется: ворота отдают агенту её «Коротко»."""
    import craft  # noqa: E402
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


def main():
    event = json.load(sys.stdin)
    tool, data = event.get("tool_name"), event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()

    import decisions  # noqa: E402
    import manifests  # noqa: E402

    new_deps, new_part, project = [], "", None
    if tool == "Bash":
        command = data.get("command") or ""
        for path in written_by_command(command, cwd):  # cat > x.py, tee, open(..., "w") — тоже запись кода
            target_project = find_project(path)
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
        project = find_project(path)
        if not project:
            return
        old = read(path)
        rel = os.path.relpath(path, project)
        if manifests.is_manifest(path):
            before = {(d["eco"], d["name"]) for d in manifests.parse(path, old or "")}
            new_deps = [d for d in manifests.parse(path, after_edit(tool, data, old))
                        if (d["eco"], d["name"]) not in before]
        elif tool == "Write" and old is None and decisions.is_big_new_part(rel, data.get("content") or ""):
            new_part = rel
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


if __name__ == "__main__":
    try:
        main()
    except Exception:  # хук никогда не должен ломать работу
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("gate")
        except Exception:  # noqa: BLE001
            pass
