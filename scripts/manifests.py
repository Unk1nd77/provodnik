"""Чтение списков зависимостей: package.json, pyproject.toml, requirements*.txt, Cargo.toml.

Один источник для проверки свежести, ворот и проверялки. Ничего не пишет и не
ходит в сеть. Непонятный файл — пустой список, а не ошибка.
"""
import json
import os
import re
import tomllib

NAMES = ("package.json", "pyproject.toml", "Cargo.toml")
SKIP_DIRS = {"node_modules", ".git", ".venv", "venv", "dist", "build", "target", ".next",
             "__pycache__", ".wrangler", ".astro"}


def is_manifest(path):
    base = os.path.basename(path)
    return base in NAMES or bool(re.fullmatch(r"requirements[\w.-]*\.txt", base))


def norm(eco, name):
    name = name.strip()
    return re.sub(r"[-_.]+", "-", name).lower() if eco == "pypi" else name


def _floor(spec):
    """Нижняя объявленная версия из записи вида >=1.2, ^1.2.3, ==1.2, "1.2"."""
    match = re.search(r"(\d+(?:\.\d+){0,3})", spec or "")
    return match.group(1) if match else ""


def _py(requirement):
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*([^;#]*)", requirement)
    if not match:
        return None
    return {"eco": "pypi", "name": norm("pypi", match.group(1)), "version": _floor(match.group(2))}


def parse(path, text):
    """Зависимости, объявленные в тексте манифеста."""
    base, found = os.path.basename(path), []
    try:
        if base == "package.json":
            data = json.loads(text)
            for block in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
                for name, spec in (data.get(block) or {}).items():
                    if isinstance(spec, str) and not spec.startswith(("file:", "link:", "workspace:", "git", "http")):
                        if spec.startswith("npm:"):  # алиас «имя": "npm:настоящий@версия"» ставит настоящий пакет
                            real = spec[4:]
                            at = real.rfind("@")
                            name, spec = (real[:at], real[at + 1:]) if at > 0 else (real, "")
                        found.append({"eco": "npm", "name": name, "version": _floor(spec)})
        elif base == "pyproject.toml":
            data = tomllib.loads(text)
            project = data.get("project") or {}
            lists = [project.get("dependencies") or []]
            lists += list((project.get("optional-dependencies") or {}).values())
            lists += list((data.get("dependency-groups") or {}).values())
            for items in lists:
                found += [d for d in (_py(i) for i in items if isinstance(i, str)) if d]
            poetry = ((data.get("tool") or {}).get("poetry") or {}).get("dependencies") or {}
            for name, spec in poetry.items():
                if name.lower() != "python":
                    found.append({"eco": "pypi", "name": norm("pypi", name),
                                  "version": _floor(spec if isinstance(spec, str) else "")})
        elif base == "Cargo.toml":
            data = tomllib.loads(text)
            for block in ("dependencies", "dev-dependencies", "build-dependencies"):
                for name, spec in (data.get(block) or {}).items():
                    version = spec if isinstance(spec, str) else (spec or {}).get("version", "")
                    found.append({"eco": "cargo", "name": name, "version": _floor(version)})
        else:
            for line in text.splitlines():
                line = line.split("#")[0].strip()
                if line and not line.startswith(("-", "git+", "http")):
                    dep = _py(line)
                    if dep:
                        found.append(dep)
    except (ValueError, TypeError, AttributeError):
        return []
    return found


def project_files(project):
    for folder, dirs, files in os.walk(project):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if folder[len(project):].count(os.sep) > 3:
            dirs[:] = []
        for name in files:
            if is_manifest(name):
                yield os.path.join(folder, name)


def project_deps(project):
    """Все зависимости проекта без повторов, с именем файла, где объявлены."""
    seen, found = set(), []
    for path in sorted(project_files(project)):
        try:
            with open(path, errors="ignore") as handle:
                text = handle.read()
        except OSError:
            continue
        for dep in parse(path, text):
            key = (dep["eco"], dep["name"])
            if key not in seen:
                seen.add(key)
                found.append({**dep, "file": os.path.relpath(path, project)})
    return found


INSTALL = re.compile(
    r"(?:^|[;&|]\s*|\bsudo\s+)(?:python[\d.]*\s+-m\s+)?(?:(npm|pnpm|yarn|bun)\s+(?:install|i|add)|(pip3?|uv\s+pip)\s+install"
    r"|(uv|poetry|pdm)\s+add|(cargo)\s+add)\b([^;&|\n]*)")


def from_command(command):
    """Пакеты, которые ставит команда оболочки (npm install x, uv add y, cargo add z)."""
    found = []
    for match in INSTALL.finditer(command or ""):
        eco = "npm" if match.group(1) else ("cargo" if match.group(4) else "pypi")
        # перенаправления (2>&1, > log.txt, < in) — не пакеты; «>=» в кавычках — версия, а не перенаправление
        words, target = [], False
        for token in re.findall(r"'[^']*'|\"[^\"]*\"|[^\s'\"]+", match.group(5)):
            redirect = re.fullmatch(r"\d*(?:>>?|<)&?(\S*)", token)
            if target or redirect:
                target = bool(redirect) and not redirect.group(1)  # «>» отдельно — следующее слово файл
                continue
            words.append(token)
        skip = False
        for word in words:
            if skip:
                skip = False
                continue
            if word.startswith("-"):
                skip = word in ("-r", "--requirement", "-c", "--group", "--extra", "-e",
                                "--index-url", "--features", "-F", "--prefix", "--python",
                                "--optional", "--package", "--index", "--marker", "-m", "--script",
                                "--directory", "--project", "--branch", "--tag", "--rev")
                continue
            if word.startswith((".", "/", "git+", "http")) or "/" in word and eco != "npm":
                continue
            word = word.strip("\"'")
            if eco == "npm":
                name = re.match(r"(@[\w.-]+/[\w.-]+|[\w.-]+)", word)
                rest = word[len(name.group(1)):] if name else ""
                version = _floor(rest)
            else:
                name = re.match(r"([A-Za-z0-9][\w.-]*)", word)
                version = _floor(word[len(name.group(1)):] if name else "")
            if name:
                found.append({"eco": eco, "name": norm(eco, name.group(1)), "version": version})
    return found
