#!/usr/bin/env python3
"""Хук конца хода: проверяет измеримые законы Проводника и просит исправить нарушение.

Работает только в папке, где есть ROUTE.md. Если нашёл нарушение, которого ещё
не называл, — один раз возвращает Claude список и просит исправить или объяснить
пользователю. Об одном и том же наборе нарушений дважды не напоминает, и никогда
не срабатывает повторно внутри того же хода (защита от зацикливания).

Что пишет на диск: один файл `<проект>/.claude/provodnik-state.json` с отпечатком
уже названных нарушений. Что НЕ делает: не меняет файлы проекта, не ходит в сеть.
Любая ошибка — тихий выход.
"""
import hashlib
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if event.get("stop_hook_active"):
        return  # Claude уже продолжает работу из-за хука: второй раз не останавливаем
    project = event.get("cwd") or os.getcwd()

    import rules  # noqa: E402

    if rules.route_info(project) is None:
        return
    problems = rules.quick_checks(project, only_fixable=True)
    if not problems:
        return

    state_path = os.path.join(project, ".claude", "provodnik-state.json")
    mark = hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest()[:16]
    try:
        with open(state_path) as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        state = {}
    if state.get("reported") == mark:
        return
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, "w") as handle:
        json.dump({"reported": mark}, handle)

    reason = ("Проверка Проводника нашла нарушения его законов:\n- " + "\n- ".join(problems)
              + "\nИсправь то, что можно исправить сейчас. Чего исправить нельзя или что "
                "сделано по слову пользователя — скажи ему одной строкой и запиши в разбор. "
                "Это напоминание приходит один раз.")
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("stop_check")
        except Exception:  # noqa: BLE001
            pass
