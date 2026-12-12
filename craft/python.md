---
id: python
вид: основа
применяется: ext=.py; files=pyproject.toml,requirements*.txt,setup.py
покрывает: pypi:pytest, pypi:ruff
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/init.md https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/layout.md https://raw.githubusercontent.com/astral-sh/uv/main/docs/concepts/projects/sync.md https://raw.githubusercontent.com/astral-sh/ruff/main/docs/linter.md https://raw.githubusercontent.com/astral-sh/ruff/main/docs/formatter.md https://raw.githubusercontent.com/pytest-dev/pytest/main/doc/en/explanation/goodpractices.rst https://github.com/affaan-m/ECC/tree/main/rules/python
проверки: uv lock --check || uv run --locked ruff check . && uv run --locked ruff format --check . || uv run --locked pytest -q
---
# Основа: проект на Python

Сверено с исходниками документации uv (0.13), ruff (0.17) и pytest (9.2), декабрь 2026. docs.astral.sh и python.org из облака не открывались — читаны исходные страницы на GitHub.

## Коротко

- Проект и зависимости — только через **uv**: `uv init` (приложение, `src/`-устройство), `uv add <пакет>`, `uv add --dev pytest ruff`, запуск — `uv run …`. `pyproject.toml` и `uv.lock` — в гит, `.venv` — нет. Python — поддерживаемая ветка, новый проект — текущая (3.15); `requires-python` и `.python-version` согласованы.
- Устройство: `src/<пакет>/` — код, `tests/` — рядом, вне пакета. Один вход: `[project.scripts]` или `python -m <пакет>`.
- Стандартная библиотека прежде пакетов. Новый пакет — только с карточкой решения (ворота).
- Настройки и секреты — из окружения (`os.environ`), не в коде и не в гите.
- Ошибки не глотать: никаких `except: pass` и `except Exception` без записи в журнал и повторного броска.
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

- `uv init` (uv 0.12+; на более старом — `uv init --package`) создаёт приложение с `src/`-устройством, точкой входа `[project.scripts]` и сборщиком `uv_build`; `--lib` — библиотеку (с `py.typed`), `--no-package` — один `main.py` без установки (только для одноразовых скриптов).
- ruff — зависимостью разработки (`uv add --dev ruff`), чтобы версия была закреплена в `uv.lock`; набор правил — явно, `[tool.ruff.lint] select = [...]`, а не умолчание, которое меняется между версиями. Форматирование — `ruff format`; импорты он не сортирует — правило `I` в линтере.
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
