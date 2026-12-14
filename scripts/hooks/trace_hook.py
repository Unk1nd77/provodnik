#!/usr/bin/env python3
"""Хук конца хода: наблюдение и порог цены.

Работает только если в этом разговоре шла работа в папке с ROUTE.md (разговор мог
быть открыт в другой папке — проект ищется по путям, которые трогал агент).

1. Порог цены. Считает цену разговора по ценам API (на подписке это расход лимита,
   не деньги). Порог — строка «Порог цены разговора: $N» в ROUTE.md, иначе $20.
   Перешли порог — один раз на каждый следующий порог просит агента сказать об этом
   человеку и спросить, продолжать ли.
2. Зеркало. Если настроен Langfuse (`~/.claude/provodnik/langfuse.env`), запускает
   отправку разговора отдельным процессом и не ждёт его.

Что пишет на диск: `~/.claude/provodnik/trace-state.json`. Любая ошибка — тихий выход.
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
DEFAULT_LIMIT = 20.0


def send(home, path, run):
    """Отправка разговора отдельным процессом, не дожидаясь его. Журнал отправки закрывается здесь же:
    у дочернего процесса своя копия, а открытый файл в хуке — ResourceWarning до выхода (ночь 14.12)."""
    os.makedirs(home, exist_ok=True)
    with open(os.path.join(home, "trace-send.log"), "w") as log:  # итог последней отправки: что дошло, что нет
        subprocess.Popen([sys.executable, os.path.join(ROOT, "scripts", "trace.py"), "load", path, "--run", run],
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)


def main():
    try:
        event = json.loads(sys.stdin.read(), strict=False)  # strict=False: сырые управляющие символы в строках не роняют хук
    except ValueError:
        return
    path = event.get("transcript_path") or ""
    if not path.endswith(".jsonl") or not os.path.exists(path):
        return
    import trace  # noqa: E402

    try:
        numbers, turns, _ = trace.counts(path, trace.prices(None))
    except ValueError:
        return  # не запись разговора — не наше дело
    project = trace.project_of(turns)
    if not project:
        return
    run = os.path.basename(project)
    if trace.config():
        send(trace.HOME, path, run)
    if event.get("stop_hook_active"):
        return
    try:
        with open(os.path.join(project, "ROUTE.md")) as handle:
            found = re.search(r"Порог цены разговора:\**\s*\$?\s*(\d+(?:[.,]\d+)?)", handle.read())
    except OSError:
        found = None
    limit = float(found.group(1).replace(",", ".")) if found else DEFAULT_LIMIT
    cost = numbers.get("цена") or 0
    if limit <= 0 or cost < limit:
        return
    state_path = os.path.join(trace.HOME, "trace-state.json")
    try:
        with open(state_path) as handle:
            state = json.load(handle)
    except (OSError, ValueError):
        state = {}
    step = int(cost // limit)
    if state.get(path, 0) >= step:
        return
    state[path] = step
    os.makedirs(trace.HOME, exist_ok=True)
    with open(state_path, "w") as handle:
        json.dump(state, handle)
    reason = (f"Наблюдение Проводника: этот разговор уже стоит ≈${cost:.0f} по ценам API при пороге ${limit:.0f} "
              f"(на подписке это расход лимита, не деньги). Скажи это человеку одной строкой, назови, что осталось "
              f"до конца вехи, и спроси, продолжать ли здесь или начать следующую часть в новом разговоре. "
              f"Напоминание придёт снова на ${limit * (step + 1):.0f}."
              + (" Перед вопросом обнови в ROUTE.md строку «Бюджет»: «Израсходовано ≈…» — по факту, а не по памяти "
                 "(закон 3). Если потолок вехи превышен, «продолжаем» его не снимает: назови, что режешь, или "
                 "попроси человека утвердить новый потолок с ценой." if step >= 2 else ""))
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import journal
            journal.crashed("trace_hook")
        except Exception:  # noqa: BLE001
            pass
