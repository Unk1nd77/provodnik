"""Списки зависимостей manifests.py: манифесты и команды установки.

Правило 7: формат манифестов закреплён на настоящих файлах из открытых проектов (tests/data/manifests,
суффикс .sample — чтобы сама оболочка не считала их своими манифестами):
package.json и Cargo.toml — Langfuse (MIT), pyproject.toml — openai-whisper (MIT),
requirements.txt — ESP8266_RTOS_SDK (Apache-2.0). Ожидаемое выписано из файлов глазами, а не формулой.
"""
import builtins
import contextlib
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "manifests")
sys.path.insert(0, SCRIPTS)
import manifests  # noqa: E402


@contextlib.contextmanager
def unreadable(*paths):
    """Файл, который нельзя прочитать. Не chmod 0: root (облако, контейнеры) читает и такие — тест зависел
    бы от того, кто его запускает (правило 9; найдено облачным пилотом В1)."""
    real, locked = builtins.open, {os.path.realpath(p) for p in paths}

    def guarded(file, *args, **kwargs):
        if isinstance(file, (str, bytes, os.PathLike)) and os.path.realpath(file) in locked:
            raise PermissionError(13, "Permission denied", file)
        return real(file, *args, **kwargs)

    with mock.patch("builtins.open", guarded):
        yield


def sample(name):
    with open(os.path.join(SAMPLES, name + ".sample")) as handle:
        return manifests.parse(name, handle.read())


def pairs(found):
    return [(d["eco"], d["name"], d["version"]) for d in found]


class RealManifestsTest(unittest.TestCase):
    def test_package_json(self):
        found = {d["name"]: d for d in sample("package.json")}
        self.assertEqual(found["@langfuse/client"]["version"], "6.1.0")       # точная версия
        self.assertEqual(found["bullmq"]["version"], "5.76.3")                # ^5.76.3
        self.assertEqual(found["@types/node"]["version"], "24.3.0")           # из devDependencies
        self.assertEqual(found["typescript"]["version"], "")                  # catalog: — версия в другом файле
        self.assertNotIn("@langfuse/shared", found)                           # workspace:* — своя часть, не пакет
        self.assertNotIn("@repo/oxlint-config", found)
        self.assertEqual({d["eco"] for d in found.values()}, {"npm"})
        self.assertEqual(len(found), 62)  # 52 + 18 записей минус 8 workspace:*

    def test_npm_alias_is_the_real_package(self):
        """«имя": "npm:@ai-sdk/anthropic@3.0.111"» ставит пакет @ai-sdk/anthropic. Под чужим именем
        проверка свежести ищет в реестре несуществующий пакет «ai-sdk-anthropic-v4»."""
        found = {d["name"]: d["version"] for d in sample("package.json")}
        self.assertEqual(found.get("@ai-sdk/anthropic"), "3.0.111")
        self.assertNotIn("ai-sdk-anthropic-v4", found)

    def test_cargo_toml(self):
        found = pairs(sample("Cargo.toml"))
        self.assertIn(("cargo", "axum", "0.8.9"), found)      # таблица с version
        self.assertIn(("cargo", "base64", "0.23"), found)     # строка
        self.assertIn(("cargo", "prost", "0.14"), found)      # из dev-dependencies
        self.assertIn(("cargo", "opentelemetry_sdk", "0.33"), found)  # имя без нормализации
        self.assertFalse(any(name in ("unsafe_code", "pedantic", "lto") for _, name, _ in found))  # [lints], [profile]
        self.assertEqual(len(found), 33)

    def test_pyproject_toml(self):
        found = pairs(sample("pyproject.toml"))
        self.assertEqual(found[:7], [("pypi", n, "") for n in ("more-itertools", "numba", "numpy", "tiktoken",
                                                              "torch", "tqdm")] + [("pypi", "triton", "2")])
        self.assertIn(("pypi", "scipy", ""), found)  # optional-dependencies.dev
        self.assertNotIn("setuptools", [n for _, n, _ in found])  # build-system — не зависимость проекта
        self.assertEqual(len(found), 12)

    def test_requirements_txt(self):
        self.assertEqual(pairs(sample("requirements.txt")),
                         [("pypi", "setuptools", ""), ("pypi", "click", "5.0"), ("pypi", "pyserial", "3.0"),
                          ("pypi", "future", "0.15.2"), ("pypi", "cryptography", "2.1.4"),
                          ("pypi", "pyparsing", "2.0.3"), ("pypi", "pyelftools", "0.22")])


