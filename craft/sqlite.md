---
id: sqlite
вид: основа
применяется: deps=npm:better-sqlite3,npm:sqlite3,pypi:aiosqlite,pypi:sqlite-utils,cargo:rusqlite; code=import sqlite3|from sqlite3 import|node:sqlite|bun:sqlite
покрывает: npm:better-sqlite3, npm:sqlite3, pypi:aiosqlite, pypi:sqlite-utils, cargo:rusqlite
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (HTTP API на Python, SQLite, Docker, CI) — docs/runs/craft/2026-12-13-A.md
источники: https://sqlite.org/foreignkeys.html https://sqlite.org/wal.html https://sqlite.org/pragma.html https://sqlite.org/stricttables.html https://sqlite.org/lang_vacuum.html https://nodejs.org/api/sqlite.html https://raw.githubusercontent.com/python/cpython/main/Doc/library/sqlite3.rst https://raw.githubusercontent.com/WiseLibs/better-sqlite3/master/docs/api.md
проверки: ! git ls-files 2>/dev/null | grep -E '\.(db|sqlite|sqlite3)(-wal|-shm|-journal)?$' || ! grep -rnE '(^|[^[:alnum:]_])(f["'\'']{1,3}|`)[[:space:]]*(SELECT|INSERT|UPDATE|DELETE) [^`"'\'']*\{' --include=*.py --include=*.js --include=*.ts --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . || grep -rqiE 'foreign_keys|node:sqlite' --include=*.py --include=*.js --include=*.ts --include=*.rs --include=*.sql --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git .
---
# Основа: встроенная база SQLite

## Коротко

- Открывай базу в одном месте (модуль `db`) и сразу, вне транзакции: `PRAGMA journal_mode=WAL` (запоминается в файле), `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON` (внешние ключи по умолчанию выключены, включаются на каждом соединении; в `node:sqlite` уже включены).
- Таблицы — `STRICT` (SQLite 3.37+), с `NOT NULL`, `CHECK`, внешними ключами.
- Значения — только параметрами (`?`, `:name`), никакой склейки SQL.
- Несколько записей одного дела — в одной транзакции. Писатель в каждый момент один: короткие транзакции, без сети внутри.
- Схема — миграциями по `PRAGMA user_version`. Файл базы (`*.db`, `-wal`, `-shm`) — не в гите. Бэкап — `VACUUM INTO` (3.27+) или API резервного копирования, не `cp` живого файла.
- Много одновременных писателей, несколько серверов, база по сети — это не SQLite, бери `postgres`.
- Готово, когда: база создаётся с нуля миграциями, прагмы стоят на каждом соединении, файл базы в `.gitignore`.

## Устройство

- Путь к файлу — из окружения, по умолчанию `data/app.db`; `data/` — в `.gitignore`.
- `db.open()`: соединение + прагмы. Python: `sqlite3.connect(path, timeout=5, autocommit=True)` (3.12+; `timeout` — это busy timeout); с `autocommit=False` транзакция открыта всегда, и прагмы не сработают. Каркас с пулом потоков (FastAPI, Flask): соединение на запрос и `check_same_thread=False` — зависимость и обработчик идут в разных потоках. `node:sqlite` — опция `timeout` (по умолчанию 0 — задай); better-sqlite3 — 5000.
- Миграции — список SQL-шагов в коде или файлы `migrations/0001_*.sql`. При старте: прочитать `PRAGMA user_version`, применить недостающие шаги в одной транзакции, записать новый номер (`PRAGMA user_version = N` параметров не принимает — число только из кода).
- Запись — `BEGIN IMMEDIATE` … `COMMIT`: блокировка берётся сразу, `busy_timeout` работает предсказуемо.
- WAL: файлы `-wal` и `-shm` лежат рядом с базой и переносятся вместе с ней; все процессы — на одной машине. Без пауз в чтении WAL растёт — не держи долгих чтений.
- Бэкап: `VACUUM INTO '/backup/app-<дата>.db'` или API копирования: `conn.backup(target)` (Python), `sqlite.backup(db, path)` (`node:sqlite`), `db.backup(path)` (better-sqlite3).

## Запрещено

- SQL из строк с данными (`f"... {x}"`, `` `... ${x}` ``, `+`).
- Таблицы без `STRICT` и без первичного ключа в новой схеме.
- Файл базы, `-wal`, `-shm` в гите; база на сетевом диске (NFS/SMB).
- Копировать живую базу `cp` без `-wal` — теряются подтверждённые транзакции.
- Держать транзакцию открытой во время сетевого вызова или ввода пользователя.

## Частые ошибки

- `database is locked`: не задан `busy_timeout` или транзакция начинается как `DEFERRED` и упирается при повышении до записи — `BEGIN IMMEDIATE`.
- Прагму `foreign_keys` ставят один раз «для базы» — она живёт только на соединении; внутри транзакции молча не действует.
- `INTEGER PRIMARY KEY` без `AUTOINCREMENT` снова выдаёт id удалённой последней строки — ссылка на удалённый объект ведёт к новому. Id наружу (API, URL) — `AUTOINCREMENT`.
- Тесты зелёные, а под параллельной нагрузкой 500 `SQLite objects created in a thread…`: соединение создано в одном потоке, используется в другом (см. Устройство).
- Проверка машиной не видит SQL в многострочной f-строке и склейку `+`; в Python страхует ruff `S608` (запись `python`).
- Время — ISO 8601 в UTC или целое Unix-время, один формат на проект.
- `ALTER TABLE` умеет мало: сложные изменения — новая таблица, копия, переименование, в одной транзакции.

## Готово, когда

- пустая база создаётся миграциями, `PRAGMA user_version` совпадает с последним шагом;
- `PRAGMA foreign_keys`, `journal_mode`, `busy_timeout` проверены тестом на открытом соединении;
- файл базы не в гите, запросы с параметрами (проверки машиной), бэкап описан в README.
