#!/usr/bin/env python3
"""Подписанные проверки: ревьюер, аудитор, критик и разведчик работают отдельным процессом.

  sign.py run <проект> <роль> --task <файл или текст> [--step <шаг> --kind <ревью|аудит>] [--budget <$>]
  sign.py verify <проект> <файл>      # подписан ли файл и не менялся ли после подписи
  sign.py list <проект>               # что подписано

Роли: code-reviewer, security-reviewer, auditor, critic, scout (файлы agents/<роль>.md).

Почему так: раньше отчёт проверяющего и карточку решения сохранял сам строитель — мог
написать их своей рукой, и ворота проверяли только вид файла. Теперь проверяющего запускает
программа (`claude -p` с переменной PROVODNIK_ROLE), сама сохраняет его ответ в проект
(отчёт — route/reviews/, карточка разведчика — route/decisions/) и кладёт отпечаток файла
в ~/.provodnik/signed/ — вне проекта, куда сторож не пускает строителя. steps.py и ворота
принимают только подписанный и не изменённый после подписи файл. С --step переход шага
записывается сам, по последней строке ответа «ИТОГ: pass | return».
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import rules  # noqa: E402

SIGNED = os.path.expanduser("~/.provodnik/signed")
ROLE_VAR = "PROVODNIK_ROLE"
ROLES = ("code-reviewer", "security-reviewer", "auditor", "critic", "scout")
SINCE = "2026-12-05"  # записи и карточки с этой даты принимаются только подписанными
# Чья подпись годится какому виду проверки шага (skills/provodnik/build.md: ревью — code-reviewer|security-reviewer,
# аудит — auditor; приёмка — holdout.py, роль «приёмщик»). Разведчик (scout) и критик (critic) шаги не проходят.
# Сверяют steps.record (при записи) и rules.unsigned (при проверке переходов, в том числе старых записей).
KIND_ROLES = {"ревью": ("code-reviewer", "security-reviewer"), "аудит": ("auditor",), "приёмка": ("приёмщик",)}
# Разметка вокруг итога (**жирный**, *курсив*, _подчёркивания_, `код`) итог не отменяет; после него — только она.
VERDICT = re.compile(r"ИТОГ[*_`]*:[\s*_`]*(pass|return)[*_` \t]*$", re.IGNORECASE)


def store(project):
    real = os.path.realpath(project)
    tag = hashlib.sha1(real.encode()).hexdigest()[:8]
    return os.path.join(SIGNED, f"{os.path.basename(real)}-{tag}.json")


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def signatures(project):
    try:
        with open(store(project)) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def stamp(project, rel, role, verdict, cost=None, step=None):
    """Подписать файл проекта: его отпечаток, кто проверял, когда, с каким итогом и для какого шага."""
    data = signatures(project)
    data[rel] = {"sha256": digest(os.path.join(project, rel)), "role": role, "verdict": verdict,
                 "date": datetime.datetime.now().isoformat(timespec="minutes"), "cost": cost}
    if step is not None:
        data[rel]["step"] = str(step)
    os.makedirs(SIGNED, exist_ok=True)
    with open(store(project), "w") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=1)


def verified(project, rel):
    """Подпись файла, если он подписан и не менялся после подписи; иначе None."""
    row = signatures(project).get(rel)
    path = os.path.join(project, rel)
    if not isinstance(row, dict) or "sha256" not in row or not os.path.isfile(path):
        return None
    return row if digest(path) == row["sha256"] else None


def misfit(row, result, step=None):
    """Почему подписанный отчёт не годится записи шага; None — годится.

    «pass» записывается только по отчёту с итогом pass; отчёт, подписанный для шага, годится только ему.
    """
    if result == "pass" and row.get("verdict") not in ("pass", "card"):
        return f"отчёт подписан с итогом «{row.get('verdict')}», а записывается pass"
    if step is not None and row.get("step") is not None and str(row["step"]) != str(step):
        return f"отчёт подписан для шага {row['step']}, а записывается шаг {step}"
    return None


def new_file(folder, stem, ext=".md"):
    """Создать в папке файл с новым именем: stem.md, stem-2.md… Два отчёта одной минуты не затирают друг друга."""
    os.makedirs(folder, exist_ok=True)
    n = 1
    while True:
        name = stem + (f"-{n}" if n > 1 else "") + ext
        try:
            os.close(os.open(os.path.join(folder, name), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return name
        except FileExistsError:
            n += 1


def agent_text(role):
    text = rules.read(os.path.join(ROOT, "agents", f"{role}.md"))
    head = re.match(r"(?s)---\n(.*?)\n---\n", text)
    tools = re.search(r"(?m)^tools:\s*(.+)$", head.group(1)).group(1) if head else "Read, Grep, Glob"
    return (text[head.end():] if head else text), [t.strip() for t in tools.split(",") if t.strip()]


def run_claude(project, role, prompt, tools, budget):
    env = dict(os.environ, **{ROLE_VAR: role})
    # --plugin-dir: подпроцесс берёт эту копию оболочки, а не установленную (проба 13.12: одноимённый
    # плагин подменяется, хуки идут один раз)
    cmd = ["claude", "-p", prompt, "--model", "sonnet", "--output-format", "json", "--plugin-dir", ROOT,
           "--allowedTools", ",".join(tools), "--max-budget-usd", str(budget)]
    out = subprocess.run(cmd, cwd=project, env=env, capture_output=True, text=True, timeout=2400, check=False,
                         stdin=subprocess.DEVNULL)
    try:
        data = json.loads(out.stdout)
    except ValueError as error:
        raise RuntimeError(f"{role} не ответил: {(out.stderr or out.stdout)[-400:]}") from error
    if data.get("is_error"):
        raise RuntimeError(f"{role} завершился с ошибкой: {str(data.get('result'))[-400:]}")
    return (data.get("result") or "").strip(), data.get("total_cost_usd")


def next_card(project, title):
    folder = os.path.join(project, "route", "decisions")
    os.makedirs(folder, exist_ok=True)
    numbers = [int(m.group(1)) for n in os.listdir(folder) if (m := re.match(r"([0-9]{3})-", n))]
    slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")[:40] or "reshenie"
    return os.path.join("route", "decisions", f"{max(numbers, default=0) + 1:03d}-{slug}.md")


def run(project, role, opt):
    if role not in ROLES:
        raise ValueError("роль — одна из: " + ", ".join(ROLES))
    task = opt.get("task") or ""
    given = os.path.join(project, os.path.expanduser(task)) if task else ""
    task = rules.read(given) if given and os.path.isfile(given) else task
    if len(task.strip()) < 20:
        raise ValueError("нужно задание: --task <файл или текст> — что проверить, масштаб, «Хорошо, когда», команда сценария")
    body, tools = agent_text(role)
    tail = ("Верни только карточку решения по шаблону " + os.path.join(ROOT, "skills", "provodnik", "templates",
            "decision.md") + " — она будет сохранена как есть. Карточка — первой, всегда, даже если в проекте "
            "что-то не так: замечания (ROUTE.md, законы, «ВНИМАНИЕ») — только после неё, разделом «## Замечания»."
            if role == "scout" else
            "Самой последней строкой ответа напиши ровно «ИТОГ: pass» (принять) или «ИТОГ: return» (вернуть). "
            "Ревью возвращает работу при любой находке CRITICAL или HIGH.")
    prompt = body + f"\n\n## Задание\nПроект: {project}\n\n{task}\n\n## Ответ\n{tail}\n"
    reply, cost = run_claude(project, role, prompt, tools, opt.get("budget", "3"))
    when = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    if role == "scout":
        start = re.search(r"(?m)^#\s", reply)  # текст до заголовка карточки — не карточка: в «Замечания»
        if start and start.start() > 0 and re.search(r"(?mi)^\*{0,2}Вердикт", reply[start.start():]):
            reply = reply[start.start():].rstrip() + "\n\n## Замечания\n\n" + reply[:start.start()].strip()
        if not re.search(r"(?mi)^\*{0,2}Вердикт", reply):
            raise ValueError("разведчик не вернул карточку (нет строки «Вердикт»): " + reply[-300:])
        import decisions  # noqa: E402
        flaws = decisions.problems(decisions.parse_card(reply))
        if flaws and not opt.get("_again"):  # опыт 3: подписанная карточка была негодна (ссылки без https://)
            print("разведчик: карточка негодна (" + "; ".join(flaws) + ") — повторяю заказ один раз")
            again = dict(opt, _again=True, task=task + "\n\nПрошлая карточка негодна: " + "; ".join(flaws)
                         + ". Исправь это; источники — полными адресами https://…")
            return run(project, role, again)
        if flaws:
            raise ValueError("карточка разведчика негодна и после повтора: " + "; ".join(flaws))
        job = re.search(r"(?mi)^\*{0,2}Работа:?\*{0,2}:?\s*(.+)$", reply)
        rel, verdict = next_card(project, job.group(1) if job else role), "card"
    else:
        found = VERDICT.search(reply)
        if not found:
            raise ValueError(f"{role} не написал последней строкой «ИТОГ: pass|return» — отчёт не принят, повтори")
        verdict = found.group(1).lower()
        rel = os.path.join("route", "reviews", new_file(os.path.join(project, "route", "reviews"), f"{when}-{role}"))
    os.makedirs(os.path.dirname(os.path.join(project, rel)), exist_ok=True)
    with open(os.path.join(project, rel), "w") as handle:
        handle.write(reply + "\n")
    stamp(project, rel, role, verdict, cost, step=opt.get("step") if role != "scout" else None)
    print(f"{role}: {verdict}. Отчёт: {rel} (подписан; правка файла снимет подпись)."
          + (f" Стоило ${cost:.2f}." if cost else ""))
    if opt.get("step") and role != "scout":
        import steps
        kind = opt.get("kind") or ("аудит" if role == "auditor" else "ревью")
        extra = {"by": role, "report": rel}
        show = re.search(r"(?m)^Показ:\s*(route/show/\S+)", reply)
        if show:
            extra["show"] = show.group(1)
        code = steps.record(project, verdict, opt["step"], kind, extra)
        return code or (0 if verdict == "pass" else 1)
    return 0 if verdict in ("pass", "card") else 1


def main():
    argv, args, opt, i = sys.argv[1:], [], {}, 0
    if {"--help", "-h"} & set(argv):  # справка по просьбе — не ошибка
        print(__doc__)
        return 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            opt[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            args.append(argv[i])
            i += 1
    if len(args) < 2 or args[0] not in ("run", "verify", "list"):
        print(__doc__)
        return 1
    if args[0] == "verify" and len(args) < 3:  # без имени файла проверять нечего: справка и код 2
        print(__doc__, file=sys.stderr)
        return 2
    project = os.path.realpath(os.path.expanduser(args[1]))
    try:
        if rules.route_info(project) is None:
            template = os.path.join(ROOT, "skills", "provodnik", "templates", "ROUTE.md")
            raise ValueError(f"в {project} нет ROUTE.md — сначала маршрут: прочитай шаблон {template} (Read) и "
                             f"запиши заполненный в {project}/ROUTE.md (Write), с масштабом и бюджетом, затем повтори "
                             "эту команду (разведчика в обход sign.py не запускай: карточку без подписи ворота не примут)")
        if args[0] == "list":
            for rel, row in sorted(signatures(project).items()):
                if not (isinstance(row, dict) and all(isinstance(row.get(k), str)
                                                      for k in ("sha256", "date", "role", "verdict"))):
                    print(f"{rel} — запись подписи повреждена")
                    continue
                ok = "подписан" if verified(project, rel) else "ИЗМЕНЁН после подписи или удалён"
                print(f"{row['date']}  {row['role']:18} {row['verdict']:7} {rel} — {ok}")
            return 0
        if args[0] == "verify":
            rel = os.path.relpath(os.path.realpath(os.path.join(project, args[2])), project)
            row = verified(project, rel)
            print(f"{rel}: " + (f"подписан ({row['role']}, {row['date']})" if row else "не подписан или изменён"))
            return 0 if row else 1
        return run(project, args[2] if len(args) > 2 else "", opt)
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, OSError) as error:
        print(f"Не сделано: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
