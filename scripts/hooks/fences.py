#!/usr/bin/env python3
"""Журнал решений оград Проводника: каждый отказ, вопрос, подсказка и пропуск ворот (gate.py) и сторожа (guard.py).

Без него «уборку устава» не посчитать: какое правило ни разу не сработало — кандидат на удаление
(вывод отчёта В1, сквозное правило ROADMAP).

  python3 fences.py stats  [--days N]   сколько решений по правилам
  python3 fences.py unused [--days N]   правила, которые ни разу не отказали и не спросили

Строка журнала (~/.claude/provodnik/fences.jsonl, JSON): t (время), hook, decision (deny | ask | note | pass),
rule (id из RULES; «прочее» — текст не узнан), tool, where (путь или начало команды), cwd, root (копия оболочки).
Правило узнаётся по тексту отказа, а не по месту в коде: место правки не меняет счёт.
Журнал больше 5 МБ переезжает в fences.jsonl.1. Сбой записи не мешает хуку.
"""
import contextlib
import datetime
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIMIT = 5 * 1024 * 1024

# id: (хук, примета в тексте решения, что запрещает)
RULES = {
    "чужой-код": ("gate", r"правка чужого кода", "правка зависимости или кода вне проекта без строки в patches.md"),
    "маршрут-до-кода": ("gate", r"код до маршрута", "код при включённом Проводнике без ROUTE.md"),
    "сценарии-до-кода": ("gate", r"код до скрытых сценариев", "новый файл кода до holdout.py write"),
    "книга-крафта": ("gate", r"без инструкции из книги крафта", "код без взятой записи книги"),
    "пробел-книги": ("gate", r"Без строки отступления хук конца хода", "подсказка: технологии нет в книге"),
    "take-в-никуда": ("gate", r"с выводом в никуда", "craft.py take с выводом в /dev/null"),
    "подписанное-не-удалять": ("gate", r"не удаляются и не переносятся", "rm/mv в route/decisions и route/reviews"),
    "карточка-рукой": ("gate", r"карточку решения пишет только разведчик", "карточка решения не через sign.py"),
    "роль-через-sign": ("gate", r"зовётся только через sign\.py", "разведчик или проверяющий через Agent/Task"),
    "поворот-без-карточки": ("gate", r"без карточки решения", "новая зависимость или часть кода без карточки"),
    "ворота-упали": ("gate", r"Ворота Проводника упали", "сбой ворот: спросить человека"),
    "скрытые-сценарии": ("guard", r"скрытые сценарии приёмки видит только приёмщик", "строитель читает сценарии"),
    "личные-данные": ("guard", r"читает личные данные человека", "история, cookie, пароли, почта"),
    "docker": ("guard", r"Docker-контейнеры", "остановка или смена контейнеров"),
    "секреты-проекта": ("guard", r"секреты другого проекта", "чтение .env чужого проекта"),
    "приёмщик-не-правит": ("guard", r"приёмщик проект не правит", "правка проекта приёмщиком"),
    "проверяющий-не-правит": ("guard", r"проект не правит: он проверяет", "правка проекта проверяющим"),
    "gates-только-steps": ("guard", r"route/gates\.json пишет только steps\.py", "запись gates.json рукой"),
    "пропуск-теста": ("guard", r"пропуск теста или пустая проверка", "skip/only/xfail/assert True в тесте"),
    "старый-тест": ("guard", r"тест, который уже есть в гите", "правка строк существующего теста"),
    "тест-командой": ("guard", r"команда удаляет, переносит или переписывает тест", "rm/mv/sed теста"),
    "подписи-sign": ("guard", r"подписи проверок пишет только sign\.py", "запись подписей рукой"),
    "приёмка-holdout": ("guard", r"приёмку записывает только holdout\.py", "steps.py … приёмка без --by человек"),
    "сторож-упал": ("guard", r"сторож упал", "сбой сторожа: спросить человека"),
}


def path():
    return os.path.expanduser("~/.claude/provodnik/fences.jsonl")


def rule_of(hook, text):
    for rid, (owner, sign, _) in RULES.items():
        if owner == hook and re.search(sign, text):
            return rid
    return "прочее"


