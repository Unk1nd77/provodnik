#!/usr/bin/env python3
"""Хук конца хода: проверяет измеримые законы Проводника и просит исправить нарушение.

Законы проверяет только в папке, где есть ROUTE.md. Если нашёл нарушение, которого ещё
не называл, — один раз возвращает Claude список и просит исправить или объяснить
пользователю. Об одном и том же наборе нарушений дважды не напоминает, и никогда
не срабатывает повторно внутри того же хода (защита от зацикливания).

Что пишет на диск: один файл `<проект>/.claude/provodnik-state.json` с отпечатком
уже названных нарушений. Что НЕ делает: не меняет файлы проекта, не ходит в сеть.
Любая ошибка — тихий выход.

Краткость — в любой папке: итог хода (текст после последнего вызова инструмента) длиннее
PROVODNIK_BRIEF знаков (по умолчанию 150, 0 — выключено) или больше одного абзаца (есть пустая строка) возвращается
на переписку одним абзацем.
Исключение — итог, который начинается со слова «ВНИМАНИЕ»: важное, что в предел или в один абзац не помещается.
Меряется только ответ человеку. Не меряются: процессы с ролью (PROVODNIK_ROLE), ход от программы
(`claude -p`, в записи turnOrigin «sdk») и от другой сессии (turnOrigin «peer») — их ответ читает программа.
"""
import hashlib
import json
import re
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def within(path, folder):
    """path — сама папка folder или лежит внутри неё; соседняя `app-tests` не считается частью `app`."""
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def nearest_route(path, stop):
    folder = path if os.path.isdir(path) else os.path.dirname(path)
    while True:
        if os.path.exists(os.path.join(folder, "ROUTE.md")):
            return folder
        if folder == stop or os.path.dirname(folder) == folder or not within(folder, stop):
            return None
        folder = os.path.dirname(folder)


def touched_routes(rules, cwd):
    """Маршрут папки разговора и вложенные маршруты, чьи файлы менялись (рабочая папка и последний коммит).

    Иначе работа в mods/<x>/ с собственным ROUTE.md из корня репозитория не проверяется вовсе.
    """
    top = rules.git(cwd, "rev-parse", "--show-toplevel") or cwd
    found = []
    if rules.route_info(cwd) is not None:
        found.append(cwd)
    # --untracked-files=all: новый вложенный проект иначе свернётся в «?? mods/», и его ROUTE.md не найдётся
    changed = [line[3:] for line in rules.git(top, "status", "--porcelain", "--untracked-files=all").splitlines()]
    changed += rules.git(top, "log", "-1", "--format=", "--name-only").splitlines()
    for rel in changed:
        route = nearest_route(os.path.join(top, rel.strip().strip('"')), top)
        if route and route not in found and within(route, cwd):
            found.append(route)
    return found


FORK = re.compile(r"советую", re.IGNORECASE)
TURN = re.compile(r"платформ|хостинг|сервис|библиотек|фреймворк|движ[оке]|основ[аеуы]\b|стек|база данных|\bБД\b"
                  r"|перейти на|переходим на|вместо|клиент|готов(ое|ый) решени", re.IGNORECASE)


NOT_A_FORK = re.compile(r"(продолж\w*|начин\w*|начать)\s+советую|советую\s+(продолж\w*|начин\w*|начать)", re.IGNORECASE)


def advice_about_basis(said):
    """«Советую» рядом со словом о выборе основы (платформа, сервис, библиотека); «советую продолжить
    в новом разговоре» — не развилка."""
    for match in FORK.finditer(said):
        if NOT_A_FORK.search(said[max(0, match.start() - 20):match.end() + 20]):
            continue
        return bool(TURN.search(said))
    return False


BRIEF = 150
ATTENTION = re.compile(r"^\W*(ВНИМАНИЕ|ATTENTION)\b", re.IGNORECASE)
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


def brief_limit():
    try:
        return int(os.environ.get("PROVODNIK_BRIEF", BRIEF))
    except ValueError:
        return BRIEF


NOT_HUMAN = ("sdk", "peer")  # ход начат программой (claude -p) или другой сессией


def final_text(transcript):
    """Итог хода — текст последнего сообщения агента после последнего вызова инструмента — и кто начал ход.

    Ночь 14.12: сообщение другой сессии приходит записью isMeta с turnOrigin «peer»; её пропускали, и итог
    прошлого хода прибавлялся к новому (85 знаков считались как 240). Новый ход — любая запись человека или
    другой сессии с turnOrigin; отклик хука и текст скилла (isMeta без turnOrigin) ход не начинают. Считается
    одно сообщение агента (message.id): переписанный после отказа итог не складывается с прежним."""
    try:
        with open(transcript, errors="ignore") as handle:
            lines = handle.readlines()[-400:]
    except OSError:
        return "", None
    texts, origin, current = [], None, None
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        message = item.get("message") if isinstance(item.get("message"), dict) else {}
        content = message.get("content")
        if item.get("isMeta") and not item.get("turnOrigin"):  # текст скилла, отклик хука — не новый ход (опыт 2)
            continue
        if item.get("type") == "user" and (isinstance(content, str) or any(
                isinstance(c, dict) and c.get("type") == "text" for c in content or [])):
            texts, origin, current = [], item.get("turnOrigin"), None
        elif item.get("type") == "assistant" and isinstance(content, list):
            ident = message.get("id")
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_use":
                    texts = []
                elif part.get("type") == "text" and (part.get("text") or "").strip():
                    if ident != current:  # новое сообщение агента: итог — только оно
                        texts, current = [], ident
                    texts.append(part["text"].strip())
    return "\n".join(texts), origin


