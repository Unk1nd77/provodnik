#!/usr/bin/env python3
"""Мини-мутатор: сколько мутантов одного файла ловят названные тесты — чтобы цифру из коммита можно было повторить.

Запуск:  python3 tools/measure_mutants.py <файл.py> <модуль_тестов> [<модуль_тестов> …]
                                          [--rev <коммит>] [--jobs N] [--timeout С] [--budget С] [--list] [--json]

Пример:  python3 tools/measure_mutants.py scripts/hooks/guard.py tests/test_hooks.py
         python3 tools/measure_mutants.py scripts/hooks/guard.py tests/test_hooks.py --rev a8606a2

Замены по AST (как в мини-мутаторе a8606a2): сравнения (== ↔ !=, < ↔ >=, > ↔ <=, in ↔ not in, is ↔ is not),
and ↔ or, «not x» → x, константы (True ↔ False, n → n+1, непустая строка → ""), вызов-оператор → pass,
continue → pass, return x → return None. Строки документации не трогаются.
Каждый мутант проверяется в своей копии репозитория (git archive <rev>, по умолчанию HEAD — сохранённое, а не
рабочая папка): «убит» — тесты упали или не уложились в --timeout. Перед мутантами — прогон без мутации:
если он красный, замер не идёт. --budget — предел на весь замер в секундах: мутанты идут в случайном
порядке (зерно 0, одинаковом от запуска к запуску), по истечении предела новые не начинаются, итог —
«не досчитан: проверено K из N» с долей убитых среди проверенных (оценка, а не полный счёт).
Рабочую папку не меняет, никуда не отправляет.
"""
import argparse
import ast
import concurrent.futures
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time