def decide(output):
    """(решение, текст) из ответа хука: deny/ask — по permissionDecision, note — подсказка, pass — молчание."""
    decision, text = "pass", ""
    for line in output.splitlines():
        try:
            spec = json.loads(line).get("hookSpecificOutput") or {}
        except (ValueError, AttributeError):
            continue
        if spec.get("permissionDecision") in ("deny", "ask"):
            return spec["permissionDecision"], spec.get("permissionDecisionReason") or ""
        if spec.get("additionalContext"):
            decision, text = "note", spec["additionalContext"]
    return decision, text


def where(event):
    data = event.get("tool_input") or {}
    if not isinstance(data, dict):
        return ""
    value = data.get("file_path") or data.get("notebook_path") or data.get("command") or data.get("subagent_type") \
        or data.get("path") or data.get("pattern") or ""
    return str(value)[:160]


def record(hook, event, output, now=None):
    try:
        decision, text = decide(output)
        line = {"t": now or datetime.datetime.now().isoformat(timespec="seconds"), "hook": hook,
                "decision": decision, "rule": rule_of(hook, text) if decision != "pass" else "—",
                "tool": event.get("tool_name") or "", "where": where(event), "cwd": event.get("cwd") or "",
                "root": ROOT}
        target = path()
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.exists(target) and os.path.getsize(target) > LIMIT:
            os.replace(target, target + ".1")
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 — журнал не должен ломать ограду
        pass


def run(hook, body):
    """Выполнить хук, перехватив его ответ, записать решение в журнал и отдать ответ как есть.

    Тело читает событие из stdin как обычно; SystemExit и исключения уходят дальше после записи.
    """
    raw = sys.stdin.read()
    try:
        event = json.loads(raw, strict=False)
    except ValueError:
        event = {}
    sys.stdin = io.StringIO(raw)
    buffer = io.StringIO()
    try:
        with contextlib.redirect_stdout(buffer):
            body()
    except SystemExit:
        sys.stdout.write(buffer.getvalue())
        record(hook, event, buffer.getvalue())
        raise
    except BaseException:
        sys.stdout.write(buffer.getvalue())  # тело упало: ответа нет, решение пишет обработчик сбоя хука
        raise
    sys.stdout.write(buffer.getvalue())
    record(hook, event, buffer.getvalue())


def load(days=None, now=None):
    rows = []
    for name in (path() + ".1", path()):
        try:
            with open(name, encoding="utf-8") as handle:
                rows += [json.loads(line) for line in handle if line.strip()]
        except (OSError, ValueError):
            continue
    if days:
        since = (now or datetime.datetime.now()) - datetime.timedelta(days=days)
        rows = [r for r in rows if r.get("t", "") >= since.isoformat(timespec="seconds")]
    return rows


def counts(rows):
    out = {}
    for row in rows:
        key = (row.get("rule") or "—", row.get("decision") or "?")
        out[key] = out.get(key, 0) + 1
    return out


def unused(rows):
    """Правила, ни разу не давшие deny, ask или note."""
    fired = {r.get("rule") for r in rows if r.get("decision") in ("deny", "ask", "note")}
    return [rid for rid in RULES if rid not in fired]


def main(argv):
    if not argv or argv[0] not in ("stats", "unused"):
        print(__doc__)
        return 0 if argv[:1] in (["-h"], ["--help"]) else 2
    days = None
    if "--days" in argv:
        value = argv[argv.index("--days") + 1] if argv.index("--days") + 1 < len(argv) else ""
        if not value.isdigit() or int(value) < 1:
            print("--days ждёт число дней больше нуля")
            return 2
        days = int(value)
    rows = load(days)
    span = f"за {days} дн." if days else "за всё время журнала"
    if argv[0] == "stats":
        for (rule, decision), n in sorted(counts(rows).items(), key=lambda kv: -kv[1]):
            print(f"{n:6}  {decision:5} {rule}")
        print(f"\nРешений {span}: {len(rows)}. Журнал: {path()}")
        return 0
    idle = unused(rows)
    for rid in idle:
        hook, _, what = RULES[rid]
        print(f"{rid:24} {hook:6} {what}")
    print(f"\nНи разу не сработали {span}: {len(idle)} из {len(RULES)} правил (решений в журнале: {len(rows)}). "
          "Это кандидаты на разбор, а не на удаление: редкое правило может стеречь редкую беду.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
