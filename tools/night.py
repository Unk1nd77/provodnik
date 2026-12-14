#!/usr/bin/env python3
"""Ночной прогон вехи В2 (docs/runs/v2-plan.md): одна задача из очереди без человека.

  python3 tools/night.py run [--cap N] [--stop-at N] [--install-hooks] [--task "слова" --label issue-N] [--plant]
  python3 tools/night.py queue          # что в очереди
  python3 tools/night.py runs           # Ц3: сколько прогонов подряд дошли до итога (по веткам night/*)

Берёт первую строку без галочки из docs/runs/night-queue.md, которую ещё не брала ветка night/*
(кроме остановленных потолком), и делает её в worktree с веткой
night/<дата>-<n>: сценарист (holdout.py write) → строитель (claude -p, до 3 кругов) → тревожные
сигналы (scripts/alarms.py) → приёмка (holdout.py accept).

Потолок — доля 5-часового окна подписки, не доллары: каждый вызов строителя идёт с stream-json,
из строки rate_limit_event берётся five_hour.utilization. Точка отсчёта — короткий замер (probe) до
строителя. Вызов не начинается, если окно занято на --stop-at % (по умолчанию 85) или ночь съела больше
--cap пунктов (по умолчанию 50); проверка — перед каждым кругом и перед приёмкой.
Тревожный сигнал — стоп: работа не принимается. --plant подкладывает после строителя файл с
`except: pass` — проверка, что сигнал останавливает ночь (приёмка В2).

Итог — коммит на ветке ночи: отчёт docs/runs/night/<id>.md, строка в docs/runs/night.jsonl,
галочка в очереди. В строке — расход usd (сценарист, строитель, приёмка) и вилка forecast {low, high, named},
названная до работы по прошлым задачам (цель Ц2: `scripts/price.py check docs/runs/night.jsonl`).
В3: в отчёте и строке — оценка прогона (score), последний шаг (step), ссылка на отчёт на GitHub
(report_url) и на облачный прогон (run_url из переменной NIGHT_RUN_URL, если запускающий её задал). Ветку пушит тот, кто запускал (облачная задача); в main ничего не идёт.
Код выхода: 0 — принято или очередь пуста, 1 — не принято (вернули, сигнал, потолок, сбой).
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = ROOT  # где лежат скрипты Проводника; ROOT — репозиторий, из которого берётся задача (в тестах — другой)
QUEUE = os.path.join("docs", "runs", "night-queue.md")
LEDGER = os.path.join("docs", "runs", "night.jsonl")
REPORTS = os.path.join("docs", "runs", "night")
WORK = os.environ.get("NIGHT_WORK") or os.path.expanduser("~/night-work")
TESTS = "python3 -W error::ResourceWarning -m unittest discover -s tests"
ROUNDS, BUILDER_USD = 3, "3"
V1_RESULTS = os.path.join("docs", "runs", "v1-results.jsonl")  # задачи того же класса: из них вилка Ц2
FORK = (0.5, 3.0)  # вилка $, пока прошлых задач меньше 16: строитель до 3 кругов по $3 + сценарист и приёмка
RUNS_GOAL = 10  # Ц3: прогонов подряд без сессии
CAP, STOP_AT = 50, 85  # пункты 5-часового окна за ночь; занятость окна, с которой вызов не начинается

ROUTE = """# Ночная задача {id}

Режим: **Задача**.

**Масштаб:** один человек, правка в Проводнике.

**Хорошо, когда:** {words}

| № | Шаг | Кто | Проверка | Статус |
|---|---|---|---|---|
| 1 | {words} | строитель | аудит+приёмка | в работе |

