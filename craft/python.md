---
id: python
вид: основа
применяется: ext=.py; files=pyproject.toml,requirements*.txt,setup.py
покрывает: pypi:pytest, pypi:ruff
проверено: 2026-12-12
статус: черновик; проверено в прогоне 2026-12-13 (HTTP API на Python, SQLite, Docker, CI) — «черновик» держит тест test_craft_languages
источники: https://docs.astral.sh/uv/concepts/projects/init/ https://docs.astral.sh/uv/concepts/projects/layout/ https://docs.astral.sh/uv/concepts/projects/sync/ https://docs.astral.sh/ruff/linter/ https://docs.astral.sh/ruff/formatter/ https://docs.pytest.org/en/stable/explanation/goodpractices.html https://github.com/affaan-m/ECC/tree/main/rules/python
проверки: uv lock --check || uv run --locked ruff check . && uv run --locked ruff format --check . || uv run --locked pytest -q
---
# Основа: проект на Python

Сверено с документацией uv (0.13), ruff (0.17) на docs.astral.sh и pytest (9.2), декабрь 2026.

## Коротко

- Проект и зависимости — только через **uv**: `uv init --python 3.15` (приложение, `src/`-устройство; без `--python` возьмёт Python машины), `uv add <пакет>`, `uv add --dev pytest ruff`, запуск — `uv run …`. `pyproject.toml` и `uv.lock` — в гит, `.venv` — нет. Python — поддерживаемая ветка, новый проект — текущая (3.15); `requires-python` и `.python-version` согласованы.
- Устройство: `src/<пакет>/` — код, `tests/` — рядом, вне пакета. Один вход: `[project.scripts]` или `python -m <пакет>`.
- Стандартная библиотека прежде пакетов. Новый пакет — только с карточкой решения (ворота).
- Настройки и секреты — из окружения (`os.environ`), не в коде и не в гите.
- Ошибки не глотать: никаких `except: pass` и `except Exception` без записи в журнал и повторного броска.
- ruff — с правилами `S` (bandit): S608 ловит SQL, собранный из строк, там, где grep не видит.
- Готово, когда: `uv lock --check` проходит, `uv run ruff check .` и `uv run ruff format --check .` чисты, `uv run pytest -q` зелёный, программа запускается одной командой из README.

## Устройство

```
<проект>/
  pyproject.toml     # имя, версия Python, зависимости, [project.scripts]
  uv.lock            # в гит: одинаковая установка на любой машине
  README.md          # одна команда запуска, какие переменные окружения нужны
  src/<пакет>/
    __init__.py
    __main__.py      # вход: разбор аргументов → вызов функций, без логики
    <модули>.py      # логика: чистые функции, ввод-вывод отдельно
  tests/
    test_<модуль>.py
```

- Сначала `uv --version`: на старом uv (до 0.12) `uv init` даёт плоский `main.py` — обновить (`uv self update` или пакет `uv` с PyPI через `pipx`) или `uv init --package`. `uv init` (uv 0.12+) создаёт приложение с `src/`-устройством, точкой входа `[project.scripts]` и сборщиком `uv_build`; `--lib` — библиотеку (с `py.typed`), `--no-package` — один `main.py` без установки (только для одноразовых скриптов).
- ruff — зависимостью разработки (`uv add --dev ruff`), чтобы версия была закреплена в `uv.lock`; набор правил — явно, а не умолчание, которое меняется между версиями: `select = ["E", "F", "W", "I", "B", "UP", "S"]`, в тестах снять `S101` (`per-file-ignores`). Форматирование — `ruff format`; импорты он не сортирует — правило `I` в линтере.
- pytest: тесты вне пакета, режим импорта `importlib` (`[tool.pytest.ini_options] addopts = "--import-mode=importlib"`).
- Логика отдельно от ввода-вывода: функцию, которая считает, можно проверить тестом без сети и файлов.

## Запрещено

- `requirements.txt` рядом с uv, ручной `pip install` в проект, коммит `.venv`, правка `uv.lock` руками.
- black и isort рядом с ruff — их заменяют `ruff format` и правила `I`.
- `print` для диагностики в рабочем коде — `logging`.
- Глобальное состояние и запуск работы при импорте модуля.
- Свой разбор аргументов, дат, путей, JSON, HTTP — есть `argparse`, `datetime`, `pathlib`, `json`, `urllib` / выбранный по карточке клиент.
- Голые `except:` и `except Exception: pass`; повторы «на всякий случай» без предела.
- Файл больше ~400 строк и функция больше ~60 строк — разрезать по смыслу.

## Частые ошибки

- `--frozen` не проверяет, что `uv.lock` свежий: для проверки — `uv lock --check` или `--locked` у `uv run`/`uv sync`.
- `uv init` в папке, где уже есть `.git`, не создаёт `.gitignore` — написать его самому до первого коммита (запись `git`).
- `uvx ruff` берёт закэшированную, возможно старую версию — запускать `uv run ruff` из зависимостей проекта.
- pytest без найденных тестов выходит с кодом 5 — это провал, а не «пусто, значит, хорошо».
- Тест проверяет заглушку, а не код; тест без `assert`. Тест должен падать, если сломать проверяемое.
- Пути относительно текущей папки: используй `pathlib.Path(__file__)` или параметр.
- Время без часового пояса: `datetime.now(timezone.utc)`.
- Сеть без тайм-аута: у каждого запроса — тайм-аут.

## Готово, когда

- `uv lock --check` — код 0: `uv.lock` соответствует `pyproject.toml`;
- `uv run ruff check .` и `uv run ruff format --check .` — без замечаний (или каждое отключение — с причиной в `pyproject.toml`);
- `uv run --locked pytest -q` — зелёный, тесты есть на каждую функцию с логикой;
- в README одна команда запуска, и она работает в чистой папке после `uv sync`.