class ParseTest(unittest.TestCase):
    def test_which_files_are_manifests(self):
        for name in ("package.json", "a/pyproject.toml", "Cargo.toml", "requirements.txt", "requirements-dev.txt",
                     "requirements.in.txt"):
            self.assertTrue(manifests.is_manifest(name), name)
        for name in ("package-lock.json", "my-requirements.txt", "requirements.txt.bak", "requirements.in",
                     "Cargo.lock", "package.json.sample"):
            self.assertFalse(manifests.is_manifest(name), name)

    def test_python_names_are_normalized_others_are_not(self):
        self.assertEqual(manifests.norm("pypi", " Foo_Bar..baz "), "foo-bar-baz")
        self.assertEqual(manifests.norm("npm", "Foo_Bar"), "Foo_Bar")

    def test_broken_or_odd_files_give_empty_list(self):
        self.assertEqual(manifests.parse("package.json", "{битый"), [])
        self.assertEqual(manifests.parse("package.json", "[]"), [])
        self.assertEqual(manifests.parse("pyproject.toml", "[project\n"), [])
        self.assertEqual(manifests.parse("Cargo.toml", "dependencies = 5"), [])
        self.assertEqual(pairs(manifests.parse("package.json", '{"dependencies": {"a": {"v": 1}, "b": "1.0",'
                                                               ' "c": "file:../c", "d": "link:x", "e": "github:u/e",'
                                                               ' "f": "https://x/f.tgz", "g": null}}')),
                         [("npm", "b", "1.0")])

    def test_npm_blocks(self):
        text = ('{"optionalDependencies": {"o": "~2.1"}, "peerDependencies": {"p": ">=3 <4"},'
                ' "bundledDependencies": ["skip"], "dependencies": null}')
        self.assertEqual(pairs(manifests.parse("x/package.json", text)), [("npm", "o", "2.1"), ("npm", "p", "3")])

    def test_pyproject_groups_and_poetry(self):
        text = ('[project]\ndependencies = ["Requests[socks] >= 2.31 ; python_version>\'3.8\'", 7]\n'
                '[dependency-groups]\ndev = ["pytest>=8", {include-group = "lint"}]\nlint = ["ruff==0.6.1"]\n'
                '[tool.poetry.dependencies]\npython = "^3.11"\nDjango = "^5.0"\nlocal = {path = "../x"}\n')
        self.assertEqual(pairs(manifests.parse("pyproject.toml", text)),
                         [("pypi", "requests", "2.31"), ("pypi", "pytest", "8"), ("pypi", "ruff", "0.6.1"),
                          ("pypi", "django", "5.0"), ("pypi", "local", "")])

    def test_cargo_workspace_dependency(self):
        text = '[dependencies]\nserde = { workspace = true }\n[build-dependencies]\ncc = "1.0.83"\n'
        self.assertEqual(pairs(manifests.parse("Cargo.toml", text)), [("cargo", "serde", ""), ("cargo", "cc", "1.0.83")])

    def test_requirements_skip_options_urls_and_comments(self):
        text = ("-r base.txt\n--index-url https://x/simple\n-e .\ngit+https://github.com/a/b\n"
                "https://x/p.whl\n# comment\nAiohttp==3.9.1  # pinned\n  six\n")
        self.assertEqual(pairs(manifests.parse("requirements-dev.txt", text)),
                         [("pypi", "aiohttp", "3.9.1"), ("pypi", "six", "")])

    def test_project_deps_dedupe_skip_dirs_and_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            def put(rel, text):
                path = os.path.join(tmp, rel)
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w") as handle:
                    handle.write(text)
            put("requirements.txt", "Flask==3.0\n")
            put("a/requirements-dev.txt", "flask\npytest\n")
            put("node_modules/x/package.json", '{"dependencies": {"hidden": "1"}}')
            put(".venv/requirements.txt", "hidden2\n")
            put("a/b/c/package.json", '{"dependencies": {"deep3": "1"}}')
            put("a/b/c/d/package.json", '{"dependencies": {"deep4": "1"}}')
            put("a/b/c/d/e/package.json", '{"dependencies": {"deep5": "1"}}')
            put("0/requirements.txt", "locked\n")
            with open(os.path.join(tmp, "a", "b", "c", "package.json"), "ab") as handle:
                handle.write(b"\n\xff")  # битый байт в конце файла
            with unreadable(os.path.join(tmp, "0", "requirements.txt")):  # нечитаемый — пропустить и идти дальше
                found = {(d["name"], d["file"]) for d in manifests.project_deps(tmp)}
        # первым по алфавиту путей идёт a/requirements-dev.txt — повтор flask из корня не добавляется
        self.assertEqual(found, {("flask", os.path.join("a", "requirements-dev.txt")),
                                 ("pytest", os.path.join("a", "requirements-dev.txt")),
                                 ("deep3", os.path.join("a", "b", "c", "package.json")),
                                 ("deep4", os.path.join("a", "b", "c", "d", "package.json"))})


