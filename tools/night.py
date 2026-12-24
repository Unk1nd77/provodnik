#!/usr/bin/env python3
"""Ночной прогон вехи В2 (docs/runs/v2-plan.md): одна задача из очереди без человека.

  python3 tools/night.py run [--cap N] [--stop-at N] [--cap-usd $] [--install-hooks] [--task "слова" --label issue-N] [--plant] [--factory устав.json]
  python3 tools/night.py queue          # что в очереди
  python3 tools/night.py queue --lint [файл]   # строки очереди без модели: мера названа, файлы есть, мера достижима
  python3 tools/night.py run --tasks 3   # до трёх задач очереди подряд, потолок окна общий
  python3 tools/night.py run --tasks 5 --cap-usd 8   # потолок расхода запуска в долларах, общий на все задачи
  python3 tools/night.py run --tasks 6 --minutes 12 --push   # облако: итог и push после каждой задачи,
                                        # новые задачи — только первые 12 мин (фоновую команду обрывают на ~30)
  python3 tools/night.py run              # ворота аудита по умолчанию: «принять» только при аудите «чисто»;
                                        # брак — один круг строителю, брак снова — «вернуть»
  python3 tools/night.py run --no-audit-gate   # проба: аудит после «принять», брак не возвращается
  python3 tools/night.py runs           # Ц3: сколько прогонов подряд дошли до итога (по веткам night/*)
  python3 tools/night.py merge-check [--no-ci] [--out файл.md]   # утром: какие ночные ветки сливать и как
  python3 tools/night.py merge-fix      # посреди git merge ночной ветки: слить журнал и очередь ночей
  python3 tools/night.py runs --jsonl | python3 scripts/price.py check /dev/stdin   # Ц2 по всем ночам, без проб
  python3 tools/night.py run --factory ../videogen-tg/factory.json   # ночь чужой фабрики по её уставу (Ц5):
                                        # репозиторий — папка устава; очередь, журнал, отчёты, класс задач, проверка,
                                        # задания строителю и аудитору — из раздела night. --factory идёт с любой командой

Берёт первую строку без галочки из docs/runs/night-queue.md, которую ещё не брала ветка night/*
(кроме остановленных потолком), и делает её в worktree с веткой
night/<дата>-<n>: сценарист (holdout.py write) → строитель (claude -p, до 3 кругов) → тревожные
сигналы (scripts/alarms.py) → приёмка (holdout.py accept) → теневой аудит принятого (claude -p opus,
без вердикта приёмки, до $1.5): поле audit «чисто»/«брак» идёт в счёт Ц1 (scripts/autonomy.py).

Потолок — доля 5-часового окна подписки, не доллары: каждый вызов строителя идёт с stream-json,
из строки rate_limit_event берётся five_hour.utilization. Точка отсчёта — короткий замер (probe) до
строителя. Вызов не начинается, если окно занято на --stop-at % (по умолчанию 85) или ночь съела больше
--cap пунктов (по умолчанию 50); проверка — перед каждым кругом и перед приёмкой.
--cap-usd — второй потолок, в долларах на один запуск run (общий на все задачи --tasks): перед каждым вызовом
модели расход запуска сверяется с ним; достиг — вердикт «потолок» с причиной в отчёте, следующая задача не
начинается. Уже начатый вызов не обрывается, так что перебор — не больше бюджета одного вызова (строитель — $3).
Чужая фабрика может назвать его в уставе: night.cap.run_usd; опция сильнее устава.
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
import math
import os
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import runner  # noqa: E402  общее с tools/v1.py (В6)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOME = ROOT  # где лежат скрипты Проводника; ROOT — репозиторий, из которого берётся задача (в тестах — другой)
QUEUE = os.path.join("docs", "runs", "night-queue.md")
LEDGER = os.path.join("docs", "runs", "night.jsonl")
REPORTS = os.path.join("docs", "runs", "night")
WORK = os.environ.get("NIGHT_WORK") or os.path.expanduser("~/night-work")
TESTS = runner.TESTS
ROUNDS, BUILDER_USD = 3, "3"
AUDIT_USD = "1.5"  # потолок теневого аудитора, как в В1 (tools/v1.py)
AUDIT_KEEP = 8000  # знаков текста аудита в строке журнала: разбор читает scripts/autonomy.py
V1_RESULTS = os.path.join("docs", "runs", "v1-results.jsonl")  # задачи того же класса: из них вилка Ц2
FORK = (0.5, 3.0)  # вилка $, пока прошлых задач меньше 16: строитель до 3 кругов по $3 + сценарист и приёмка
RUNS_GOAL = 10  # Ц3: прогонов подряд без сессии
CAP, STOP_AT = 50, 85  # пункты 5-часового окна за ночь; занятость окна, с которой вызов не начинается
CAP_USD = None  # потолок расхода одного запуска run в долларах (--cap-usd, у фабрики — night.cap.run_usd); None — нет
BUILDER_MODEL, AUDIT_MODEL = "sonnet", "opus"
FACTORY = {}  # устав чужой фабрики (--factory): name, class, check, builder, auditor, plant; пусто — сам Проводник


def factory_settings(path):
    """Настройки ночи из устава чужой фабрики: ({имя переменной модуля: значение}, замечания).
    Замечания не пусты — устав не годится, ночь не начинается. Общие скрипты под фабрику не правятся (Ц5):
    всё своё у фабрики — в её factory.json, раздел night."""
    sys.path.insert(0, os.path.join(HOME, "scripts"))
    import factory  # noqa: E402
    path = os.path.abspath(path)
    try:
        data = factory.load(path)
    except (OSError, ValueError) as error:
        return {}, [f"{path} не читается ({error})"]
    root = os.path.dirname(path)
    found = factory.check(data, root)
    night_part = data.get("night") if isinstance(data, dict) else None
    if not found and not isinstance(night_part, dict):
        found.append("в уставе нет раздела night")
    top = sh(["git", "rev-parse", "--show-toplevel"], root).stdout.strip() if os.path.isdir(root) else ""
    if not found and os.path.realpath(top or "/нет") != os.path.realpath(root):
        found.append(f"устав лежит не в корне репозитория: {root}")
    if found:
        return {}, found
    for key in ("queue", "journal", "reports"):  # учёт ночи — внутри репозитория фабрики, не где попало
        value = night_part.get(key)
        if not isinstance(value, str) or not value or os.path.isabs(value) or ".." in value.split("/"):
            found.append(f"night.{key}: нужен путь внутри репозитория фабрики, а не {value!r}")
    for key in ("builder", "auditor"):
        if not isinstance(night_part.get(key), str):
            found.append(f"night.{key}: агент не назван — чьё задание брать, неизвестно")
    if found:
        return {}, found
    agents = {a["id"]: a for a in data["agents"]}
    made = {"name": data["name"], "class": str(night_part.get("class") or data.get("class") or ""),
            "check": str(night_part.get("check") or ""), "plant": str(night_part.get("plant_text") or "")}
    models = {}
    for role, var in (("builder", "BUILDER_MODEL"), ("auditor", "AUDIT_MODEL")):
        agent = agents[night_part[role]]  # что агент есть в уставе, проверил factory.check
        made[role] = runner.brief_of(os.path.join(root, agent["file"]))
        if not made[role]:
            found.append(f"night.{role}: в {agent['file']} нет текста задания")
        models[var] = agent["model"]
    if found:
        return {}, found
    queue, ledger = night_part["queue"], night_part["journal"]
    cap_part = night_part.get("cap") if isinstance(night_part.get("cap"), dict) else {}
    if "run_usd" in cap_part:  # потолок расхода запуска в долларах; что это число больше нуля, проверил factory.check
        models["CAP_USD"] = float(cap_part["run_usd"])
    return {"ROOT": root, "QUEUE": queue, "LEDGER": ledger, "REPORTS": night_part["reports"],
            "WORK": os.path.join(WORK, re.sub(r"[^\w-]", "-", data["name"])), "FACTORY": made,
            "BOOKKEEPING": {ledger: union_ledger, queue: union_queue}, **models}, []



def sh(args, cwd, timeout=3600, env=None):
    return runner.sh(args, cwd, timeout, env)


def read_queue(path):
    """[{n, done, text, lines: (с, по)}] — пункт `- [ ]`/`- [x]` и его строки-продолжения с отступом."""
    try:
        with open(path) as handle:
            return parse_queue(handle.read())
    except OSError:
        return []


def parse_queue(text):
    lines = text.split("\n")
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


PATH = re.compile(r"(?<![\w/.-])((?:scripts|tools|tests|docs|prompts|skills|agents|library)/[\w./-]*\w)")
SCRIPT = re.compile(r"(?<![\w/.-])([a-z_]+\.py)\b")
GREP = re.compile(r"grep\s+`([^`]+)`\s+(?:в|по)\s+`?([\w./-]+)`?[^—]*—\s+(одна|\d+)\s+строк")


def lint_item(root, text):
    """Проверки строки очереди без модели (ночь 14-9 потратила $1.34 на недостижимую меру). Список замечаний."""
    found = []
    if not re.search(r"\b(Тест|тест|Мера|мера)\b", text):
        found.append("нет меры: в строке не названы ни тест, ни мера")
    named = set(PATH.findall(text))
    for path in sorted(named):
        path = path.rstrip(".")
        if not os.path.exists(os.path.join(root, path)) and not path.startswith("tests/"):
            found.append(f"файла нет: {path}")
    for name in sorted(set(SCRIPT.findall(text))):
        if any(n.endswith("/" + name) for n in named) or name.startswith("test_"):
            continue
        if not any(os.path.exists(os.path.join(root, d, name)) for d in ("scripts", "scripts/hooks", "tools")):
            found.append(f"скрипта нет: {name}")
    for word, where, want in GREP.findall(text):
        want = 1 if want == "одна" else int(want)
        out = sh(["git", "grep", "-n", "-F", word, "--", where], root).stdout.splitlines()
        allowed = {p for p in named if p != where.rstrip("/")} | {n for n in SCRIPT.findall(text)}
        outside = [o for o in out if not any(o.split(":", 1)[0].endswith(a) for a in allowed)]
        if len(outside) > want:
            files = sorted({o.split(":", 1)[0] for o in outside})
            found.append(f"мера недостижима: grep {word} в {where} вне файлов задачи — {len(outside)} строк "
                         f"({', '.join(files)}), а нужно {want}")
        elif len(out) <= want:
            found.append(f"мера уже выполнена: grep {word} в {where} — {len(out)} строк, нужно {want}")
    return found


def lint(root, path=None):
    """[(пункт, замечания)] по невзятым строкам очереди (или любого файла с пунктами «- [ ]»)."""
    busy = taken(root) if path is None else set()
    items = read_queue(path or os.path.join(root, QUEUE))
    return [(i, lint_item(root, i["text"])) for i in items if not i["done"] and i["text"] not in busy]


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
    try:
        # без ключа git не ждёт пароль до таймаута, а сразу отказывает (ревью 2)
        done = sh(args, root, timeout=180, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:  # сеть повисла — это «сбой» ночи, а не трасса
        return "ветки прошлых ночей не забраны: git fetch не ответил за 180 с"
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


def abandoned(root):
    """Брошенные ночи: ветка night/<id> есть, а строки журнала с этим id на ней нет — прогонщик начал и не
    дошёл до finish (оборвалась песочница, убили процесс). Прогон 9 ночи 14.12: агент облака запустил
    прогонщик через nohup … &, решил, что тот кончился, и закрыл песочницу через 19 с."""
    refs = sh(["git", "for-each-ref", "--format=%(refname:short)", "refs/heads/night/"], root).stdout.split()
    found = []
    for ref in refs:
        run_id = ref.split("night/", 1)[-1]
        rows = sh(["git", "show", f"{ref}:{LEDGER}"], root).stdout.strip().splitlines()
        ids = set()
        for line in rows:
            try:
                ids.add(json.loads(line).get("id"))
            except (ValueError, AttributeError):
                continue
        if run_id not in ids:
            found.append(run_id)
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
                      "verdict": row.get("verdict", ""), "usd": row.get("usd"), "ok": not why, "why": why,
                      "task": row.get("task", "")})
    found.sort(key=lambda r: r["date"])
    mark_repeats(found)
    streak = 0
    for run in reversed(found):
        if run.get("repeat"):  # повтор сделанной задачи: в серии не считается и её не рвёт
            continue
        if not run["ok"]:
            break
        streak += 1
    return found, streak


def mark_repeats(rows):
    """Повтор одной задачи (ночь 2026-12-14-6 повторила 2026-12-13-6: облачный клон без веток night/*):
    у второй и следующих строк с той же задачей — repeat = id первой. «Потолок» не в счёт: такую задачу
    берут снова по правилу (taken). rows — по порядку начала; меняются на месте."""
    first = {}
    for row in rows:
        task = row.get("task")
        if not task or row.get("verdict") in ("потолок", "очередь пуста"):
            continue
        if task in first:
            row["repeat"] = first[task]
        else:
            first[task] = row.get("id", "")
    return rows


PROBES = ("-test",)  # пробы судьи (cap-test, plant-test, gate-test, любая --label …-test) — как price.is_probe


def ledger_rows(root):
    """Строки ночей для Ц2 (scripts/price.py): журнал в main и последняя строка каждой ветки night/*
    (своей и origin). Одна ночь — одна строка, по порядку начала. Пробы (cap-test, plant-test, --plant)
    не в счёт: их расход — проверка судьи, а не цена задачи."""
    rows = {}
    path = os.path.join(root, LEDGER)
    texts = []
    if os.path.exists(path):
        with open(path) as handle:
            texts.append(handle.read())
    refs = sh(["git", "for-each-ref", "--format=%(refname)", "refs/heads/night/", "refs/remotes/"], root).stdout
    texts += [sh(["git", "show", f"{ref}:{LEDGER}"], root).stdout for ref in refs.split() if "/night/" in ref]
    for text in texts:
        for line in text.splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("id") and not row.get("planted") \
                    and not str(row["id"]).endswith(PROBES):
                rows[row["id"]] = row
    ordered = mark_repeats(sorted(rows.values(), key=lambda r: str(r.get("date") or "")))
    return [r for r in ordered if not r.pop("repeat", None)]  # Ц2: цена задачи — по первому разу


CI_STEPS = (  # четыре шага .github/workflows/check.yml
    ("Python компилируется", "git ls-files -z '*.py' | xargs -0 python3 -m py_compile"),
    ("JSON читается", "git ls-files -z '*.json' | xargs -0 -n1 python3 -m json.tool > /dev/null"),
    ("Книга крафта годна", "python3 scripts/craft.py lint"),
    ("Тесты скриптов", TESTS),
)
CI_STEP_SECONDS = 900  # предел шага CI в merge-check: весь набор тестов идёт ~3 мин; дольше — шаг упал, а не висит


def awake():
    """На Mac не засыпать, пока идёт этот процесс: merge-check 16.12 шёл 31 мин вместо ~9 — машина уснула посреди CI.
    caffeinate -i -w <pid> сам выходит вместе с процессом. Нет caffeinate (облако, Linux) — ничего."""
    path = shutil.which("caffeinate")
    if path:
        subprocess.Popen([path, "-i", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return bool(path)


def say(text):
    """Ход долгой команды — в stderr сразу: merge-check идёт минуты (CI на каждой ветке), молчание выглядит зависанием."""
    print(text, file=sys.stderr, flush=True)


CHECK_ID = {"GIT_AUTHOR_NAME": "merge-check", "GIT_AUTHOR_EMAIL": "merge-check@localhost",
            "GIT_COMMITTER_NAME": "merge-check", "GIT_COMMITTER_EMAIL": "merge-check@localhost"}


def union_ledger(ours, theirs):
    """night.jsonl при слиянии двух ночей: каждая дописала свою строку в конец — берём обе, одна ночь — одна строка."""
    lines = ours.rstrip("\n").split("\n") if ours.strip() else []
    seen = set()
    for line in lines:
        try:
            seen.add(json.loads(line).get("id"))
        except (ValueError, AttributeError):
            pass
    for line in theirs.rstrip("\n").split("\n") if theirs.strip() else []:
        try:
            key = json.loads(line).get("id")
        except (ValueError, AttributeError):
            key = None
        if line not in lines and (key is None or key not in seen):
            lines.append(line)
            seen.add(key)
    return "\n".join(lines) + "\n"


def union_queue(ours, theirs):
    """night-queue.md при слиянии двух ночей: у каждой своя галочка — переносим галочки «их» строк в «наши»."""
    mine, other = ours.split("\n"), theirs.split("\n")
    for item in parse_queue(theirs):
        if not item["done"]:
            continue
        first, last = item["lines"]
        for own in parse_queue(ours):
            a, b = own["lines"]
            if not own["done"] and other[first][5:].startswith(mine[a][5:]) and b - a == last - first:
                mine[a:b + 1] = other[first:last + 1]
                break
    return "\n".join(mine)


BOOKKEEPING = {LEDGER: union_ledger, QUEUE: union_queue}


def resolve(copy):
    """Разрешить конфликты учёта (журнал и очередь ночей) в идущем слиянии; вернуть оставшиеся конфликты."""
    left = []
    files = sh(["git", "diff", "--name-only", "--diff-filter=U"], copy).stdout.split()
    for path in files:
        joiner = BOOKKEEPING.get(path)
        if not joiner:
            left.append(path)
            continue
        ours = sh(["git", "show", f":2:{path}"], copy).stdout
        theirs = sh(["git", "show", f":3:{path}"], copy).stdout
        with open(os.path.join(copy, path), "w") as handle:
            handle.write(joiner(ours, theirs))
        sh(["git", "add", path], copy)
    return left


def merged(root, ours, theirs):
    """Слияние во временной копии (worktree --detach) без коммита в ветках: (коммит-проба или None, конфликты).
    Конфликты учёта (night.jsonl, night-queue.md) разрешаются как `night.py merge-fix` у владельца. Проба —
    висячий объект commit-tree: ни одна ветка на него не указывает, хуки коммита не участвуют."""
    copy = os.path.join(WORK, "merge-try-" + str(os.getpid()))
    made = sh(["git", "worktree", "add", "-q", "--detach", copy, ours], root)
    if made.returncode:
        return None, ["копия: " + made.stderr.strip()[-200:]]
    try:
        env = dict(os.environ, **CHECK_ID)
        sh(["git", "merge", "--no-commit", "--no-ff", "-q", theirs], copy, env=env)
        left = resolve(copy)
        if left:
            return None, left
        tree = sh(["git", "write-tree"], copy).stdout.strip()
        if not tree:
            return None, ["write-tree не ответил"]
        commit = sh(["git", "commit-tree", tree, "-p", ours, "-p", theirs, "-m", "merge-check"], copy, env=env)
        return commit.stdout.strip() or None, [] if commit.returncode == 0 else [commit.stderr.strip()[-200:]]
    finally:
        sh(["git", "merge", "--abort"], copy)
        sh(["git", "worktree", "remove", "--force", copy], root)


def ci(root, commit, steps=None):
    """Четыре шага CI на коммите во временной копии (worktree --detach); копия удаляется. [(шаг, прошёл, хвост)]."""
    copy = os.path.join(WORK, "merge-check-" + commit[:12])
    made = sh(["git", "worktree", "add", "-q", "--detach", "--lock", "--reason", f"merge-check pid {os.getpid()}",
               copy, commit], root)
    if made.returncode:
        return [("копия", False, made.stderr.strip()[-200:])]
    try:
        result = []
        for name, command in steps or CI_STEPS:
            say(f"  CI {commit[:7]}: {name}…")
            try:
                done = sh(["bash", "-c", command], copy, timeout=CI_STEP_SECONDS)
            except subprocess.TimeoutExpired:
                result.append((name, False, f"таймаут {CI_STEP_SECONDS} с"))
                break
            tail = (done.stdout + done.stderr).strip().splitlines()[-1:] if done.returncode else []
            result.append((name, done.returncode == 0, " ".join(tail)[-200:]))
            if done.returncode:
                break
        return result
    finally:
        sh(["git", "worktree", "remove", "-f", "-f", copy], root)


def alive(pid):
    """Жив ли процесс с таким pid (не мы сами)."""
    if pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def sweep_abandoned(root):
    """Убирает брошенные копии `WORK/merge-check-*` (остаются, если процесс убили посреди CI: 16.12 —
    `merge-check-ed6f958`). Только из `git worktree list` и только прямо в WORK с этим префиксом: чужие пути
    не трогаем (общий `worktree prune` не зовём). Копия, заблокированная живым merge-check (`ci` ставит
    `--lock --reason "merge-check pid N"`), не брошена — её пропускаем. Не удалось убрать — сообщаем."""
    listing = sh(["git", "worktree", "list", "--porcelain"], root).stdout
    base = os.path.realpath(WORK)
    for block in listing.split("\n\n"):
        lines = block.splitlines()
        path = next((x[len("worktree "):] for x in lines if x.startswith("worktree ")), None)
        if not path:
            continue
        parent, name = os.path.split(path)
        if os.path.realpath(parent) != base or not name.startswith("merge-check-"):
            continue
        lock = next((x for x in lines if x == "locked" or x.startswith("locked ")), None)
        if lock is not None:
            found = re.search(r"merge-check pid (\d+)", lock)
            if found and alive(int(found.group(1))):
                continue
        done = sh(["git", "worktree", "remove", "-f", "-f", path], root)  # запись без папки remove тоже берёт
        if done.returncode:
            say(f"merge-check: не удалось убрать {path}: {done.stderr.strip()[-200:]}")


def merge_check(root, main="origin/main", run_ci=True):
    """Утренний разбор ночных веток (только проверка, ничего не сливается): каждая принятая ветка — сливается ли
    с main, проходит ли CI на слитом; все вместе — по порядку начала. Повторы и пробы не предлагаются.
    В начале убирает свои брошенные копии merge-check-* (sweep_abandoned)."""
    sweep_abandoned(root)
    rows = {}
    refs = sh(["git", "for-each-ref", "--format=%(refname)", "refs/remotes/origin/night/", "refs/heads/night/"],
              root).stdout.split()
    for ref in refs:
        lines = sh(["git", "show", f"{ref}:{LEDGER}"], root).stdout.strip().splitlines()
        try:
            row = json.loads(lines[-1]) if lines else {}
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("id") and row["id"] not in rows:
            rows[row["id"]] = dict(row, ref=ref.replace("refs/remotes/", "").replace("refs/heads/", ""))
    ordered = mark_repeats(sorted(rows.values(), key=lambda r: str(r.get("date") or "")))
    checked, together, conflicts_all = [], sh(["git", "rev-parse", main], root).stdout.strip(), []
    for row in ordered:
        say(f"merge-check: {row['ref']}")
        item = {"ref": row["ref"], "id": row["id"], "task": row.get("task", ""), "verdict": row.get("verdict", ""),
                "audit": row.get("audit") or "нет", "conflicts": [], "ci": [], "note": ""}
        tip = sh(["git", "rev-parse", row["ref"]], root).stdout.strip()
        if sh(["git", "merge-base", "--is-ancestor", tip, main], root).returncode == 0:
            item["note"] = "уже в main"
        elif row.get("repeat"):
            item["note"] = f"повтор {row['repeat']} — не сливать"
        elif row.get("planted") or str(row["id"]).endswith(PROBES):
            item["note"] = "проба — не сливать"
        elif row.get("verdict") != "принять":
            item["note"] = "не принята — не сливать"
        elif row.get("audit") == "брак":  # теневой аудит нашёл брак у принятого — сначала починка
            item["note"] = "аудит: брак — не сливать, сначала починка"
        else:
            commit, item["conflicts"] = merged(root, main, row["ref"])
            if commit and run_ci:
                item["ci"] = ci(root, commit)
            if commit:
                step, conflicts = merged(root, together, row["ref"])
                if step:
                    together = step
                else:  # с main сливается, но не с ночами до неё — в команды не идёт (ревью 14.12)
                    conflicts_all.append((row["ref"], conflicts))
                    item["nights_conflicts"] = conflicts
            item["note"] = ("конфликт с main — не сливать без разбора" if item["conflicts"] else
                            "конфликт с ночными ветками до неё — не сливать без разбора"
                            if item.get("nights_conflicts") else "кандидат")
        checked.append(item)
    candidates = [c for c in checked if c["note"] == "кандидат"]
    if run_ci and candidates and together:
        say("merge-check: CI на слиянии всех кандидатов")
    combined = ci(root, together) if run_ci and candidates and together else []
    return {"main": main, "branches": checked, "together_conflicts": conflicts_all, "together_ci": combined}


def merge_report(result, today=None):
    """Отчёт для владельца: ветка → задача → вердикт → аудит → конфликты → тесты; команды слияния по порядку."""
    lines = [f"# Слияние ночных веток — проверка {today or datetime.date.today().isoformat()}", "",
             f"Проверено `night.py merge-check` против `{result['main']}`: слияние во "
             "временной копии (worktree --detach), CI — четыре шага `.github/workflows/check.yml` на слитом. "
             "Конфликты учёта (`night.jsonl`, `night-queue.md`) — не конфликты работы: их сливает "
             "`night.py merge-fix` (строки журнала обеих ночей, галочки обеих). Ничего не слито.", "",
             "| Ветка | Задача | Вердикт | Аудит | Конфликты с main | CI на слитом | Решение |",
             "|---|---|---|---|---|---|---|"]
    def ci_text(steps):
        if not steps:
            return "—"
        bad = [s for s in steps if not s[1]]
        return "4 из 4" if not bad and len(steps) == len(CI_STEPS) else f"упал: {bad[0][0]} ({bad[0][2]})" if bad else "—"
    for b in result["branches"]:
        task = b["task"].replace("|", "/")[:70]
        lines.append(f"| `{b['ref']}` | {task} | {b['verdict']} | {b['audit']} | "
                     f"{', '.join(b['conflicts']) or ('нет' if b['note'] == 'кандидат' else '—')} | {ci_text(b['ci'])} | {b['note']} |")
    good = [b for b in result["branches"] if b["note"] == "кандидат" and not b["conflicts"]
            and (not b["ci"] or all(s[1] for s in b["ci"]))]
    if result["together_ci"] and not all(s[1] for s in result["together_ci"]):
        good = []  # по одной сливаются, вместе CI падает — без разбора не сливать ничего
    lines += ["", "## Все вместе", ""]
    if result["together_conflicts"]:
        for ref, files in result["together_conflicts"]:
            lines.append(f"- `{ref}` конфликтует с ветками до неё: {', '.join(files)}")
    else:
        lines.append("Все кандидаты сливаются друг с другом по порядку без конфликтов.")
    if result["together_ci"]:
        lines.append(f"CI на слиянии всех: {ci_text(result['together_ci'])}.")
    lines += ["", "## Команды слияния (выполняет владелец, по порядку)", "",
              "Блок идёт в подоболочке с `set -e`: первая ошибка останавливает всё, незавершённое слияние "
              "дальше не продолжается.", "", "```bash", "(", "set -e", "git switch main", "git pull --ff-only"]
    for b in good:  # в одинарных кавычках: обратные кавычки из слов задачи не должны исполниться
        words = re.sub(r"[`'\"]", "", b["task"])[:50].strip()
        lines.append(f"git merge --no-ff {b['ref']} -m 'Ночь {b['id']}: {words}' "
                     "|| { python3 tools/night.py merge-fix && git commit --no-edit || exit 1; }")
        # «|| exit 1» обязателен: set -e не срабатывает на провале внутри списка && в правой части ||
    lines += [TESTS, ")", "```", ""]
    if not good:
        lines.insert(-4, "# годных к слиянию нет")
    return "\n".join(lines) + "\n"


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


def spoil(wt, base, text):
    """Подложка фабрики (--plant с --factory): в каждый файл, добавленный строителем от base, дописывается text
    из устава (night.plant_text) — порча, которую должна поймать приёмка, а не сигналы. Возвращает испорченные файлы."""
    names = sh(["git", "-c", "core.quotepath=false", "diff", "--name-only", "--diff-filter=A", base, "HEAD"],
               wt).stdout.splitlines()
    done = []
    for name in names:
        if name in BOOKKEEPING or name.startswith(("route/", REPORTS + "/")):
            continue
        try:
            with open(os.path.join(wt, name), "a", encoding="utf-8") as handle:
                handle.write("\n" + text + "\n")
            done.append(name)
        except OSError:
            continue
    return done


def books_touched(wt, base):
    """Чужая фабрика: строитель не трогает учёт ночи (очередь, журнал, отчёты) и маршрут проекта. Пусто — не тронул.
    ROUTE.md проекта в копии заменён маршрутом задачи под пометкой skip-worktree (runner.prepare): снятая пометка
    или ROUTE.md в коммите — замена ушла бы в ветку и после слияния стёрла бы решения владельца (ревью 18.12)."""
    git = ["git", "-c", "core.quotepath=false"]
    flag = sh(git + ["ls-files", "-v", "ROUTE.md"], wt).stdout
    if flag.strip() and not flag.startswith("S "):
        return "маршрут проекта: пометка skip-worktree с ROUTE.md снята"
    names = set(sh(git + ["diff", "--name-only", "--no-renames", base], wt).stdout.splitlines())
    names |= set(sh(git + ["diff", "--name-only", "--no-renames", base, "HEAD"], wt).stdout.splitlines())
    names |= set(sh(git + ["ls-files", "--others", "--exclude-standard"], wt).stdout.splitlines())
    bad = sorted(n for n in names if n in (QUEUE, LEDGER, "ROUTE.md") or n.startswith(REPORTS.rstrip("/") + "/"))
    return "учёт ночи или маршрут тронут строителем: " + ", ".join(bad) if bad else ""


def plant(wt):
    """Подложенная проглоченная ошибка: файл вне истории, alarms видит и незакоммиченное."""
    os.makedirs(os.path.dirname(os.path.join(wt, PLANT)), exist_ok=True)
    with open(os.path.join(wt, PLANT), "w") as handle:
        handle.write("def load(path):\n    try:\n        return open(path).read()\n    except:\n        pass\n")


def builder(prompt, wt):
    """Один вызов строителя: (ответ, занятость окон)."""
    out = sh(["claude", "-p", prompt, "--model", BUILDER_MODEL, "--output-format", "stream-json", "--verbose",
              "--max-budget-usd", BUILDER_USD, "--allowedTools", "Read,Grep,Glob,Edit,Write,Bash,Skill,Agent"], wt)
    return result_of(out.stdout), window(out.stdout)


SERVICE = ("route/craft.json", "route/gates.json", "route/words.md", "route/acceptance/", "route/acceptance-prev/")


def is_service(name):
    """Служебный файл оболочки в рабочей копии: пишут прогонщик и хуки, не строитель. Остальное в route/ —
    не служебное: у фабрики там своя работа (очередь, заметки к постам)."""
    return any(name == item or (item.endswith("/") and name.startswith(item)) for item in SERVICE)


def unsaved(wt):
    """Незакоммиченное в копии: (служебные файлы оболочки, всё остальное) — по `git status`, с новыми файлами."""
    try:
        out = sh(["git", "-c", "core.quotepath=false", "status", "--porcelain", "-uall"], wt)
    except OSError:  # папки нет — перечислять нечего; пометка о служебных файлах всё равно уйдёт в задание
        return [], []
    names = [line[3:].split(" -> ")[-1].strip().strip('"') for line in (out.stdout or "").splitlines()
             if re.match(r"[ MADRCUT?]{2} \S", line)] if out.returncode == 0 else []
    return [n for n in names if is_service(n)], [n for n in names if not is_service(n)]


def service_note(wt):
    """Добавка к заданию аудитору (пилот Ц5, вывод 5): служебные файлы оболочки лежат в копии незакоммиченными
    всегда — приёмщик пилота записал их в «работа не сохранена целиком». Называем их служебными, а настоящее
    несохранённое строителя — поимённо, чтобы пометка его не спрятала. Приёмщику то же сказано в prompts/acceptor.md."""
    service, work = unsaved(wt)
    text = ("\n\nСлужебные файлы оболочки Проводника в этой папке: " + ", ".join(f"`{n}`" for n in SERVICE)
            + ". Их пишут прогонщик и хуки, а не строитель; в коммит они не идут и незакоммиченными лежат всегда — "
            "это не «несохранённая работа» и не находка.")
    if service:
        text += " Сейчас из них не закоммичены: " + ", ".join(f"`{n}`" for n in service[:20]) + "."
    if work:
        text += (" Кроме служебных, не закоммичено: " + ", ".join(f"`{n}`" for n in work[:20])
                 + (f" и ещё {len(work) - 20}" if len(work) > 20 else "")
                 + " — это уже работа строителя, она не сохранена.")
    return text


def audit(wt, base):
    """Теневой аудит принятой работы (Ц1): opus, без вердикта приёмщика, с потолком AUDIT_USD.
    (вердикт, текст, расход $). stream-json — чтобы разбор не пропал за лишним ходом хука (runner.audit_answer)."""
    prompt = runner.audit_prompt(wt, base, FACTORY.get("auditor", ""), FACTORY.get("check", "")) + service_note(wt)
    out = sh(["claude", "-p", prompt, "--model", AUDIT_MODEL, "--output-format", "stream-json",
              "--verbose", "--max-budget-usd", AUDIT_USD, "--allowedTools", runner.AUDIT_TOOLS], wt,
             env=runner.role_env("теневой аудитор"))
    verdict, text, cost = runner.audit_answer(out.stdout)
    return verdict, text or (out.stderr or out.stdout)[-500:], cost


def scenarios(wt):
    out = runner.scenarios(HOME, wt, run=sh)
    return out.returncode == 0, out.stdout.strip()[-300:]


money = runner.money


def forecast(root, now=None):
    """Вилка расхода задачи, названная до работы (цель Ц2, scripts/price.py): по прошлым задачам того же
    класса — ночам (с веток night/*, без проб и повторов) и задачам В1 (без подложенных: их порча обрывала работу
    на первом круге и занижала низ) — самая узкая полоса, в которую уложились 16 из последних 20. Фактов меньше —
    вилка по умолчанию, источник это говорит."""
    sys.path.insert(0, os.path.join(HOME, "scripts"))
    import price  # noqa: E402
    try:
        rows = [r for r in price.load(os.path.join(root, V1_RESULTS)) if not r.get("planted")]
        latest = {}  # перегон задачи В1 — её новая цена: из прогонов одной задачи берём последний (как Ц1)
        for row in sorted(rows, key=lambda r: str(r.get("date") or "")):
            latest[row.get("n", id(row))] = row
        rows = list(latest.values())
    except (OSError, ValueError):
        rows = []
    rows += ledger_rows(root)  # ночи живут на ветках night/*: без них вилка не училась на ночах (14.12)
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


def tally(report):
    """«Пройдено: N из M» и, если есть, «не проверено K» из отчёта приёмщика. holdout.py принимает при N + K = M
    (K не больше половины), и без K «принять, пройдено: 7 из 11» читается как принятое с провалами (ночь 14-10)."""
    passed = re.search(r"Пройдено:\s*\d+\s*из\s*\d+", report or "")
    skipped = re.search(r"Не проверено:\s*(\d+)", report or "")
    text = passed.group(0) if passed else ""
    if text and skipped and int(skipped.group(1)):
        text += f", не проверено {skipped.group(1)}"
    return text


def score(log):
    """Оценка прогона одной строкой (В3): вердикт, сколько сценариев прошло, кругов, расход против вилки."""
    parts = [log["verdict"]]
    last = (log.get("rounds") or [{}])[-1].get("passed")
    if last:
        parts.append(last.lower())
    if log.get("rounds"):
        parts.append(f"кругов {len(log['rounds'])}")
    if log.get("audit"):
        parts.append(f"аудит: {log['audit']}")
    fork = log.get("forecast") or {}
    if fork and isinstance(log.get("usd"), (int, float)):
        usd = log["usd"]
        parts.append("расход в вилке" if fork["low"] <= usd <= fork["high"]
                     else "расход выше вилки" if usd > fork["high"] else "расход ниже вилки")
    return ", ".join(parts)


def accept(wt):
    """(принято, отчёт, расход $)."""
    out, report, cost = runner.accept(HOME, wt, run=sh)
    return out.returncode == 0, report or "", cost


def alarms(wt, base):
    found, said = runner.alarms(HOME, wt, base, run=sh)
    return found if found is not None else [{"kind": "сигналы не прочитаны", "file": "", "line": 0, "text": said[-200:]}]


def prompt_for(wt, words, returned=""):
    if FACTORY.get("builder"):
        keep = f"ROUTE.md, route/words.md, route/acceptance/, {QUEUE}, {LEDGER} и {REPORTS}/"
        return runner.factory_prompt(wt, words, FACTORY["builder"], FACTORY.get("check", ""), returned, keep_out=keep)
    return runner.builder_prompt(wt, words, returned, keep_out="ROUTE.md, route/ и docs/runs/")


def route_text(run_id, words):
    if FACTORY:
        how = f"Проверка: `{FACTORY['check']}`." if FACTORY.get("check") else "Проверка — в словах задачи."
        if os.path.exists(os.path.join(ROOT, "ROUTE.md")):  # свой маршрут проекта в копии заменён этим — читать там
            how += f" Маршрут и решения проекта — `{os.path.join(ROOT, 'ROUTE.md')}`: только читать."
        return runner.route(f"Ночная задача {run_id}", f"{FACTORY.get('class') or 'задача'} в {FACTORY['name']}",
                            words, how=how)
    return runner.route(f"Ночная задача {run_id}", "правка в Проводнике", words)


def prepare(item, run_id, base):
    wt, branch = os.path.join(WORK, run_id), "night/" + run_id
    runner.prepare(ROOT, wt, branch, base, route_text(run_id, item["text"]),
                   f"Слова владельца (ночь {run_id}): {item['text']}\n", run=sh)
    return wt, branch


def over_usd(spent, cap_usd):
    """Причина остановки по потолку расхода запуска в долларах (--cap-usd) или пусто."""
    if cap_usd is not None and spent >= cap_usd:
        return f"расход запуска ${spent:.2f} достиг потолка ${cap_usd:.2f} (--cap-usd)"
    return ""


def over(log, start, cap, stop_at, cap_usd=None, spent=0.0):
    """Причина остановки по окну подписки или по потолку в долларах, иначе пусто. spent — расход прежних задач
    этого запуска; расход текущей — в log["usd"]."""
    why = over_usd(spent + float(log.get("usd") or 0), cap_usd)
    if why:
        return why
    now = (log.get("window") or {}).get("five_hour")
    if now is not None and now >= stop_at:
        return f"окно подписки занято на {now} % (предел {stop_at} %)"
    if now is not None and start is not None and now - start >= cap:
        return f"ночь заняла {round(now - start, 1)} пунктов окна (потолок {cap})"
    return ""


def fences_on(home=None):
    """Стоят ли ограды Проводника для `claude -p` этой машины (угрозы 14.12, п. 2, 3, 7): guard и gate в хуках
    ~/.claude/settings.json (так ставит --install-hooks) или включён плагин provodnik. Пусто — стоят, иначе причина."""
    path = os.path.join(home or os.path.expanduser("~"), ".claude", "settings.json")
    try:
        with open(path) as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return f"ограды не стоят: нет {path} — запускать с --install-hooks"
    data = data if isinstance(data, dict) else {}
    hooks = json.dumps(data.get("hooks") or {})
    if all(f"scripts/hooks/{name}.py" in hooks for name in ("guard", "gate")):
        return ""
    plugins = data.get("enabledPlugins") or {}
    if isinstance(plugins, dict) and any(str(k).split("@")[0] == "provodnik" and v for k, v in plugins.items()):
        return ""
    return f"ограды не стоят: в {path} нет хуков guard и gate Проводника — запускать с --install-hooks"


def judge_state(root):
    """Снимок судьи: коммит и незакоммиченное в ROOT, откуда идут holdout.py, alarms.py и сам night.py."""
    status = sh(["git", "status", "--porcelain"], root).stdout
    diff = sh(["git", "diff", "HEAD"], root).stdout
    return sh(["git", "rev-parse", "HEAD"], root).stdout.strip(), status, diff


def judge_touched(root, before):
    """Угрозы 14.12, п. 1: строитель с голым Bash может поправить судью в ROOT на эту же ночь. Пусто — не тронут."""
    head, status, diff = judge_state(root)
    if head != before[0]:
        return f"судья тронут: HEAD в {root} сдвинут с {before[0][:7]} на {head[:7]}"
    if (status, diff) != before[1:]:
        changed = sorted(set(status.splitlines()) ^ set(before[1].splitlines())) or ["изменён diff"]
        return f"судья тронут: в {root} изменено — " + "; ".join(line.strip() for line in changed)[:300]
    return ""


def judges():
    """Снимки судьи до строителя: [(папка, снимок)]. У чужой фабрики судья в двух местах — её репозиторий
    (проверка, источники) и оболочка (holdout.py, alarms.py, night.py)."""
    roots = [ROOT] + ([HOME] if FACTORY and os.path.realpath(HOME) != os.path.realpath(ROOT) else [])
    return [(root, judge_state(root)) for root in roots]


def judges_touched(before):
    for root, state in before:
        touched = judge_touched(root, state)
        if touched:
            return touched
    return ""


def shadow(log, wt, base, start, cap, stop_at, judge, verdict, cap_usd=None, spent=0.0):
    """Теневой аудит принятого: пишет audit, audit_text, audit_usd (или audit_skipped). Возвращает вердикт:
    «сбой», если судья тронут, иначе прежний."""
    why = over(log, start, cap, stop_at, cap_usd, spent)
    touched = judges_touched(judge)
    if touched:
        log["error"], log["stop"] = touched, touched
        return "сбой"
    if why:
        log["audit_skipped"] = "потолок: " + why
        return verdict
    log["step"] = "теневой аудит"
    log["audit"], text, cost = audit(wt, base)
    log["usd"] += cost
    log["audit_usd"] = round(log.get("audit_usd", 0) + cost, 3)  # цена аудита отдельно: решать про --audit-gate
    text = runner.scrub(text)  # журнал и отчёт уходят в публичный репозиторий (угрозы 14.12, п. 10)
    log["audit_text"] = text if len(text) <= AUDIT_KEEP else text[:AUDIT_KEEP - 600] + "\n…\n" + text[-500:]
    return verdict


def night(cap=CAP, stop_at=STOP_AT, today=None, task=None, label=None, planted=False, start=None,
          audit_gate=True, cap_usd=None, spent=0.0):
    """Одна ночь. Возвращает строку итога (она же пишется в журнал на ветке ночи).
    task — слова задачи не из очереди (issue «Почини CI»), label — метка в имени ветки (issue-1).
    start — занятость окна в начале всего запуска (--tasks N): потолок общий на все задачи запуска.
    cap_usd — потолок расхода запуска в долларах, spent — сколько запуск уже потратил на прежние задачи."""
    t0 = time.time()
    unguarded = fences_on()
    if unguarded:  # без оград у строителя голый Bash без сторожа — ночь не начинается
        return {"verdict": "сбой", "error": unguarded}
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
    left = abandoned(ROOT)  # до prepare: своя ветка этой ночи ещё не создана
    # первая строка вывода — сразу, с flush: пустой лог в первые секунды значит «не начат», а не «кончился»
    print(f"Ночь {run_id}: начата, задача: {item['text'][:100]}", flush=True)
    base = sh(["git", "rev-parse", "HEAD"], ROOT).stdout.strip()
    log = {"id": run_id, "task": item["text"], "base": base, "rounds": [], "alarms": [], "window": {},
           "forecast": forecast(ROOT), "usd": 0.0}
    if FACTORY.get("class"):  # свой класс — свой счёт Ц1 (autonomy.py); без поля задача ушла бы в «правку скрипта»
        log["class"] = FACTORY["class"]
    if audit_gate:
        log["audit_gate"] = True
    if cap_usd is not None:
        log["cap_usd"] = cap_usd
    if planted:  # подложка — проверка судьи, а не работа класса: autonomy.py не берёт её в счёт Ц1
        log["planted"] = True  # вилка — до первого вызова модели (Ц2)
    log["date"] = datetime.datetime.now().isoformat(timespec="seconds")  # начало работы: вилка названа не позже
    if left:
        log["abandoned"] = left
    wt, log["branch"] = prepare(item, run_id, base)
    judge = judges()  # снимок до строителя: сигналы, приёмка и аудит идут, только если судья нетронут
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
    if start is None:  # нет замера — отсчёт от первого вызова строителя
        start = log["window"].get("five_hour")
    log["start"] = start
    limit, gate_used, attempt = (ROUNDS if ok else 0), False, 0
    while attempt < limit:
        attempt += 1
        why = over(log, start, cap, stop_at, cap_usd, spent)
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
            if FACTORY.get("plant"):
                log["spoiled"] = spoil(wt, base, FACTORY["plant"])
                if not log["spoiled"]:  # портить нечего — это не проверка судьи, а пустой прогон
                    verdict, log["error"] = "сбой", "подложка не поставлена: строитель не добавил новых файлов"
                    log["stop"] = log["error"]
                    break
            else:
                plant(wt)
        touched = judges_touched(judge) or (books_touched(wt, base) if FACTORY else "")
        if touched:
            verdict, log["error"], log["stop"] = "сбой", touched, touched
            break
        log["step"] = f"сигналы, круг {attempt}"
        found = alarms(wt, base)
        if found:
            verdict = "сигнал"
            log["alarms"] = found
            log["stop"] = "тревожный сигнал: " + "; ".join(f"{a['kind']} {a['file']}:{a['line']}".strip() for a in found)
            break
        why = over(log, start, cap, stop_at, cap_usd, spent)
        if why:  # приёмка — тоже вызов модели; работа есть, но не принята
            verdict, log["stop"] = "потолок", why
            break
        touched = judges_touched(judge)
        if touched:
            verdict, log["error"], log["stop"] = "сбой", touched, touched
            break
        log["step"] = f"приёмка, круг {attempt}"
        passed, report, cost = accept(wt)
        log["usd"] += cost
        verdict = "принять" if passed else "вернуть"
        log["rounds"].append({"verdict": verdict, "builder_error": bool(answer.get("is_error")),
                              "passed": tally(report)})
        if passed and audit_gate:  # аудит — ступень до «принять»: брак возвращается строителю один раз
            verdict = shadow(log, wt, base, start, cap, stop_at, judge, verdict, cap_usd, spent)
            if verdict == "принять" and log.get("audit_skipped"):  # принято — только с аудитом «чисто» (18.12)
                verdict, log["stop"] = "потолок", "аудит не сделан: " + log["audit_skipped"]
                break
            if verdict == "принять" and log.get("audit") not in ("чисто", "брак"):
                verdict, log["stop"] = "вернуть", f"аудит без итога: {log.get('audit')}"
                break
            if verdict != "принять" or log.get("audit") != "брак":
                break
            log["rounds"][-1]["audit"] = "брак"
            if gate_used:
                verdict, log["stop"] = "вернуть", "аудит: брак и после возврата строителю"
                break
            gate_used, verdict = True, "вернуть"
            limit = max(limit, attempt + 1)  # возврат по аудиту — свой круг, сверх кругов приёмки
            returned = ("Приёмка прошла, но теневой аудит нашёл брак. Исправь его; приёмка и аудит будут снова.\n\n"
                        + log.get("audit_text", ""))
            for name in ("audit", "audit_text"):
                log.pop(name, None)
            continue
        if passed:
            break
        returned = report.split("=== ДЛЯ СТРОИТЕЛЯ ===")[-1].strip() if report else "приёмка без отчёта"
    if verdict == "принять" and not audit_gate:  # Ц1: принятое идёт в счёт, только пройдя теневой аудит
        verdict = shadow(log, wt, base, start, cap, stop_at, judge, verdict, cap_usd, spent)
    log.update(verdict=verdict, usd=round(log["usd"], 3), minutes=round((time.time() - t0) / 60, 1))
    log["run_url"] = log["run_url"] or session_url(wt, base)
    log["score"] = score(log)
    finish(wt, item, log)
    return log


REPORT_AUDIT = 2500  # знаков слов аудитора в отчёте; полный текст — в строке журнала


def done_lines(wt, log):
    """Части отчёта для человека без знания кода: что сделано (коммиты строителя, файлы), чем проверено
    (тесты в правке, приёмка), что сказал аудитор (его слова, без секретов)."""
    base = log.get("base") or ""
    commits = sh(["git", "log", "--reverse", "--format=%s", f"{base}..HEAD"], wt).stdout.splitlines() if base else []
    files = sh(["git", "diff", "--name-status", base, "HEAD"], wt).stdout.splitlines() if base else []
    files = [f.split("\t") for f in files if f.strip()]
    files = [(kind[:1], path[-1]) for kind, *path in files if path and path[-1] not in BOOKKEEPING
             and not path[-1].startswith(("route/", REPORTS + "/"))]
    lines = ["", "## Что сделано", ""]
    lines += [f"- {c}" for c in commits] or ["- коммитов строителя нет"]
    if files:
        word = {"A": "новый", "M": "изменён", "D": "удалён", "R": "переименован"}
        lines.append("")
        lines.append("Файлы: " + ", ".join(f"`{path}` ({word.get(kind, kind)})" for kind, path in files) + ".")
    tests = [path for _, path in files if path.startswith("tests/")]
    lines += ["", "## Чем проверено", ""]
    lines.append(f"- тесты в правке: {', '.join(f'`{t}`' for t in tests)}" if tests else "- тестов в правке нет")
    last = (log.get("rounds") or [{}])[-1]
    if last.get("passed"):
        lines.append(f"- приёмка по скрытым сценариям (их строитель не видел): {last['passed']}")
    text = (log.get("audit_text") or "").strip()
    if text:
        if len(text) > REPORT_AUDIT:
            text = "…\n" + text[-REPORT_AUDIT:]
        lines += ["", "## Что сказал аудитор", "", f"Вердикт: **{log.get('audit')}**. Его слова (конец, без секретов):", ""]
        lines += ["> " + line if line.strip() else ">" for line in text.splitlines()]
    return lines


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
    if log.get("abandoned"):
        lines.append("Брошенные ночи до этой (ветка есть, итога нет): " + ", ".join(log["abandoned"]))
    if log.get("audit") or log.get("audit_skipped"):
        lines.append(f"Теневой аудит: {log.get('audit') or 'не было — ' + log['audit_skipped']}")
    for n, r in enumerate(log["rounds"], 1):
        lines.append(f"- круг {n}: {r['verdict']} {r['passed']}".rstrip())
    fork = log.get("forecast") or {}
    if fork:
        lines.append(f"Расход ${log.get('usd', 0):.2f} при вилке ${fork['low']:.2f}–${fork['high']:.2f}, названной до работы"
                     f" ({fork.get('source', '')}); короткий замер окна в расход не входит (≤ $0.05).")
    win = log.get("window") or {}
    if win:
        lines.append(f"Окно подписки после ночи: 5 ч — {win.get('five_hour')} %, 7 дн — {win.get('seven_day')} %.")
    lines += done_lines(wt, log)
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


def push(log):
    """Отдать ветку ночи сразу после её итога (--push): облако обрывает фоновую команду через ~30 мин
    (ночь 15.12: три задачи начаты, ни одной ветки) — обрыв теряет не больше задачи, что шла."""
    wt = os.path.join(WORK, log["id"])
    try:
        done = sh(["git", "push", "origin", log["branch"]], wt, timeout=120,
                  env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        return "пуш не прошёл: таймаут 120 с"
    if done.returncode:
        return "пуш не прошёл: " + (done.stderr or done.stdout).strip()[-200:]
    return ""


def report_line(log, pushed=None):
    """Строки итога одной задачи для вывода; печатаются сразу после неё, не в конце запуска."""
    lines = [f"Ночь {log.get('id', '—')}: {log['verdict']}" + (f" · {log['stop']}" if log.get("stop") else "")]
    if log.get("error"):
        lines.append("Сбой: " + log["error"])
    if log.get("abandoned"):
        lines.append("Брошенные ночи (ветка есть, итога нет): " + ", ".join(log["abandoned"]))
    if pushed is not None:
        lines.append(f"Ветка {log['branch']}: " + (pushed or "запушена"))
    return lines


def nights(count=1, cap=CAP, stop_at=STOP_AT, today=None, planted=False, audit_gate=True, minutes=None,
           done=None, cap_usd=None):
    """До count задач очереди подряд за один запуск (--tasks N): у каждой своя ветка, отчёт и строка журнала,
    потолок окна общий — отсчёт от начала первой задачи. Следующая не начинается, если окно уже у потолка,
    если очередь пуста, если задача кончилась сбоем либо потолком или если с начала запуска прошло minutes
    минут (--minutes: облако обрывает фоновую команду). done(log) зовётся сразу после каждой задачи.
    cap_usd — потолок расхода в долларах, тоже общий: расход задач запуска складывается.
    Возвращает строки итогов по порядку."""
    logs, start, t0, spent = [], None, time.time(), 0.0
    for _ in range(max(1, count)):
        if logs and minutes is not None and time.time() - t0 >= minutes * 60:
            logs.append({"verdict": "потолок", "stop": f"следующая задача не начата: прошло "
                         f"{round((time.time() - t0) / 60, 1)} мин из {minutes:g} (--minutes)"})
            break
        if logs:
            last = logs[-1]
            if last["verdict"] in ("сбой", "потолок", "очередь пуста") or last.get("error"):
                break
            why = over_usd(spent, cap_usd)  # до проверки окна: долларовый потолок держится и без замера
            if why:
                logs.append({"verdict": "потолок", "stop": "следующая задача не начата: " + why})
                break
            if start is None:  # без замера окна общий потолок не держится: каждая считала бы от себя (ревью 8б)
                logs.append({"verdict": "потолок", "stop": "потолок: окно не измерено, следующая задача не начата"})
                break
            why = over(last, start, cap, stop_at)
            if why:
                logs.append({"verdict": "потолок", "stop": "следующая задача не начата: " + why})
                break
        logs.append(night(cap=cap, stop_at=stop_at, today=today, planted=planted, start=start,
                          audit_gate=audit_gate, cap_usd=cap_usd, spent=spent))
        spent += float(logs[-1].get("usd") or 0)
        if done:
            done(logs[-1])
        if start is None:
            start = logs[-1].get("start")
    return logs


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if "--factory" in args:  # чужая фабрика: всё дальше — в её репозитории и по её уставу
        at = args.index("--factory")
        value = args[at + 1:at + 2]
        if not value or value[0].startswith("--"):
            print("--factory ждёт путь к уставу фабрики (factory.json)", file=sys.stderr)
            return 2
        settings, problems = factory_settings(value[0])
        if problems:
            for problem in problems:
                print("устав: " + problem, file=sys.stderr)
            return 2
        globals().update(settings)
        del args[at:at + 2]
    if args[:2] == ["queue", "--lint"]:
        rest = args[2:]
        if rest and not os.path.isfile(rest[0]):
            print("файла нет: " + rest[0], file=sys.stderr)
            return 2
        found = lint(ROOT, rest[0] if rest else None)
        for item, problems in found:
            print(("ГОДНА  " if not problems else "НЕ ГОДНА ") + item["text"][:90])
            for problem in problems:
                print("    - " + problem)
        bad = sum(1 for _, p in found if p)
        print(f"Строк: {len(found)}, не прошли проверку: {bad}.")
        return 1 if bad else 0
    if args[:1] == ["queue"]:
        for item in read_queue(os.path.join(ROOT, QUEUE)):
            print(("[x] " if item["done"] else "[ ] ") + item["text"][:120])
        return 0
    if args[:1] == ["runs"]:
        unknown = [a for a in args[1:] if a != "--jsonl"]
        if unknown:  # опечатка в --jsonl молча давала таблицу, и price.py check получал мусор
            print(f"неизвестная опция: {unknown[0]}; есть --jsonl", file=sys.stderr)
            return 2
        missed = fetch_nights(ROOT)
        if missed:
            print(missed, file=sys.stderr if "--jsonl" in args else sys.stdout)
        if "--jsonl" in args:  # для Ц2: python3 tools/night.py runs --jsonl | python3 scripts/price.py check /dev/stdin
            for row in ledger_rows(ROOT):
                print(json.dumps(row, ensure_ascii=False))
            return 0
        found, streak = runs(ROOT)
        for r in found:
            usd = f"${r['usd']:.2f}" if isinstance(r["usd"], (int, float)) else "—"
            state = f"повтор {r['repeat']}, не в счёте" if r.get("repeat") else "дошёл" if r["ok"] else r["why"]
            print(f"{r['date'][:16]:<17} {r['branch']:<32} {r['verdict']:<8} {usd:>7}  {state}")
        print(f"Ц3: {streak} прогонов подряд дошли до итога с отчётом и расходом (цель 10).")
        return 0 if streak >= RUNS_GOAL else 1
    if args[:1] == ["merge-fix"]:  # владелец посреди `git merge` ночной ветки: учёт сливается сам
        left = resolve(os.getcwd())
        print("Учёт ночей слит. " + ("Остались конфликты: " + ", ".join(left) if left else
                                    "Конфликтов не осталось: `git commit --no-edit`."))
        return 1 if left else 0
    if args[:1] == ["merge-check"]:
        out = ""
        if "--out" in args:  # имя файла проверяем до CI: иначе промах всплывёт через минуты
            value = args[args.index("--out") + 1:][:1]
            if not value or not value[0].strip() or value[0].startswith("--"):
                print("--out ждёт файл", file=sys.stderr)
                return 2
            out = value[0]
        awake()
        fetch_nights(ROOT)
        result = merge_check(ROOT, run_ci="--no-ci" not in args)
        text = merge_report(result)
        if out:
            with open(out, "w") as handle:
                handle.write(text)
        print(text)
        return 0
    if args[:1] != ["run"]:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    count = 1
    if "--tasks" in args:
        value = args[args.index("--tasks") + 1:][:1]
        if not value or not re.fullmatch(r"[0-9]+", value[0]) or int(value[0]) < 1:
            print("--tasks ждёт число больше нуля", file=sys.stderr)
            return 2
        count = int(value[0])
    opts = {"cap": CAP, "stop_at": STOP_AT, "cap_usd": CAP_USD}
    if "--cap-usd" in args:
        value = args[args.index("--cap-usd") + 1:][:1]
        try:
            number = float(value[0]) if value else float("nan")
        except ValueError:
            number = float("nan")
        if not math.isfinite(number) or number <= 0:
            print("--cap-usd ждёт число долларов больше нуля", file=sys.stderr)
            return 2
        opts["cap_usd"] = number
    for name in ("cap", "stop-at"):
        if "--" + name in args:
            value = args[args.index("--" + name) + 1:][:1]
            try:
                number = float(value[0]) if value else float("nan")
            except ValueError:
                number = float("nan")
            if not math.isfinite(number):
                print(f"--{name} ждёт число", file=sys.stderr)
                return 2
            opts[name.replace("-", "_")] = number
    for flag, need in (("--task", "слова задачи"), ("--label", "метку")):
        if flag in args:
            value = args[args.index(flag) + 1:][:1]
            if not value or value[0].startswith("--"):
                print(f"{flag} ждёт {need}", file=sys.stderr)
                return 2
            opts[flag[2:]] = value[0] if flag == "--task" else re.sub(r"[^\w-]", "-", value[0])
    if "--plant" in args:
        opts["planted"] = True
    # ворота аудита — по умолчанию (решение владельца 18.12: принято только при аудите «чисто»);
    # --audit-gate принимается по-прежнему, --no-audit-gate — для проб: аудит после «принять», как до 18.12
    opts["audit_gate"] = "--no-audit-gate" not in args
    if "--install-hooks" in args:
        sh([sys.executable, os.path.join(HOME, "scripts", "install_hooks.py")], HOME)
    minutes = None
    if "--minutes" in args:
        value = args[args.index("--minutes") + 1:][:1]
        if not value or not re.fullmatch(r"[0-9]+(\.[0-9]+)?", value[0]) or float(value[0]) <= 0:
            print("--minutes ждёт число больше нуля", file=sys.stderr)
            return 2
        minutes = float(value[0])
    pushing = "--push" in args

    def done(log):  # итог и ветка — сразу после задачи: обрыв облака не уносит готовые
        pushed = push(log) if pushing and log.get("branch") else None
        for line in report_line(log, pushed):
            print(line, flush=True)

    if "task" in opts or count <= 1:
        logs = [night(**opts)]
        done(logs[0])
    else:
        opts.pop("label", None)
        logs = nights(count, minutes=minutes, done=done, **opts)
        if logs and "branch" not in logs[-1] and not logs[-1].get("id"):  # «следующая не начата» — без done
            done(logs[-1])
    done = [log for log in logs if log["verdict"] != "потолок" or log.get("id")]  # «следующая не начата» — не провал
    return 0 if all(log["verdict"] in ("принять", "очередь пуста") and not log.get("error") for log in done) else 1


if __name__ == "__main__":
    sys.exit(main())
