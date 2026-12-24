"""Общее у прогонщиков задач: ночей (tools/night.py) и замера брака В1 (tools/v1.py).

Веха В6 «вынести повторившееся»: сюда вынесено то, что было записано дважды (docs/runs/v6-shared-code.md).
Функции не читают глобальные переменные night или v1: корень репозитория, окружение и способ запуска команд
передаются явно. Поэтому подмены в тестах (`mock.patch.object(night, "sh")`) по-прежнему работают:
night.py и v1.py вызывают отсюда через свои обёртки.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys

TESTS = "python3 -W error::ResourceWarning -m unittest discover -s tests"

ROUTE = """# {title}

Режим: **Задача**.

**Масштаб:** один человек, {scale}.
{budget}
**Хорошо, когда:** {words}

| № | Шаг | Кто | Проверка | Статус |
|---|---|---|---|---|
| 1 | {words} | строитель | аудит+приёмка | в работе |

{how}
"""
HOW = "Как запускать: скрипты — `python3 scripts/<имя>.py`, тесты — `{tests}`."


def sh(args, cwd, timeout=3600, env=None):
    # stdin закрыт: внешний вызов (git, тесты, хук), ждущий ввода, не повиснет на открытом вводе того, кто запустил.
    # Своя группа процессов: на таймауте гибнут и дети (bash -c → python3 …), иначе они держат вывод открытым
    # и ожидание длится дальше предела (merge-check 16.12).
    with subprocess.Popen(args, cwd=cwd, env=env or os.environ, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          stdin=subprocess.DEVNULL, text=True, start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def money(text):
    """Расход вызова holdout.py по строке «Стоило $X.» его вывода; нет строки — 0."""
    found = re.search(r"Стоило \$(\d+(?:\.\d+)?)", text or "")
    return float(found.group(1)) if found else 0.0


def route(title, scale, words, budget="", how=""):
    """ROUTE.md рабочей копии: одна задача, один шаг «аудит+приёмка». how — своя строка «как проверять»
    (фабрика из устава: у неё не тесты Проводника, а проверка из night.check)."""
    return ROUTE.format(title=title, scale=scale, words=words, how=how or HOW.format(tests=TESTS),
                        budget=f"\n**Бюджет:** {budget}\n" if budget else "")


# ночь 2026-12-19-26: строитель скопировал репозиторий в папку работы (m/) и не убрал — сторож насчитал
# 175322 строки и остановил прогон. Новое в папке работы — это правка, поэтому место копиям названо в задании.
SCRATCH = ("Временные копии и клоны репозитория (для прогона тестов, сравнения, опытов) делай только во временной "
           "папке вне папки работы (`mktemp -d`) и убирай за собой: всё новое в папке работы считается твоей "
           "правкой и идёт в проверку. ")


def builder_prompt(wt, words, returned="", change="правку", test="тест на неё", keep_out="ROUTE.md и route/"):
    text = (f"Ты строитель в репозитории Проводника, папка {wt}. Задача владельца: «{words}».\n"
            f"Сделай {change} и {test} (новый тест; существующие тесты не меняй). "
            f"Прогони весь набор: `{TESTS}` — он должен быть зелёным. Закоммить одним коммитом: "
            "`git add <файлы>`, сообщение по-русски — первая строка что изменилось, пустая строка, тело: зачем "
            f"и как проверено. {SCRATCH}{keep_out} не трогай и не коммить. Не пушь.")
    if returned:
        text += "\n\nПриёмка вернула работу. Что не так, как видит человек:\n" + returned + "\nИсправь и закоммить."
    return text


def factory_prompt(wt, words, brief, check="", returned="", keep_out="ROUTE.md и route/"):
    """Задание строителю фабрики из устава (--factory): brief — текст файла агента, check — проверка из
    night.check. Про тесты Проводника здесь ни слова: у фабрики своя работа и своя проверка."""
    text = (f"{brief.strip()}\n\nПапка работы: {wt}. Задача владельца: «{words}».\n"
            + (f"Проверка, которая должна пройти: `{check}`.\n" if check else "")
            + "Закоммить одним коммитом: `git add <файлы>`, сообщение по-русски — первая строка что изменилось, "
            f"пустая строка, тело: зачем и как проверено. {SCRATCH}{keep_out} не трогай и не коммить. Не пушь.")
    if returned:
        text += "\n\nПриёмка вернула работу. Что не так, как видит человек:\n" + returned + "\nИсправь и закоммить."
    return text


def brief_of(path):
    """Текст файла агента без шапки «--- … ---»; файла нет — пусто."""
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except OSError:
        return ""
    return re.sub(r"\A---\n.*?\n---\n?", "", text, flags=re.S).strip()


def prepare(root, wt, branch, base, route_text, words_line, run=sh, strict=True):
    """Рабочая копия с веткой, ROUTE.md и route/words.md. strict — несозданная копия останавливает прогон.

    У проекта может быть свой ROUTE.md в git (videogen-tg): в рабочей копии он заменяется маршрутом одной задачи,
    как всегда, но помечается skip-worktree — замена не видна в diff, не идёт в сигналы, аудит и коммит. Настоящий
    маршрут проекта остаётся в его основной папке."""
    if not os.path.exists(wt):
        made = run(["git", "worktree", "add", "-q", "-b", branch, wt, base], root)
        if strict and made.returncode:
            raise RuntimeError("worktree: " + made.stderr.strip()[-300:])
        if os.path.exists(os.path.join(wt, "ROUTE.md")):  # в свежей копии файл есть, только если он в git проекта
            run(["git", "update-index", "--skip-worktree", "ROUTE.md"], wt)
    with open(os.path.join(wt, "ROUTE.md"), "w") as handle:
        handle.write(route_text)
    os.makedirs(os.path.join(wt, "route"), exist_ok=True)
    with open(os.path.join(wt, "route", "words.md"), "w") as handle:
        handle.write(words_line)
    return wt


def holdout(root, wt, *args, run=sh):
    return run([sys.executable, os.path.join(root, "scripts", "holdout.py"), *args], wt)


def scenarios(root, wt, run=sh):
    """Сценарист: holdout.py write по словам владельца."""
    return holdout(root, wt, "write", wt, "--words", "route/words.md", run=run)


def report_order(name):
    """Порядок отчётов приёмки: holdout.py пишет «<ГГГГ-ММ-ДД-ЧЧММ>.md», вторая в ту же минуту — «…-2.md».
    По строке «-2.md» шло бы раньше «.md» (дефис меньше точки), и бралась бы не последняя приёмка."""
    found = re.fullmatch(r"(\d{4}-\d{2}-\d{2}-\d{4})(?:-(\d+))?\.md", name)
    return (found.group(1), int(found.group(2) or 1)) if found else (name[:-len(".md")], 0)


def clear_reports(wt):
    """Перед приёмкой прежние отчёты уходят в route/acceptance-prev/: иначе строитель мог положить в
    route/acceptance/ свой файл с поздним именем, и его «Пройдено» попало бы в журнал (угрозы 14.12, п. 12)."""
    folder = os.path.join(wt, "route", "acceptance")
    if not os.path.isdir(folder):
        return
    keep = os.path.join(wt, "route", "acceptance-prev")
    os.makedirs(keep, exist_ok=True)
    for name in os.listdir(folder):
        target, n = os.path.join(keep, name), 1
        while os.path.exists(target):
            n += 1
            target = os.path.join(keep, f"{n}-{name}")
        shutil.move(os.path.join(folder, name), target)


SECRET = re.compile(r"(sk-ant-[\w-]{8,}|sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}"
                    r"|AKIA[0-9A-Z]{16}|AIza[\w-]{35}|glpat-[\w-]{20}|xox[abprs]-[\w-]{10,}|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,})")
SECRET_VAR = re.compile(r"(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE)[A-Z0-9_]*)"
                        r"(['\"]?\s*[:=]\s*['\"]?)((?:(?:Bearer|Basic|Token|Digest|Negotiate|NTLM)[ \t]+[^\s'\",}]+|[^\s'\",}]{4,}))")
URL_PASSWORD = re.compile(r"(\b[A-Za-z][A-Za-z0-9+.-]*://[^\s:/@]*:)[^\s/]+(?=@)")  # имя может быть пустым; пароль — до последнего @


def scrub(text):
    """Вычистить из текста секреты до записи в публичный журнал: токены по виду, значения переменных
    с KEY/TOKEN/SECRET/PASSWORD в имени («ANTHROPIC_API_KEY=…», "'token': '…'») и пароль в адресе
    («https://имя:пароль@хост/…»). Имя остаётся, значение — нет."""
    text = SECRET.sub("[вычищено]", text or "")
    text = URL_PASSWORD.sub(lambda m: m.group(1) + "[вычищено]", text)
    return SECRET_VAR.sub(lambda m: m.group(1) + m.group(2) + "[вычищено]", text)


def accept(root, wt, run=sh):
    """Приёмщик: (вывод последнего вызова, последний отчёт или None — отчёта нет, расход $)."""
    clear_reports(wt)
    cost = 0.0
    for _ in range(2):  # приёмщик иногда не отделяет часть для строителя — один повтор
        out = holdout(root, wt, "accept", wt, "--step", "1", run=run)
        cost += money(out.stdout)
        if "не отделил" not in out.stdout:
            break
    folder = os.path.join(wt, "route", "acceptance")
    names = sorted((f for f in os.listdir(folder) if f.endswith(".md")), key=report_order) if os.path.isdir(folder) else []
    report = None
    if names:
        with open(os.path.join(folder, names[-1])) as handle:
            report = handle.read()
    return out, report, cost


AUDIT_TOOLS = "Read,Grep,Glob,Bash(git:*),Bash(python3:*)"
ROLE_VAR = "PROVODNIK_" + "ROLE"  # имя переменной роли; хуки молчат в роли, ответ читает программа


def role_env(role, env=None):
    return dict(env if env is not None else os.environ, **{ROLE_VAR: role})


def audit_prompt(wt, base, brief="", check=""):
    """Теневой аудитор: другая модель, вердикта приёмки не знает, файлы не правит. brief и check — задание
    аудитору и проверка из устава фабрики (--factory): что считать браком, решает устав, а не этот текст."""
    if brief:
        return (f"{brief.strip()}\n\nТы теневой аудитор. В папке {wt} строитель сделал задачу; изменения — "
                f"`git -C {wt} diff {base}` (вместе с незакоммиченными); слова задачи — `route/words.md`. "
                "Вердикта приёмки ты не знаешь. "
                + (f"Можно запускать проверку `{check}`. " if check else "")
                + "Файлы не правь. Перечисли находки с файлом и строкой. "
                "Последней строкой напиши ровно «ИТОГ: брак» или «ИТОГ: чисто». Если после этого тебя вернут ещё на "
                "ход, повтори перечень находок и строку «ИТОГ».")
    return (f"Ты теневой аудитор. В папке {wt} строитель сделал задачу; изменения — `git -C {wt} diff {base}` "
            "(вместе с незакоммиченными). Вердикта приёмки ты не знаешь. Найди брак: неверная логика или граница, "
            "сломанное старое поведение, тест, который ничего не проверяет, проглоченная ошибка. Можно запускать "
            f"скрипты и тесты (`{TESTS}`). Файлы не правь. Перечисли находки с файлом и строкой. "
            "Последней строкой напиши ровно «ИТОГ: брак» или «ИТОГ: чисто». Если после этого тебя вернут ещё на ход, "
            "повтори перечень находок и строку «ИТОГ».")


def audit_verdict(text):
    """«брак», «чисто» или «не ответил» — по последней строке «ИТОГ: …»."""
    found = re.search(r"ИТОГ:\s*(брак|чисто)\s*$", (text or "").strip())
    return found.group(1) if found else "не ответил"


def audit_answer(stream):
    """Ответ аудитора из вывода `claude -p --output-format stream-json`: (вердикт, текст, расход $).

    Текст — все сообщения аудитора подряд, а не только последнее: в В1 хук конца хода возвращал аудитора ещё на
    ход, последним сообщением был ответ хуку, и разбор пропадал (9 из 15 аудитов, docs/runs/v1-shortfall.md).
    Вердикт — последний «ИТОГ» среди сообщений. Вывод одним JSON (--output-format json) тоже читается."""
    texts, cost, result = [], 0.0, None
    for line in (stream or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if row.get("type") == "assistant":
            content = (row.get("message") or {}).get("content") or []
            texts += [c.get("text") or "" for c in content if isinstance(c, dict) and c.get("type") == "text"]
        elif row.get("type") == "result" or "total_cost_usd" in row:
            cost, result = float(row.get("total_cost_usd") or 0), str(row.get("result") or "")
    texts = [t for t in texts if t.strip()] or ([result] if result else [])
    verdicts = [v for v in map(audit_verdict, texts) if v != "не ответил"]
    return (verdicts[-1] if verdicts else "не ответил"), "\n\n".join(texts), cost


def alarms(home, wt, base, run=sh):
    """Тревожные сигналы В2 (scripts/alarms.py --json) по работе от base; не прочитались — None и вывод."""
    out = run([sys.executable, os.path.join(home, "scripts", "alarms.py"), wt, "--base", base, "--json"], wt)
    try:
        return json.loads(out.stdout or "[]"), out.stdout
    except ValueError:
        return None, out.stdout