SWAP = {ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE,
        ast.LtE: ast.Gt, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def docstrings(tree):
    """id узлов-констант, которые служат строками документации."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def sites(tree):
    """Места мутаций по порядку обхода: (номер узла, вид, строка)."""
    skip, out = docstrings(tree), []
    for n, node in enumerate(ast.walk(tree)):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Compare):
            out += [(n, f"cmp{i}", line) for i, op in enumerate(node.ops) if type(op) in SWAP]
        elif isinstance(node, ast.BoolOp):
            out.append((n, "andor", line))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            out.append((n, "not", line))
        elif isinstance(node, ast.Constant) and id(node) not in skip:
            v = node.value
            if isinstance(v, bool) or (isinstance(v, int) and not isinstance(v, bool)) or (isinstance(v, str) and v):
                out.append((n, "const", line))
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            out.append((n, "call", line))
        elif isinstance(node, ast.Continue):
            out.append((n, "continue", line))
        elif isinstance(node, ast.Return) and node.value is not None and not (
                isinstance(node.value, ast.Constant) and node.value.value is None):
            out.append((n, "return", line))
    return out


class Mutate(ast.NodeTransformer):
    def __init__(self, target, kind):
        self.target, self.kind = target, kind

    def visit(self, node):
        if id(node) == self.target:
            return self.change(node)
        return self.generic_visit(node)

    def change(self, node):
        kind = self.kind
        if kind.startswith("cmp"):
            i = int(kind[3:])
            node.ops[i] = SWAP[type(node.ops[i])]()
        elif kind == "andor":
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        elif kind == "not":
            return node.operand
        elif kind == "const":
            v = node.value
            node.value = (not v) if isinstance(v, bool) else v + 1 if isinstance(v, int) else ""
        elif kind in ("call", "continue"):
            return ast.Pass()
        elif kind == "return":
            node.value = ast.Constant(None)
        return node


def mutant(source, site):
    """Текст файла с одной мутацией на месте site."""
    tree = ast.parse(source)
    node = list(ast.walk(tree))[site[0]]
    tree = Mutate(id(node), site[1]).visit(tree)
    return ast.unparse(ast.fix_missing_locations(tree)) + "\n"


def has_rev(rev, root=ROOT):
    """Есть ли в репозитории дерево ревизии rev. Два шага: полный несуществующий хеш rev-parse принимает на слово."""
    found = subprocess.run(["git", "-C", root, "rev-parse", "--verify", "--quiet", "--end-of-options", rev],
                           capture_output=True, text=True)
    return found.returncode == 0 and subprocess.run(
        ["git", "-C", root, "cat-file", "-e", found.stdout.strip() + "^{tree}"], capture_output=True).returncode == 0


def export(rev, into, root=ROOT):
    os.makedirs(into)
    archive = subprocess.run(["git", "-C", root, "archive", rev], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", into], input=archive, check=True)


def run_tests(copy, modules, timeout):
    """True — тесты зелёные. Без байткода (-B): мутанты одной копии часто совпадают по размеру и пишутся в ту же
    секунду, а .pyc сверяется только по размеру и секундам mtime — без -B второй мутант исполнял бы байткод первого."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        done = subprocess.run([sys.executable, "-B", "-m", "unittest", "-q", *modules], cwd=copy,
                              capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0


def measure(target, modules, rev="HEAD", jobs=4, timeout=120, work=None, root=ROOT, budget=None):
    """{"мутантов", "проверено", "убито", "выжили": [(строка, вид)], "досчитан"} для файла target (путь от корня).
    budget — секунды на весь замер; не хватило — проверена случайная часть мутантов (зерно 0)."""
    modules = [m[:-3].replace("/", ".") if m.endswith(".py") else m for m in modules]
    own = work is None
    work = work or tempfile.mkdtemp(prefix="mutants-")
    try:
        base = os.path.join(work, "base")
        export(rev, base, root)
        with open(os.path.join(base, target)) as handle:
            source = handle.read()
        if not run_tests(base, modules, timeout):
            raise SystemExit(f"тесты красные без мутации ({rev}) — замер не идёт")
        found = sites(ast.parse(source))
        order = list(found)
        if budget is not None:
            random.Random(0).shuffle(order)
        deadline = None if budget is None else time.monotonic() + budget
        copies = []
        for k in range(max(1, min(jobs, len(found)))):
            copy = os.path.join(work, f"copy{k}")
            shutil.copytree(base, copy)
            copies.append(copy)
        free = list(copies)

        def one(site):
            if deadline is not None and time.monotonic() >= deadline:
                return site, None  # не проверен: предел времени
            copy = free.pop()
            try:
                with open(os.path.join(copy, target), "w") as handle:
                    handle.write(mutant(source, site))
                return site, not run_tests(copy, modules, timeout)
            finally:
                with open(os.path.join(copy, target), "w") as handle:
                    handle.write(source)
                free.append(copy)

        with concurrent.futures.ThreadPoolExecutor(len(copies)) as pool:
            results = [r for r in pool.map(one, order) if r[1] is not None]
        survived = sorted((s[2], s[1]) for s, killed in results if not killed)
        return {"файл": target, "ревизия": rev, "мутантов": len(found), "проверено": len(results),
                "убито": len(results) - len(survived), "выжили": survived, "досчитан": len(results) == len(found)}
    finally:
        if own:
            shutil.rmtree(work, ignore_errors=True)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or {"-h", "--help"} & set(argv):
        print(__doc__)
        return 0 if argv else 1
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("target")
    parser.add_argument("modules", nargs="+")
    parser.add_argument("--rev", default="HEAD")
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    parser.add_argument("--timeout", type=float, default=120)
    parser.add_argument("--budget", type=float)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if not has_rev(args.rev):
        print(f"ревизии {args.rev} нет", file=sys.stderr)
        return 2
    result = measure(args.target, args.modules, args.rev, args.jobs, args.timeout, budget=args.budget)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
        return 0
    share = 100 * result["убито"] / result["проверено"] if result["проверено"] else 0
    print(f"{result['файл']} @ {result['ревизия']}: мутантов {result['мутантов']}"
          + ("" if result["досчитан"] else f", не досчитан: проверено {result['проверено']}")
          + f", убито {result['убито']} ({share:.0f} %), выжило {len(result['выжили'])}")
    if args.list:
        for line, kind in result["выжили"]:
            print(f"  строка {line}: {kind}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
