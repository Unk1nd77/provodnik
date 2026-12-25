#!/usr/bin/env python3
"""Журнал решений оград Проводника: каждый отказ, вопрос, подсказка и пропуск ворот (gate.py) и сторожа (guard.py),
каждый возврат хода хуком конца хода (stop_check.py: законы из rules.py, краткость) — по строке на нарушение.

Без него «уборку устава» не посчитать: какое правило ни разу не сработало — кандидат на удаление
(вывод отчёта В1, сквозное правило ROADMAP).

  python3 fences.py stats  [--days N]   сколько решений по правилам
  python3 fences.py unused [--days N] [--hook gate|guard|stop]
                                        правила, которые ни разу не отказали и не спросили (--hook — только правила
                                        одного хука; неизвестный хук — код 2)

Строка журнала (~/.claude/provodnik/fences.jsonl, JSON): t (время), hook, decision (deny | ask | note | pass),
decision у хука конца хода — block или pass;
rule (id из RULES; «прочее» — текст не узнан), tool, where (путь или начало команды), cwd, root (копия оболочки),
session (session_id из события хука — какая сессия; с 14.12).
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
    "общий-индекс": ("guard", r"папку делят несколько сессий: добавляй файлы поимённо",
                     "stash, add -A, commit -a, reset --hard, checkout/switch в общей папке"),
    "судья-из-чужой-папки": ("guard", r"это судья или ограда Проводника, а действие идёт из другой папки",
                             "запись в holdout/alarms/hooks/night/устав из копии строителя"),
    "сторож-упал": ("guard", r"сторож упал", "сбой сторожа: спросить человека"),
    # хук конца хода (stop_check.py): законы из rules.py и свои проверки; ответ — block с перечнем
    "краткость": ("stop", r"итог хода — (?:\d+ знаков при пределе|больше одного абзаца)",
                  "итог длиннее предела или не в один абзац без «ВНИМАНИЕ»"),
    "развилка-без-разведчика": ("stop", r"без разведчика|советую", "«советую» про платформу без разведки"),
    "масштаб": ("stop", r"не назван масштаб", "закон 1"),
    "бюджет": ("stop", r"не записан бюджет", "закон 3"),
    "размер-маршрута": ("stop", r"ROUTE\.md — \d+ знаков при пределе", "закон 2"),
    "размер-документа": ("stop", r"оставить решения, убрать рассуждения", "закон 2"),
    "хорошо-когда": ("stop", r"нет строки «Хорошо, когда»", "закон 5"),
    "мусорные-коммиты": ("stop", r"с черновиком или мусорным названием", "закон 8"),
    "секреты-в-репо": ("stop", r"файл с секретами", "закон 8"),
    "колонка-проверка": ("stop", r"таблица шагов без колонки «Проверка»", "шаги без проверки"),
    "вне-маршрута": ("stop", r"ни один шаг в ROUTE\.md не «в работе»", "закон 8"),
    "латание": ("stop", r"это латание", "один файл правится раз за разом"),
    "без-проверки-30-дней": ("stop", r"не дожидаясь конца вехи", "закон 5"),
    "последний-шаг-аудит": ("stop", r"без «аудит\+приёмка» в «Проверке»", "закон 5"),
    "gates-не-читается": ("stop", r"route/gates\.json не читается", "записи проверок потеряны"),
    "возвраты-подряд": ("stop", r"раза подряд — не чини дальше", "эскалация человеку"),
    "проверка-без-подписи": ("stop", r"без подписанного отчёта", "запись проверки рукой"),
    "готово-без-проверки": ("stop", r"отмечен «готово», но", "шаг закрыт без проверки"),
    "пробел-книги-без-строки": ("stop", r"а книга для \S+ пуста и строки", "закон 4"),
    "до-кода-не-пройден": ("stop", r"«До кода» не пройден", "закон 4"),
    "нет-отчёта-шага": ("stop", r"а отчёта шага нет", "build.md"),
    "отчёт-без-до-кода": ("stop", r"в отчёте шага нет строки «До кода»", "build.md"),
    "до-кода-без-библиотеки": ("stop", r"«До кода» без библиотеки или эталона", "build.md"),
    "нет-сметы": ("stop", r"а сметы нет", "закон 3"),
    "нет-gitignore": ("stop", r"а \.gitignore нет", "закон 8"),
    "нет-сценариев": ("stop", r"а скрытых сценариев нет", "build.md"),
    "негодные-карточки": ("stop", r"негодные карточки решений", "decisions.py check"),
}
SOURCES = {"gate": ("gate.py",), "guard": ("guard.py",), "stop": ("stop_check.py", "../rules.py")}


def path():
    return os.path.expanduser("~/.claude/provodnik/fences.jsonl")


def rule_of(hook, text):
    for rid, (owner, sign, _) in RULES.items():
        if owner == hook and re.search(sign, text):
            return rid
    return "прочее"


def decide(output):
    """(решение, текст) из ответа хука: deny/ask — по permissionDecision, block — возврат хода (Stop),
    note — подсказка, pass — молчание."""
    decision, text = "pass", ""
    for line in output.splitlines():
        try:
            answer = json.loads(line)
            spec = answer.get("hookSpecificOutput") or {}
        except (ValueError, AttributeError):
            continue
        if answer.get("decision") == "block":
            return "block", answer.get("reason") or ""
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


def parts(hook, decision, text):
    """Правила одного решения: у возврата хода (block) — по строке на каждое нарушение из перечня."""
    if decision == "pass":
        return ["—"]
    if decision != "block":
        return [rule_of(hook, text)]
    items = [p.strip() for p in re.split(r"\n- |^Краткость: ", text) if p.strip()]
    found = [rule_of(hook, p) for p in items]
    known = [r for r in found if r != "прочее"]
    return list(dict.fromkeys(known)) or ["прочее"]


def record(hook, event, output, now=None):
    try:
        decision, text = decide(output)
        when = now or datetime.datetime.now().isoformat(timespec="seconds")
        lines = [{"t": when, "hook": hook, "decision": decision, "rule": rule,
                  "tool": event.get("tool_name") or "", "where": where(event), "cwd": event.get("cwd") or "",
                  "root": ROOT, "session": event.get("session_id") or ""}  # у кого сработало: cwd у всех сессий один
                 for rule in parts(hook, decision, text)]
        target = path()
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.exists(target) and os.path.getsize(target) > LIMIT:
            os.replace(target, target + ".1")
        with open(target, "a", encoding="utf-8") as handle:
            handle.write("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines))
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


FIELDS = ("t", "rule", "decision")  # по ним считают и отсеивают: не строка — сравнение и счёт упадут


def read(days=None, now=None):
    """(решения, число пропущенных битых строк). Битая — не UTF-8, не JSON, не объект или объект, где
    t, rule или decision не строка: недописанная при сбое строка не должна уносить со счётом весь файл."""
    rows, bad = [], 0
    for name in (path() + ".1", path()):
        try:
            with open(name, "rb") as handle:  # по байтам: обрыв посреди русской буквы портит только свою строку
                for line in handle:
                    if not line.strip():
                        continue
                    try:
                        row = json.loads(line.decode("utf-8"))
                    except (ValueError, RecursionError):
                        row = None
                    if isinstance(row, dict) and all(isinstance(row.get(k, ""), str) for k in FIELDS):
                        rows.append(row)
                    else:
                        bad += 1
        except OSError:
            continue
    if days:
        since = (now or datetime.datetime.now()) - datetime.timedelta(days=days)
        rows = [r for r in rows if r.get("t", "") >= since.isoformat(timespec="seconds")]
    return rows, bad


def shown(text):
    """Поле журнала для печати: управляющие символы и суррогаты — экранированными, иначе строка журнала
    чистит экран, рисует поддельную строку счёта или роняет вывод."""
    return text if text.isprintable() else text.encode("unicode_escape").decode("ascii")


def load(days=None, now=None):
    return read(days, now)[0]


def counts(rows):
    out = {}
    for row in rows:
        key = (row.get("rule") or "—", row.get("decision") or "?")
        out[key] = out.get(key, 0) + 1
    return out


def unused(rows):
    """Правила, ни разу не давшие deny, ask или note."""
    fired = {r.get("rule") for r in rows if r.get("decision") in ("deny", "ask", "note", "block")}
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
    hook = None
    if "--hook" in argv:
        i = argv.index("--hook")
        hook = argv[i + 1] if i + 1 < len(argv) else ""
        if argv[0] != "unused" or hook not in SOURCES:
            print("--hook ждёт gate, guard или stop и работает только с unused")
            return 2
    rows, bad = read(days)
    span = f"за {days} дн." if days else "за всё время журнала"
    skipped = f"\nпропущено битых строк: {bad}" if bad else ""  # у битой строки даты нет: --days их не отсеивает
    if argv[0] == "stats":
        for (rule, decision), n in sorted(counts(rows).items(), key=lambda kv: -kv[1]):
            print(f"{n:6}  {shown(decision):5} {shown(rule)}")
        print(f"\nРешений {span}: {len(rows)}. Журнал: {path()}{skipped}")
        return 0
    pool = [r for r in RULES if hook in (None, RULES[r][0])]
    idle = [r for r in unused(rows) if r in pool]
    for rid in idle:
        hook, _, what = RULES[rid]
        print(f"{rid:24} {hook:6} {what}")
    print(f"\nНи разу не сработали {span}: {len(idle)} из {len(pool)} правил (решений в журнале: {len(rows)}). "
          "Это кандидаты на разбор, а не на удаление: редкое правило может стеречь редкую беду."
          f"{skipped}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