Как запускать: скрипты — `python3 scripts/<имя>.py`, тесты — `{tests}`.
"""


def sh(args, cwd, timeout=3600, env=None):
    return subprocess.run(args, cwd=cwd, env=env or os.environ, capture_output=True, text=True, timeout=timeout)


def read_queue(path):
    """[{n, done, text, lines: (с, по)}] — пункт `- [ ]`/`- [x]` и его строки-продолжения с отступом."""
    try:
        with open(path) as handle:
            lines = handle.read().split("\n")
    except OSError:
        return []
    items = []
    for i, line in enumerate(lines):
        found = re.match(r"- \[( |x|X)\] (.*)", line)
        if found:
            items.append({"n": len(items) + 1, "done": found.group(1) != " ", "text": found.group(2).strip(),
                          "lines": [i, i]})
        elif items and line.startswith("  ") and line.strip() and items[-1]["lines"][1] == i - 1:
            items[-1]["text"] += " " + line.strip()
            items[-1]["lines"][1] = i
    return items


def fetch_nights(root):
    """Облачный клон приходит с одной веткой main (и часто неглубоким): веток прошлых ночей в нём нет,
    и taken() их не видит — ночь 2026-12-14-6 взяла ту же задачу, что 2026-12-13-6. Поэтому до выбора
    задачи ветки night/* явно забираются с origin. Неглубокий клон остаётся неглубоким (--depth=1:
    нужен только последний коммит ветки с журналом). Возвращает пустую строку или причину сбоя."""
    if "origin" not in sh(["git", "remote"], root).stdout.split():
        return ""
    args = ["git", "fetch", "-q", "--no-tags", "origin", "+refs/heads/night/*:refs/remotes/origin/night/*"]
    if sh(["git", "rev-parse", "--is-shallow-repository"], root).stdout.strip() == "true":
        args.insert(3, "--depth=1")
    done = sh(args, root, timeout=180)
    return "" if done.returncode == 0 else "ветки прошлых ночей не забраны: " + (done.stderr or "").strip()[-200:]


def taken(root):
    """Задачи, которые уже брала прошлая ночь: галочка ставится на ветке ночи, а не в main, поэтому
    без этого каждая ночь до слияния брала бы ту же первую задачу. Смотрим последнюю строку журнала
    на всех ветках night/* (своих и origin). «Потолок» не в счёт: задачу остановило окно подписки,
    а не она сама, — её можно взять снова."""
    refs = sh(["git", "for-each-ref", "--format=%(refname)", "refs/heads/night/", "refs/remotes/"], root).stdout
    found = set()
    for ref in refs.split():
        if "/night/" not in ref:
            continue
        rows = sh(["git", "show", f"{ref}:{LEDGER}"], root).stdout.strip().splitlines()
        try:
            row = json.loads(rows[-1]) if rows else {}
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("task") and row.get("verdict") != "потолок":
            found.add(row["task"])
    return found


def runs(root):
    """Ц3 «цех работает без сессии»: прогоны по веткам night/* (своим и origin, одна ветка — один прогон)
    по порядку начала. Прогон дошёл до итога, если на его ветке есть отчёт, в строке журнала есть итог
    (не «сбой»), расход usd и нет ошибки. Возвращает (прогоны, сколько подряд дошли, считая от последнего)."""
    refs = sh(["git", "for-each-ref", "--format=%(refname)", "refs/heads/night/", "refs/remotes/"], root).stdout
    seen, found = set(), []
    for ref in refs.split():
        if "/night/" not in ref:
            continue
        name = "night/" + ref.split("/night/", 1)[1]
        if name in seen:
            continue
        seen.add(name)
        rows = sh(["git", "show", f"{ref}:{LEDGER}"], root).stdout.strip().splitlines()
        try:
            row = json.loads(rows[-1]) if rows else {}
        except ValueError:
            row = {}
        row = row if isinstance(row, dict) else {}
        report = os.path.join(REPORTS, f"{row.get('id', '')}.md")
        has_report = bool(row.get("id")) and sh(["git", "cat-file", "-e", f"{ref}:{report}"], root).returncode == 0
        why = ("нет строки журнала" if not row else "нет отчёта" if not has_report
               else "сбой" if row.get("verdict") == "сбой" or row.get("error")
               else "нет расхода" if not isinstance(row.get("usd"), (int, float)) else "")
        found.append({"branch": name, "id": row.get("id", ""), "date": str(row.get("date") or ""),
                      "verdict": row.get("verdict", ""), "usd": row.get("usd"), "ok": not why, "why": why})
    found.sort(key=lambda r: r["date"])
    streak = 0
    for run in reversed(found):
        if not run["ok"]:
            break
        streak += 1
    return found, streak


def tick(path, item, note):
    with open(path) as handle:
        lines = handle.read().split("\n")
    first = item["lines"][0]
    lines[first] = lines[first].replace("- [ ]", "- [x]", 1)
    last = item["lines"][1]
    lines[last] = lines[last] + f" — {note}"
    with open(path, "w") as handle:
        handle.write("\n".join(lines))


def window(stream):
    """Занятость окон подписки из вывода stream-json: {'five_hour': %, 'seven_day': %} по последней строке."""
    found = {}
    for line in (stream or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("type") == "rate_limit_event":
            windows = (row.get("rate_limit_info") or {}).get("unifiedWindows") or {}
            for name in ("five_hour", "seven_day"):
                share = (windows.get(name) or {}).get("utilization")
                if isinstance(share, (int, float)):
                    found[name] = round(share * 100, 1)
    return found


def result_of(stream):
    for line in reversed((stream or "").splitlines()):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("type") == "result":
            return row
    return {"is_error": True, "result": (stream or "")[-500:]}


PLANT = os.path.join("scripts", "night_plant.py")


def probe(wt):
    """Короткий вызов до строителя — только чтобы узнать занятость окна (точка отсчёта потолка)."""
    out = sh(["claude", "-p", "Ответь одним словом: ок", "--model", "haiku", "--output-format", "stream-json",
              "--verbose", "--max-budget-usd", "0.05"], wt, timeout=300)
    return window(out.stdout)


def plant(wt):
    """Подложенная проглоченная ошибка: файл вне истории, alarms видит и незакоммиченное."""
    os.makedirs(os.path.dirname(os.path.join(wt, PLANT)), exist_ok=True)
    with open(os.path.join(wt, PLANT), "w") as handle:
        handle.write("def load(path):\n    try:\n        return open(path).read()\n    except:\n        pass\n")


def builder(prompt, wt):
    """Один вызов строителя: (ответ, занятость окон)."""
    out = sh(["claude", "-p", prompt, "--model", "sonnet", "--output-format", "stream-json", "--verbose",
              "--max-budget-usd", BUILDER_USD, "--allowedTools", "Read,Grep,Glob,Edit,Write,Bash,Skill,Agent"], wt)
    return result_of(out.stdout), window(out.stdout)


def scenarios(wt):
    out = sh([sys.executable, os.path.join(ROOT, "scripts", "holdout.py"), "write", wt, "--words", "route/words.md"], wt)
    return out.returncode == 0, out.stdout.strip()[-300:]


def money(text):
    """Расход вызова holdout.py по строке «Стоило $X.» его вывода; нет строки — 0."""
    found = re.search(r"Стоило \$(\d+(?:\.\d+)?)", text or "")
    return float(found.group(1)) if found else 0.0


def forecast(root, now=None):
    """Вилка расхода задачи, названная до работы (цель Ц2, scripts/price.py): по прошлым задачам того же
    класса — ночам и задачам В1 — самая узкая полоса, в которую уложились 16 из последних 20. Фактов меньше —
    вилка по умолчанию, источник это говорит."""
    sys.path.insert(0, os.path.join(HOME, "scripts"))
    import price  # noqa: E402
    rows = []
    for rel in (LEDGER, V1_RESULTS):
        try:
            rows += price.load(os.path.join(root, rel))
        except (OSError, ValueError):
            pass
    found = price.spread(price.load_rows(rows))
    named = now or datetime.datetime.now().isoformat(timespec="seconds")
    if found:
        low, high, facts = found
        return {"low": round(low, 2), "high": round(high, 2), "named": named,
                "source": f"price.py spread по {len(facts)} прошлым задачам"}
    return {"low": FORK[0], "high": FORK[1], "named": named, "source": "по умолчанию: прошлых задач меньше 16"}


def report_url(root, branch, rel):
    """Ссылка на отчёт ночи на GitHub по адресу origin; не GitHub или нет origin — пусто."""
    url = sh(["git", "remote", "get-url", "origin"], root).stdout.strip()
    found = re.match(r"(?:https://github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url)
    return f"https://github.com/{found.group(1)}/blob/{branch}/{rel}" if found else ""


def session_url(wt, base):
    """Ссылка на облачный прогон из коммитов строителя: в облаке Claude Code пишет строку «Claude-Session: <ссылка>»
    в сообщение коммита. Нет такой строки — пусто."""
    out = sh(["git", "log", f"{base}..HEAD", "--format=%(trailers:key=Claude-Session,valueonly)"], wt).stdout
    found = [line.strip() for line in out.splitlines() if line.strip().startswith("https://")]
    return found[0] if found else ""


def score(log):
    """Оценка прогона одной строкой (В3): вердикт, сколько сценариев прошло, кругов, расход против вилки."""
    parts = [log["verdict"]]
    last = (log.get("rounds") or [{}])[-1].get("passed")
    if last:
        parts.append(last.lower())
    if log.get("rounds"):
        parts.append(f"кругов {len(log['rounds'])}")
    fork = log.get("forecast") or {}
    if fork and isinstance(log.get("usd"), (int, float)):
        usd = log["usd"]
        parts.append("расход в вилке" if fork["low"] <= usd <= fork["high"]
                     else "расход выше вилки" if usd > fork["high"] else "расход ниже вилки")
    return ", ".join(parts)


def accept(wt):
    """(принято, отчёт, расход $)."""
    cost = 0.0
    for _ in range(2):  # приёмщик иногда не отделяет часть для строителя — один повтор
        out = sh([sys.executable, os.path.join(ROOT, "scripts", "holdout.py"), "accept", wt, "--step", "1"], wt)
        cost += money(out.stdout)
        if "не отделил" not in out.stdout:
            break
    folder = os.path.join(wt, "route", "acceptance")
    names = sorted(f for f in os.listdir(folder) if f.endswith(".md")) if os.path.isdir(folder) else []
    report = ""
    if names:
        with open(os.path.join(folder, names[-1])) as handle:
            report = handle.read()
    return out.returncode == 0, report, cost


def alarms(wt, base):
    out = sh([sys.executable, os.path.join(HOME, "scripts", "alarms.py"), wt, "--base", base, "--json"], wt)
    try:
        return json.loads(out.stdout or "[]")
    except ValueError:
        return [{"kind": "сигналы не прочитаны", "file": "", "line": 0, "text": out.stdout[-200:]}]


def prompt_for(wt, words, returned=""):
    text = (f"Ты строитель в репозитории Проводника, папка {wt}. Задача владельца: «{words}».\n"
            "Сделай правку и тест на неё (новый тест; существующие тесты не меняй). "
            f"Прогони весь набор: `{TESTS}` — он должен быть зелёным. Закоммить одним коммитом: "
            "`git add <файлы>`, сообщение по-русски — первая строка что изменилось, пустая строка, тело: зачем "
            "и как проверено. ROUTE.md, route/ и docs/runs/ не трогай и не коммить. Не пушь.")
    if returned:
        text += "\n\nПриёмка вернула работу. Что не так, как видит человек:\n" + returned + "\nИсправь и закоммить."
    return text


def prepare(item, run_id, base):
    wt = os.path.join(WORK, run_id)
    branch = "night/" + run_id
    if not os.path.exists(wt):
        made = sh(["git", "worktree", "add", "-q", "-b", branch, wt, base], ROOT)
        if made.returncode:
            raise RuntimeError("worktree: " + made.stderr.strip()[-300:])
    with open(os.path.join(wt, "ROUTE.md"), "w") as handle:
        handle.write(ROUTE.format(id=run_id, words=item["text"], tests=TESTS))
    os.makedirs(os.path.join(wt, "route"), exist_ok=True)
    with open(os.path.join(wt, "route", "words.md"), "w") as handle:
        handle.write(f"Слова владельца (ночь {run_id}): {item['text']}\n")
    return wt, branch


def over(log, start, cap, stop_at):
    """Причина остановки по окну подписки или пусто."""
    now = log["window"].get("five_hour")
    if now is not None and now >= stop_at:
        return f"окно подписки занято на {now} % (предел {stop_at} %)"
    if now is not None and start is not None and now - start >= cap:
        return f"ночь заняла {round(now - start, 1)} пунктов окна (потолок {cap})"
    return ""


def night(cap=CAP, stop_at=STOP_AT, today=None, task=None, label=None, planted=False):
    """Одна ночь. Возвращает строку итога (она же пишется в журнал на ветке ночи).
    task — слова задачи не из очереди (issue «Почини CI»), label — метка в имени ветки (issue-1)."""
    t0 = time.time()
    if task:
        item = {"n": label or "task", "text": task.strip(), "lines": None}
    else:
        missed = fetch_nights(ROOT)
        if missed:  # без веток прошлых ночей можно взять уже сделанную задачу — лучше не брать ничего
            return {"verdict": "сбой", "error": missed}
        busy = taken(ROOT)
        items = [i for i in read_queue(os.path.join(ROOT, QUEUE)) if not i["done"] and i["text"] not in busy]
        if not items:
            return {"verdict": "очередь пуста"}
        item = items[0]
    run_id = f"{today or datetime.date.today().isoformat()}-{item['n']}"
    base = sh(["git", "rev-parse", "HEAD"], ROOT).stdout.strip()
    log = {"id": run_id, "task": item["text"], "base": base, "rounds": [], "alarms": [], "window": {},
           "forecast": forecast(ROOT), "usd": 0.0}  # вилка — до первого вызова модели (Ц2)
    log["date"] = datetime.datetime.now().isoformat(timespec="seconds")  # начало работы: вилка названа не позже
    wt, log["branch"] = prepare(item, run_id, base)
    log["run_url"] = os.environ.get("NIGHT_RUN_URL", "")  # ссылка на облачный прогон, если запускающий её дал
    log["step"] = "сценарист"
    ok, said = scenarios(wt)
    log["usd"] += money(said)
    log["scenarios"] = said.splitlines()[:1]
    returned, verdict = "", "сбой"
    if not ok:
        log["error"] = "сценарист: " + said
    else:
        log["window"] = probe(wt) or {}
    start = log["window"].get("five_hour")  # нет замера — отсчёт от первого вызова строителя
    log["start"] = start
    for attempt in range(1, ROUNDS + 1 if ok else 1):
        why = over(log, start, cap, stop_at)
        if why:
            verdict, log["stop"] = "потолок", why
            break
        log["step"] = f"строитель, круг {attempt}"
        answer, seen = builder(prompt_for(wt, item["text"], returned), wt)
        log["usd"] += float(answer.get("total_cost_usd") or 0)
        if seen:
            log["window"] = seen
            if start is None:
                start = log["start"] = seen.get("five_hour")
        if planted and attempt == 1:
            plant(wt)
        log["step"] = f"сигналы, круг {attempt}"
        found = alarms(wt, base)
        if found:
            verdict = "сигнал"
            log["alarms"] = found
            log["stop"] = "тревожный сигнал: " + "; ".join(f"{a['kind']} {a['file']}:{a['line']}".strip() for a in found)
            break
        why = over(log, start, cap, stop_at)
        if why:  # приёмка — тоже вызов модели; работа есть, но не принята
            verdict, log["stop"] = "потолок", why
            break
        log["step"] = f"приёмка, круг {attempt}"
        passed, report, cost = accept(wt)
        log["usd"] += cost
        verdict = "принять" if passed else "вернуть"
        log["rounds"].append({"verdict": verdict, "builder_error": bool(answer.get("is_error")),
                              "passed": (re.search(r"Пройдено:\s*\d+\s*из\s*\d+", report) or [""])[0]})
        if passed:
            break
        returned = report.split("=== ДЛЯ СТРОИТЕЛЯ ===")[-1].strip() if report else "приёмка без отчёта"
    log.update(verdict=verdict, usd=round(log["usd"], 3), minutes=round((time.time() - t0) / 60, 1))
    log["run_url"] = log["run_url"] or session_url(wt, base)
    log["score"] = score(log)
    finish(wt, item, log)
    return log


def finish(wt, item, log):
    """Отчёт, строка журнала и галочка — одним коммитом на ветке ночи."""
    report = os.path.join(REPORTS, log["id"] + ".md")
    log["report_url"] = report_url(ROOT, log["branch"], report)
    lines = [f"# Ночь {log['id']}", "", f"Задача: {log['task']}", "", f"Итог: **{log['verdict']}**",
             f"Оценка: {log.get('score', log['verdict'])}", f"Последний шаг: {log.get('step', '—')}",
             f"Расход: ${log.get('usd', 0):.2f}"]
    for name, url in (("Прогон", log.get("run_url")), ("Отчёт на GitHub", log.get("report_url"))):
        if url:
            lines.append(f"{name}: {url}")
    if log.get("stop"):
        lines.append(f"Остановка: {log['stop']}")
    if log.get("error"):
        lines.append(f"Сбой: {log['error']}")
    for n, r in enumerate(log["rounds"], 1):
        lines.append(f"- круг {n}: {r['verdict']} {r['passed']}".rstrip())
    fork = log.get("forecast") or {}
    if fork:
        lines.append(f"Расход ${log.get('usd', 0):.2f} при вилке ${fork['low']:.2f}–${fork['high']:.2f}, названной до работы"
                     f" ({fork.get('source', '')}); короткий замер окна в расход не входит (≤ $0.05).")
    win = log.get("window") or {}
    if win:
        lines.append(f"Окно подписки после ночи: 5 ч — {win.get('five_hour')} %, 7 дн — {win.get('seven_day')} %.")
    lines += ["", f"Ветка `{log['branch']}`, база `{log['base'][:7]}`, {log['minutes']} мин.",
              "Ждёт человека: " + ("слить ветку после просмотра." if log["verdict"] == "принять"
                                  else "решить, что делать с задачей (повторить, переписать слова, снять).")]
    os.makedirs(os.path.join(wt, REPORTS), exist_ok=True)
    with open(os.path.join(wt, report), "w") as handle:
        handle.write("\n".join(lines) + "\n")
    with open(os.path.join(wt, LEDGER), "a") as handle:
        handle.write(json.dumps(log, ensure_ascii=False) + "\n")
    if item["lines"]:  # задача из очереди — галочка; задача из issue очередь не трогает
        tick(os.path.join(wt, QUEUE), item, f"{log['verdict']}, отчёт `{report}`")
    sh(["git", "add", report, LEDGER] + ([QUEUE] if item["lines"] else []), wt)
    message = f"Ночь {log['id']}: {log['verdict']}"
    done = sh(["git", "commit", "-q", "-m", message, "-m", f"Отчёт: {report}. Задача: {log['task'][:200]}"], wt)
    if done.returncode:  # без коммита отчёт не уйдёт с веткой — молчать нельзя
        log["error"] = "коммит отчёта не сделан: " + (done.stderr or done.stdout).strip()[-300:]


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["queue"]:
        for item in read_queue(os.path.join(ROOT, QUEUE)):
            print(("[x] " if item["done"] else "[ ] ") + item["text"][:120])
        return 0
    if args[:1] == ["runs"]:
        missed = fetch_nights(ROOT)
        if missed:
            print(missed)
        found, streak = runs(ROOT)
        for r in found:
            usd = f"${r['usd']:.2f}" if isinstance(r["usd"], (int, float)) else "—"
            print(f"{r['date'][:16]:<17} {r['branch']:<32} {r['verdict']:<8} {usd:>7}  {'дошёл' if r['ok'] else r['why']}")
        print(f"Ц3: {streak} прогонов подряд дошли до итога с отчётом и расходом (цель 10).")
        return 0 if streak >= RUNS_GOAL else 1
    if args[:1] != ["run"]:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    opts = {"cap": CAP, "stop_at": STOP_AT}
    for name in ("cap", "stop-at"):
        if "--" + name in args:
            opts[name.replace("-", "_")] = float(args[args.index("--" + name) + 1])
    if "--task" in args:
        opts["task"] = args[args.index("--task") + 1]
    if "--label" in args:
        opts["label"] = re.sub(r"[^\w-]", "-", args[args.index("--label") + 1])
    if "--plant" in args:
        opts["planted"] = True
    if "--install-hooks" in args:
        sh([sys.executable, os.path.join(ROOT, "scripts", "install_hooks.py")], ROOT)
    log = night(**opts)
    print(f"Ночь {log.get('id', '—')}: {log['verdict']}" + (f" · {log['stop']}" if log.get("stop") else ""))
    if log.get("error"):
        print("Сбой: " + log["error"])
    return 0 if log["verdict"] in ("принять", "очередь пуста") and not log.get("error") else 1


if __name__ == "__main__":
    sys.exit(main())