class CommandTest(unittest.TestCase):
    def check(self, command, expected):
        self.assertEqual(pairs(manifests.from_command(command)), expected, command)

    def test_package_managers(self):
        self.check("npm install express@4.18.2", [("npm", "express", "4.18.2")])
        self.check("pnpm add -D @types/node@^20", [("npm", "@types/node", "20")])
        self.check("yarn add react", [("npm", "react", "")])
        self.check("bun i zod", [("npm", "zod", "")])
        self.check("pip install Requests==2.31.0", [("pypi", "requests", "2.31.0")])
        self.check("pip3 install 'httpx==0.27'", [("pypi", "httpx", "0.27")])
        self.check("uv pip install rich", [("pypi", "rich", "")])
        self.check("uv add fastapi", [("pypi", "fastapi", "")])
        self.check("poetry add Django@^5.0", [("pypi", "django", "5.0")])
        self.check("pdm add attrs", [("pypi", "attrs", "")])
        self.check("cargo add serde_json", [("cargo", "serde_json", "")])

    def test_option_values_are_not_packages(self):
        """Найдено уборкой устава В0 (записи videogen-topic-data): `uv add --optional topics …` — ворота
        потребовали карточку решения на «пакет» topics."""
        self.check("uv add --optional topics 'feedparser>=6.0.11' 2>&1 | tail -3", [("pypi", "feedparser", "6.0.11")])
        self.check("uv add --package core --index pytorch torch", [("pypi", "torch", "")])
        self.check("uv add --group lint ruff", [("pypi", "ruff", "")])
        self.check("uv add --optional=topics rich", [("pypi", "rich", "")])

    def test_python_dash_m_pip_and_sudo(self):
        self.check("python3 -m pip install numpy", [("pypi", "numpy", "")])
        self.check("python3.12 -m pip install --upgrade pip", [("pypi", "pip", "")])
        self.check("python -m  pip install a b", [("pypi", "a", ""), ("pypi", "b", "")])
        self.check("sudo pip install c", [("pypi", "c", "")])

    def test_only_install_commands_count(self):
        for command in ("npm run install", "npm ci", "pip download x", "pip installer x", "echo npm install x",
                        "cat requirements.txt", "uv sync", "cargo build", "pip uninstall x", "", None):
            self.check(command, [])

    def test_several_commands_in_one_line(self):
        self.check("cd app && npm install a; pip install b | tee log",
                   [("npm", "a", ""), ("pypi", "b", "")])

    def test_flags_with_values_skip_the_value(self):
        self.check("pip install -r requirements.txt", [])
        self.check("pip install -e . flask", [("pypi", "flask", "")])
        self.check("pip install --index-url https://x/simple tool", [("pypi", "tool", "")])
        self.check("pip install -c constraints.txt -U a", [("pypi", "a", "")])
        self.check("uv add --group dev pytest --extra cli", [("pypi", "pytest", "")])
        self.check("cargo add tokio --features full -F macros", [("cargo", "tokio", "")])
        self.check("pip install --prefix /opt x --python 3.12 y", [("pypi", "x", ""), ("pypi", "y", "")])

    def test_flag_values_that_look_like_package_names(self):
        self.check("pip install --requirement reqs tool", [("pypi", "tool", "")])
        self.check("pip install -e src tool", [("pypi", "tool", "")])
        self.check("pip install --index-url mirror tool", [("pypi", "tool", "")])
        self.check("pip install --prefix opt tool", [("pypi", "tool", "")])

    def test_npm_urls_and_odd_words(self):
        self.check("npm install git+https://github.com/a/b https://x.example/p.tgz left-pad", [("npm", "left-pad", "")])
        self.check("npm install @@ ok", [("npm", "ok", "")])
        self.check("pip install _x ok", [("pypi", "ok", "")])

    def test_paths_and_urls_are_not_packages(self):
        self.check("pip install ./pkg ../other /abs/x git+https://github.com/a/b.git https://x/y.whl dir/sub",
                   [])
        self.check("npm install ./local @scope/pkg file.tgz", [("npm", "@scope/pkg", ""), ("npm", "file.tgz", "")])

    def test_redirections_are_not_packages(self):
        self.check("pip install a 2>&1", [("pypi", "a", "")])
        self.check("pip install a > log.txt", [("pypi", "a", "")])
        self.check("pip install a >> log.txt 2>/dev/null < in.txt", [("pypi", "a", "")])
        self.check("npm install b>out", [("npm", "b", "")])


