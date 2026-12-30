#!/usr/bin/env python3
"""Хук начала сессии: коротко сообщает Claude, где оболочка и где остановилась работа.

Что делает: читает ROUTE.md в папке сессии (если он есть) и печатает несколько
строк для Claude. Что НЕ делает: ничего не пишет на диск, не ходит в сеть,
не запускает другие программы, кроме `git` на чтение через rules.py.
Любая ошибка — тихий выход: сессия не должна зависеть от хука.
"""
import datetime
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def looks_like_project(folder):
    """В папке есть история гита или список зависимостей — похоже на проект с кодом."""
    try:
        names = set(os.listdir(folder))
    except OSError:
        return False
    marks = {".git", "package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod"}
    return bool(names & marks)


def send_log_line(path):
    """Строка о последней отправке трасс: часть записей не дошла или журнал не прочитан. Иначе пустая."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
            sent = os.fstat(handle.fileno()).st_mtime  # журнал переписывается при каждой отправке
    except FileNotFoundError:
        return ""  # отправок ещё не было
    except (OSError, UnicodeDecodeError) as error:
        return f"журнал отправки не прочитан: {error}"
    lost = sum(int(n) for n in re.findall(r"(\d+) записей не дошло до Langfuse", text))
    if not lost:
        return ""
    when = datetime.datetime.fromtimestamp(sent).strftime("%d.%m.%Y %H:%M")
    return f"трассы не доходят до Langfuse: {lost} записей, последняя отправка {when}"


def main():
    try:
        event = json.loads(sys.stdin.read(), strict=False)  # strict=False: сырые управляющие символы в строках не роняют хук
    except ValueError:
        event = {}
    project = event.get("cwd") or os.getcwd()

    import rules  # noqa: E402  (после правки sys.path)

    lines = [
        "Оболочка «Проводник» установлена. Папка оболочки: " + ROOT,
        "Когда пользователь описывает новый проект, продукт, заметную фичу или большую "
        "переделку («хочу сделать / собрать / написать / запустить X») — до любого ответа "
        "по существу загрузи скилл provodnik:provodnik и следуй ему. Для вопроса или правки в пару "
        "строк скилл не нужен.",
    ]
    info = rules.route_info(project)
    if info:
        where = info["current"] or info["milestone"] or "смотри ROUTE.md"
        lines += [
            "",
            f"В этой папке уже идёт работа по маршруту: {info['title']}.",
            f"Режим: {'Продукт' if info['product'] else 'Задача'}. Сейчас: {where}.",
        ]
        if info["budget"]:
            lines.append(f"Бюджет: {info['budget'][:200]}")
        if info["brigade"]:
            lines.append(f"В бригаде нанято со склада: {info['brigade']}.")
        lines.append("Если пользователь хочет продолжить — загрузи скилл provodnik:provodnik, прочитай "
                     "ROUTE.md целиком и продолжай с этого места, не начиная заново.")
        problems = rules.quick_checks(project, only_fixable=True)
        if problems:
            lines.append("Нарушения законов Проводника, которые стоит исправить по ходу: "
                         + "; ".join(problems[:3]) + ".")

    elif looks_like_project(project):
        lines += [
            "",
            "В этой папке лежит проект с кодом, но без маршрута Проводника (ROUTE.md). Если пользователь "
            "говорит, что хочет продолжить, доделать, оживить или привести этот проект в порядок, — "
            "предложи одной строкой режим «Оживление»: ревизия, решение «оставить, заменить, удалить», "
            "потом сборка. Предлагай один раз и только на такой запрос; для вопроса или обычной правки "
            "не предлагай и не включай.",
        ]

    try:  # общий список «ждёт человека»: проект запоминается, открытое называется
        known = rules.projects()
        if rules.route_info(project) is not None and os.path.realpath(project) not in known:
            known.add(os.path.realpath(project))
            rules.projects(save=known)
        waits = {p: rules.waiting(p) for p in known}
        total = sum(len(v) for v in waits.values() if v)
        if total:
            names = ", ".join(sorted(os.path.basename(p) for p, v in waits.items() if v)[:5])
            lines += ["", f"Ждёт слова пользователя: {total} (проекты: {names}). Полный список: "
                          f"python3 {os.path.join(ROOT, 'scripts', 'steps.py')} need. Если он спрашивает, что от него нужно, — покажи."]
    except Exception:  # noqa: BLE001
        pass

    try:  # хуки, упавшие за сутки, не должны выглядеть как «нарушений нет»
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import journal
        count, last = journal.recent()
        if count:
            lines += ["", f"Хуки Проводника за последние сутки падали {count} раз — в это время ворота и проверки "
                          f"могли не работать. Последний сбой: {last[:200]}. Журнал: {journal.PATH}. "
                          "Скажи об этом пользователю одной строкой, если работаешь по маршруту."]
    except Exception:  # noqa: BLE001
        pass

    trouble = send_log_line(os.path.expanduser("~/.claude/provodnik/trace-send.log"))
    if trouble:
        lines += ["", trouble]

    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext": "\n".join(lines),
    }}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # хук никогда не должен ломать сессию
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("session_start")
        except Exception:  # noqa: BLE001
            pass
