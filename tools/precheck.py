#!/usr/bin/env python3
"""Проверка перед push: шаги CI на коммите, а не на рабочей папке, которую делят несколько сессий.

  python3 tools/precheck.py [--rev <коммит>] [--only copy|clone]

Две проверки параллельно, обе от одного коммита (по умолчанию HEAD), незакоммиченное в них не попадает:
  - копия — `git worktree add --detach` во временной папке: видит все ветки репозитория, как локальная работа;
  - клон — `git clone --depth 1 --single-branch` из этой копии: без веток night/* и без истории, как
    неглубокий клон CI. Тест, который читает живые ветки, журнал или историю, здесь падает или ведёт себя иначе.
Шаги — `run:` задания `check` из .github/workflows/check.yml (тот же список, что у CI), каждый через bash в корне
копии. Копии убираются всегда. Печатает упавший шаг с хвостом вывода и одну строку итога.
Код выхода: 0 — всё прошло, 1 — шаг упал, 2 — проверку не собрать (нет коммита, копия не создалась, нет шагов).
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(".github", "workflows", "check.yml")
TIMEOUT = 1800


def git(args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=300)


def ci_steps(text):
    """[(имя, команда)] из задания `check` workflow: пары `- name:` / `run:` одной строкой, до следующего задания."""
    job = re.search(r"(?ms)^  check:\n(.*?)(?=^  \S|\Z)", text)
    if not job:
        return []
    return [(name.strip(), run.strip())
            for name, run in re.findall(r"(?m)^\s*- name:\s*(.+)\n\s*run:\s*(\S.*)$", job.group(1))]


def run_steps(steps, cwd):
    """(прошли все, [(имя, прошёл, хвост)]) — до первого упавшего шага."""
    out = []
    for name, command in steps:
        try:
            done = subprocess.run(["bash", "-c", command], cwd=cwd, capture_output=True, text=True,
                                  timeout=TIMEOUT)
            ok, tail = done.returncode == 0, (done.stdout + done.stderr).strip().splitlines()[-15:]
        except subprocess.TimeoutExpired:
            ok, tail = False, [f"не уложился в {TIMEOUT} с"]
        out.append((name, ok, "\n".join(tail) if not ok else ""))
        if not ok:
            return False, out
    return True, out


def precheck(root=ROOT, rev="HEAD", only=None):
    """{'rev', 'copy', 'clone'} — у проверки (прошли все, шаги) или строка ошибки сборки; None — не запускалась."""
    sha = git(["rev-parse", "--verify", "-q", rev + "^{commit}"], root).stdout.strip()
    if not sha:
        return {"rev": rev, "error": f"нет коммита {rev}"}
    base = tempfile.mkdtemp(prefix="precheck-")
    copy, clone = os.path.join(base, "copy"), os.path.join(base, "clone")
    result = {"rev": sha, "copy": None, "clone": None}
    try:
        made = git(["worktree", "add", "-q", "--detach", copy, sha], root)
        if made.returncode:
            return dict(result, error="копия: " + made.stderr.strip()[-200:])
        try:
            with open(os.path.join(copy, WORKFLOW), encoding="utf-8") as handle:
                steps = ci_steps(handle.read())
        except OSError:
            steps = []
        if not steps:
            return dict(result, error=f"в {WORKFLOW} нет шагов задания check")
        result["steps"], jobs = len(steps), []
        if only in (None, "clone"):
            cloned = git(["clone", "-q", "--no-local", "--depth", "1", "--single-branch", "file://" + copy, clone],
                         base)
            if cloned.returncode:
                return dict(result, error="клон: " + cloned.stderr.strip()[-200:])
            jobs.append(("clone", clone))
        if only in (None, "copy"):
            jobs.append(("copy", copy))

        def work(key, folder):
            result[key] = run_steps(steps, folder)
        threads = [threading.Thread(target=work, args=job) for job in jobs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        return result
    finally:
        git(["worktree", "remove", "--force", copy], root)
        shutil.rmtree(base, ignore_errors=True)
        git(["worktree", "prune"], root)


def say(result):
    """Строки отчёта: упавшие шаги с хвостом и последняя — итог одной строкой."""
    if result.get("error"):
        return [f"precheck {result['rev'][:7]}: не собрать — {result['error']}"]
    lines, parts = [], []
    for key, label in (("copy", "копия"), ("clone", "клон без веток")):
        if result.get(key) is None:
            continue
        ok, steps = result[key]
        passed = sum(1 for _, good, _ in steps if good)
        parts.append(f"{label} {passed} из {result['steps']}")
        for name, good, tail in steps:
            if not good:
                lines += [f"— {label}: упал шаг «{name}»", tail]
    good = all(result[k][0] for k in ("copy", "clone") if result.get(k) is not None)
    lines.append(f"precheck {result['rev'][:7]}: {', '.join(parts)} — " + ("можно пушить" if good else "НЕ пушить"))
    return lines


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if {"-h", "--help"} & set(args):
        print(__doc__)
        return 0
    rev, only = "HEAD", None
    while args:
        key = args.pop(0)
        if key not in ("--rev", "--only") or not args:
            print(f"Не сделано: {'ключ ' + key + ' ждёт значение' if key in ('--rev', '--only') else 'непонятный ключ ' + key}")
            return 2
        value = args.pop(0)
        if key == "--only" and value not in ("copy", "clone"):
            print("Не сделано: --only copy или --only clone")
            return 2
        rev, only = (value, only) if key == "--rev" else (rev, value)
    result = precheck(ROOT, rev, only)
    print("\n".join(say(result)))
    if result.get("error"):
        return 2
    return 0 if all(result[k][0] for k in ("copy", "clone") if result.get(k) is not None) else 1


if __name__ == "__main__":
    sys.exit(main())
