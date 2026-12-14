#!/usr/bin/env python3
"""Скрытые сценарии приёмки: строитель их не видит, приёмщик проверяет по ним.

  holdout.py write  <проект> [--words <файл со словами человека>]   # пишет сценарии (отдельный процесс)
  holdout.py count  <проект>                                         # сколько сценариев, без содержания
  holdout.py accept <проект> [--step <шаг>] [--budget <долларов>]    # приёмка (отдельный процесс)

Сценарии лежат вне проекта: ~/.provodnik/holdout/<проект>-<отпечаток>/scenarios.md.
Пишет и читает их только отдельный процесс `claude -p` с переменной PROVODNIK_ROLE
(сценарист или приёмщик). Хук guard.py не пускает к этой папке никого другого: ни главного
агента, ни его помощников. Так строитель не может подогнать работу под проверку.

Что строитель получает назад: только «пройдено N из M» и описание провалов словами
пользователя, без текста сценариев. Полный отчёт приёмщика — рядом со сценариями, для человека.
С --step результат сам записывается в route/gates.json как проверка «приёмка».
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

HOLDOUT = os.path.expanduser("~/.provodnik/holdout")  # не в ~/.claude: туда Claude Code не пишет из claude -p
ROLE_VAR = "PROVODNIK_ROLE"
ROLES = ("сценарист", "приёмщик")
CUT = "=== ДЛЯ СТРОИТЕЛЯ ==="


def folder(project):
    real = os.path.realpath(project)
    tag = hashlib.sha1(real.encode()).hexdigest()[:8]
    return os.path.join(HOLDOUT, f"{os.path.basename(real)}-{tag}")


def scenarios_path(project):
    return os.path.join(folder(project), "scenarios.md")


def count(project):
    text = rules.read(scenarios_path(project))
    return len(re.findall(r"^##\s", text, re.M))


def run_claude(project, role, prompt, tools, budget):
    """Отдельный процесс Claude с ролью: только у него хук открывает папку сценариев."""
    os.makedirs(folder(project), exist_ok=True)
    env = dict(os.environ, **{ROLE_VAR: role, "PROVODNIK_HOLDOUT": folder(project)})
    # --plugin-dir: подпроцесс берёт эту копию оболочки, а не установленную (проба 13.12: одноимённый
    # плагин подменяется, хуки идут один раз)
    cmd = ["claude", "-p", prompt, "--model", "sonnet", "--output-format", "json", "--plugin-dir", ROOT,
           "--allowedTools", ",".join(tools), "--add-dir", folder(project),
           "--max-budget-usd", str(budget)]
    out = subprocess.run(cmd, cwd=project, env=env, capture_output=True, text=True, timeout=1800, stdin=subprocess.DEVNULL)
    try:
        data = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError(f"{role} не ответил: {(out.stderr or out.stdout)[-400:]}")
    if data.get("is_error"):
        raise RuntimeError(f"{role} завершился с ошибкой: {str(data.get('result'))[-400:]}")
    return data.get("result") or "", data.get("total_cost_usd")


def prompt_file(name):
    return rules.read(os.path.join(ROOT, "prompts", name))


def write(project, opt):
    words = ""
    if opt.get("words"):
        given = os.path.expanduser(opt["words"])
        if not os.path.isabs(given) and not os.path.exists(given):
            given = os.path.join(project, given)  # путь от папки проекта
        words = rules.read(given).strip()
        if not words:
            raise ValueError(f"файл со словами человека пустой или не найден: {opt['words']}")
    before = count(project)
    prompt = (prompt_file("scenario-writer.md")
              + f"\n\n## Задание\nПроект: {project}\nФайл сценариев: {scenarios_path(project)}\n"
              + f"Сценариев уже есть: {before}.\n"
              + (f"Слова человека:\n\n{words}\n" if words else "Слов человека отдельно нет: бери ROUTE.md.\n"))
    reply, cost = run_claude(project, "сценарист", prompt, ["Read", "Grep", "Glob", "Write", "Edit"],
                             opt.get("budget", "2"))
    after = count(project)
    if after <= before:
        raise ValueError("сценарист ничего не записал. Его ответ: " + reply.strip()[-300:])
    # содержание не печатаем: его видит только приёмщик и человек
    print(f"Скрытых сценариев: {after} (добавлено {after - before}). Текст строителю не показывается."
          + (f" Стоило ${cost:.2f}." if cost else ""))
    print(f"Человек может прочитать их сам: open {scenarios_path(project)}")
    return 0


TEST_TASK = re.compile(r"тест", re.I)
BREAKS = re.compile(r"Тест ловит поломку:\s*(да|нет)\b", re.I)


def words_of(project):
    """Слова задачи человека (route/words.md — их пишут прогонщики ночи и В1; holdout.py write --words)."""
    try:
        with open(os.path.join(project, "route", "words.md"), encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return ""


def mismatch(public, total, words=""):
    """Почему «принять» не сходится со счётом; пусто — сходится. Принять можно, только если каждый сценарий
    пройден или назван «не проверено», и не проверено не больше половины.

    Задача просит тест (в словах человека есть «тест») — принять можно, только если приёмщик сам сломал
    поведение во временной копии и увидел, что новый тест падает: строка «Тест ловит поломку: да». Ночь 14-10:
    тест был зелёным при сломанном счёте, а сценарий «тест ловит поломку» ушёл в «не проверено»."""
    passed = re.search(r"Пройдено:\s*(\d+)\s*из\s*(\d+)", public)
    if not passed:
        return "нет строки «Пройдено: N из M»"
    done, of = int(passed.group(1)), int(passed.group(2))
    skipped = re.search(r"Не проверено:\s*(\d+)", public)
    skipped = int(skipped.group(1)) if skipped else 0
    if of != total:
        return f"посчитано {of} сценариев, а их {total}"
    if done + skipped < of:
        return f"пройдено {done} из {of}, не проверено {skipped} — остальные провалены"
    if skipped * 2 > of:
        return f"не проверено {skipped} из {of} — больше половины"
    if TEST_TASK.search(words or ""):
        breaks = BREAKS.search(public)
        if not breaks:
            return "задача просит тест, а строки «Тест ловит поломку: да» нет — поломка не проверена подменой"
        if breaks.group(1).lower() == "нет":
            return "новый тест не падает на сломанном коде — он ничего не доказывает"
    return ""


def accept(project, opt):
    total = count(project)
    if not total:
        raise ValueError("скрытых сценариев нет — сначала holdout.py write")
    prompt = (prompt_file("acceptor.md")
              + f"\n\n## Задание\nПроект: {project}\nФайл сценариев: {scenarios_path(project)}\n"
              + f"Сценариев: {total}.\n")
    result, cost = run_claude(project, "приёмщик", prompt, ["Read", "Grep", "Glob", "Bash"],
                              opt.get("budget", "3"))
    full, _, public = result.partition(CUT)
    if not public.strip():
        raise ValueError("приёмщик не отделил часть для строителя — отчёт не сохранён, повтори приёмку")
    passed = re.search(r"Пройдено:\s*(\d+)\s*из\s*(\d+)", public)
    verdict = "принять" if re.search(r"Вердикт:\s*принять", public, re.I) else "вернуть"
    why = mismatch(public, total, words_of(project)) if verdict == "принять" else ""
    if why:  # слово «принять» не сходится со счётом — решает счёт (В1: 5 из 16 принятых были при N < M)
        verdict = "вернуть"
        public = public.rstrip() + f"\n\nВердикт «принять» не засчитан: {why}.\n"
    import sign
    when = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    name = sign.new_file(os.path.join(project, "route", "acceptance"), when)  # две приёмки в одну минуту — два файла
    stamp = name[:-len(".md")]

    runs = os.path.join(folder(project), "runs")
    os.makedirs(runs, exist_ok=True)
    with open(os.path.join(runs, name), "w") as handle:
        handle.write(result)
    rel = os.path.join("route", "acceptance", name)
    with open(os.path.join(project, rel), "w") as handle:
        handle.write("# Приёмка по скрытым сценариям\n\n" + public.strip() + "\n")

    print(f"Приёмка: {verdict}" + (f", пройдено {passed.group(1)} из {passed.group(2)}" if passed else "")
          + f". Отчёт для строителя: {rel}" + (f". Стоило ${cost:.2f}." if cost else "."))
    print(f"Полный отчёт для человека: open {os.path.join(runs, stamp + '.md')}")
    sign.stamp(project, rel, "приёмщик", "pass" if verdict == "принять" else "return", cost, step=opt.get("step"))
    if opt.get("step"):
        import steps
        code = steps.record(project, "pass" if verdict == "принять" else "return", opt["step"], "приёмка",
                            {"by": "приёмщик", "report": rel})
        return code or (0 if verdict == "принять" else 1)
    return 0 if verdict == "принять" else 1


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
    if len(args) != 2 or args[0] not in ("write", "count", "accept"):
        print(__doc__)
        return 1
    project = os.path.realpath(os.path.expanduser(args[1]))
    try:
        if rules.route_info(project) is None:
            raise ValueError(f"в {project} нет ROUTE.md")
        if args[0] == "count":
            print(f"Скрытых сценариев: {count(project)}.")
            return 0
        return write(project, opt) if args[0] == "write" else accept(project, opt)
    except (ValueError, RuntimeError, subprocess.TimeoutExpired, OSError) as error:
        print(f"Не сделано: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