def too_long(transcript):
    """Причина вернуть итог на переписку или пусто."""
    if os.environ.get("PROVODNIK_ROLE"):  # проверяющий и приёмщик отвечают программе, а не человеку
        return ""
    limit = brief_limit()
    said, origin = final_text(transcript)
    if origin in NOT_HUMAN:
        return ""
    if limit <= 0 or ATTENTION.match(said):
        return ""
    if len(said) > limit:
        found = f"итог хода — {len(said)} знаков при пределе {limit}"
    elif PARAGRAPH_BREAK.search(said):
        found = "итог хода — больше одного абзаца (есть пустая строка)"
    else:
        return ""
    return (f"{found}. Человек читает только итог: перепиши его "
            f"одним абзацем не длиннее {limit} знаков — что сделано, итог, что дальше; без пересказа и воды. "
            "Если без длинного текста нельзя продолжать — начни итог со слова «ВНИМАНИЕ» и скажи, почему.")


def last_turn(transcript):
    """Ответы агента и вызовы инструментов после последнего сообщения человека; и метка этого сообщения."""
    try:
        with open(transcript, errors="ignore") as handle:
            lines = handle.readlines()[-400:]
    except OSError:
        return "", [], []
    mark, texts, tools = "", [], []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not isinstance(item, dict):
            continue
        message = item.get("message") if isinstance(item.get("message"), dict) else {}  # новый тип записи
        content = message.get("content")
        if item.get("type") == "user" and (isinstance(content, str) or any(
                isinstance(c, dict) and c.get("type") == "text" for c in content or [])):
            mark, texts, tools = item.get("uuid") or item.get("timestamp") or "", [], []
        elif item.get("type") == "assistant" and isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    texts.append(part.get("text") or "")
                elif part.get("type") == "tool_use":
                    tools.append(json.dumps(part.get("input") or {}, ensure_ascii=False))
    return mark, texts, tools


def fork_without_scout(transcript):
    """Развилка «советую …» про платформу, сервис или готовое — без разведчика в этом же ходе."""
    mark, texts, tools = last_turn(transcript)
    said = "\n".join(texts[-3:])
    if not advice_about_basis(said):
        return "", mark
    scouted = any(re.search(r"scout|route/decisions/", t) for t in tools)
    return ("" if scouted else
            "в ответе развилка с «советую» про платформу, сервис или готовое решение, а разведчика в этом ходе "
            "не было. Выбор основы по памяти — главный источник «шкафов» (закон 4). Запусти разведку: python3 "
            + os.path.join(ROOT, "scripts", "sign.py") + " run <проект> scout --task «работа, масштаб, бюджет, "
            "платформа, жёсткие условия человека»; и дай человеку выбор по карточке. Если развилка не про "
            "выбор основы — скажи одной строкой, почему разведка не нужна."), mark


def main():
    try:
        event = json.loads(sys.stdin.read(), strict=False)  # strict=False: сырые управляющие символы в строках не роняют хук
    except ValueError:
        return
    if event.get("stop_hook_active"):
        return  # Claude уже продолжает работу из-за хука: второй раз не останавливаем
    if os.environ.get("PROVODNIK_ROLE"):
        return  # опыт 3 (13.12): законы проекта — забота строителя; в роли хук портил карточку и тратил «один раз»
    cwd = event.get("cwd") or os.getcwd()

    import rules  # noqa: E402

    brief = too_long(event.get("transcript_path") or "")
    problems = []
    routes = touched_routes(rules, cwd)
    fork, turn = fork_without_scout(event.get("transcript_path") or "") if routes else ("", "")
    for project in routes:
        found = rules.quick_checks(project, only_fixable=True)
        rel = os.path.relpath(project, cwd)
        problems += [f"[{rel}] {p}" if rel != "." else p for p in found]
    if not problems and not fork:
        if brief:
            print(json.dumps({"decision": "block", "reason": "Краткость: " + brief}, ensure_ascii=False))
        return
    project = cwd if rules.route_info(cwd) is not None else routes[0]

    state_path = os.path.join(project, ".claude", "provodnik-state.json")
    mark = hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest()[:16]
    try:
        with open(state_path) as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        state = {}
    fork = fork if fork and state.get("fork") != turn else ""  # развилку называем в каждом ходе, где она есть
    if state.get("reported") == mark:
        problems = []
    if not problems and not fork:
        if brief:
            print(json.dumps({"decision": "block", "reason": "Краткость: " + brief}, ensure_ascii=False))
        return
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, "w") as handle:
        json.dump({"reported": mark if problems else state.get("reported", ""), "fork": turn if fork else state.get("fork", "")}, handle)
    problems = problems + ([fork] if fork else []) + ([brief] if brief else [])

    reason = ("Проверка Проводника нашла нарушения его законов:\n- " + "\n- ".join(problems)
              + "\nИсправь то, что можно исправить сейчас. Чего исправить нельзя или что "
                "сделано по слову пользователя — скажи ему одной строкой и запиши в разбор. "
                "Это напоминание приходит один раз.")
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import fences  # журнал решений оград: какие законы возвращали ход (уборка устава)
        fences.run("stop", main)
    except Exception:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("stop_check")
        except Exception:  # noqa: BLE001
            pass