class OtherEcosystemsTest(unittest.TestCase):
    """Опыт 13.12 (Gleam, Zig): ворота зависимостей не знали этих манифестов. Образцы — по форматам из документации."""

    def deps(self, name, text):
        return [(d["eco"], d["name"], d["version"]) for d in manifests.parse(name, text)]

    def test_each_manifest_is_known(self):
        for name in ("go.mod", "gleam.toml", "mix.exs", "Gemfile", "composer.json", "build.zig.zon"):
            self.assertTrue(manifests.is_manifest("/x/" + name), name)

    def test_go_mod(self):
        text = "module x\n\ngo 1.24\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.10.0\n\tgolang.org/x/net v0.30.0 // indirect\n)\nrequire github.com/a/b v2.0.1\n"
        self.assertEqual(self.deps("go.mod", text), [("go", "github.com/gin-gonic/gin", "1.10.0"),
                                                     ("go", "golang.org/x/net", "0.30.0"), ("go", "github.com/a/b", "2.0.1")])

    def test_gleam_and_mix(self):
        self.assertEqual(self.deps("gleam.toml", 'name = "x"\n[dependencies]\ngleam_stdlib = ">= 0.44.0 and < 2.0.0"\nmist = ">= 4.0.0"\n'),
                         [("hex", "gleam_stdlib", "0.44.0"), ("hex", "mist", "4.0.0")])
        self.assertEqual(self.deps("mix.exs", 'defp deps do\n  [{:phoenix, "~> 1.7.14"}, {:jason, "~> 1.2"}]\nend\n'),
                         [("hex", "phoenix", "1.7.14"), ("hex", "jason", "1.2")])

    def test_gemfile_composer_zig(self):
        self.assertEqual(self.deps("Gemfile", 'source "https://rubygems.org"\ngem "rails", "~> 8.0"\ngem \'puma\'\n'),
                         [("rubygems", "rails", "8.0"), ("rubygems", "puma", "")])
        self.assertEqual(self.deps("composer.json", '{"require": {"php": ">=8.3", "laravel/framework": "^12.0"}}'),
                         [("packagist", "laravel/framework", "12.0")])
        zon = '.{\n .name = .x,\n .dependencies = .{\n  .microzig = .{ .url = "u", .hash = "h" },\n },\n}\n'
        self.assertEqual(self.deps("build.zig.zon", zon), [("zig", "microzig", "")])
        # опыт 13.12: пустой блок и «.paths» за ним — не пакеты
        zon = '.{\n .dependencies = .{},\n .paths = .{ "build.zig", "src" },\n}\n'
        self.assertEqual(self.deps("build.zig.zon", zon), [])
        zon = '.{ .dependencies = .{ .a = .{ .url = "u", .lazy = true }, .@"b-c" = .{ .path = "x" } }, .paths = .{""} }'
        self.assertEqual(self.deps("build.zig.zon", zon), [("zig", "a", ""), ("zig", "b-c", "")])

    def test_install_commands(self):
        got = [(d["eco"], d["name"]) for d in manifests.from_command(
            "go get github.com/a/b@v1.2.0 && gleam add mist && bundle add rails && composer require laravel/framework 2>&1")]
        self.assertEqual(got, [("go", "github.com/a/b"), ("hex", "mist"), ("rubygems", "rails"),
                               ("packagist", "laravel/framework")])


if __name__ == "__main__":
    unittest.main()
