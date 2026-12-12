---
id: sqlite
вид: основа
применяется: deps=npm:better-sqlite3,npm:sqlite3,pypi:aiosqlite,pypi:sqlite-utils,cargo:rusqlite; code=import sqlite3|from sqlite3 import|node:sqlite|bun:sqlite
покрывает: npm:better-sqlite3, npm:sqlite3, pypi:aiosqlite, pypi:sqlite-utils, cargo:rusqlite
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://www.sqlite.org/foreignkeys.html https://www.sqlite.org/wal.html https://sqlite.org/whentouse.html https://raw.githubusercontent.com/sqlite/sqlite/master/src/pragma.c https://raw.githubusercontent.com/python/cpython/main/Doc/library/sqlite3.rst https://raw.githubusercontent.com/nodejs/node/main/doc/api/sqlite.md
проверки: ! git ls-files 2>/dev/null | grep -E '\.(db|sqlite|sqlite3)(-wal|-shm|-journal)?$' || ! grep -rnE '(^|[^[:alnum:]_])(f"|`) *(SELECT|INSERT|UPDATE|DELETE) [^`"]*\{' --include=*.py --include=*.js --include=*.ts --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . || grep -rqiE 'foreign_keys|node:sqlite' --include=*.py --include=*.js --include=*.ts --include=*.rs --include=*.sql --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git .
---
# Основа: встроенная база SQLite

Сверено с исходниками SQLite, документацией драйверов и поиском по sqlite.org (сайт был недоступен).

## Коротко

- Открывай базу в одном месте (модуль `db`) и сразу на каждом соединении: `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON` (внешние ключи по умолчанию выключены и включаются на каждое соединение заново; в `node:sqlite` уже включены).
- Таблицы — `STRICT`, с `NOT NULL`, `CHECK`, внешними ключами.
- Значения — только параметрами (`?`, `:name`), никакой склейки SQL.
- Несколько записей одного дела — в одной транзакции. Писатель в каждый момент один: короткие транзакции, без сети внутри.
- Схема — миграциями по `PRAGMA user_version`. Файл базы (`*.db`, `-wal`, `-shm`) — не в гите. Бэкап — `VACUUM INTO` или API резервного копирования, не `cp` живого файла.
- Много одновременных писателей, несколько серверов, база по сети — это не SQLite, бери `postgres`.
- Готово, когда: база создаётся с нуля миграциями, прагмы стоят на каждом соединении, файл базы в `.gitignore`.

## Устройство

- Путь к файлу — из окружения, по умолчанию `data/app.db`; `data/` — в `.gitignore`.
- `db.open()`: соединение + прагмы; в Python `sqlite3.connect(path, timeout=5, autocommit=False)` (Python 3.12+; `timeout` — и есть busy timeout), в `node:sqlite` — опция `timeout` (по умолчанию 0 — задай).
- Миграции — список SQL-шагов в коде или файлы `migrations/0001_*.sql`. При старте: прочитать `PRAGMA user_version`, применить недостающие шаги в одной транзакции, записать новый номер.
- Транзакция для записи — `BEGIN IMMEDIATE`: блокировка берётся сразу, `busy_timeout` работает предсказуемо.
- WAL: файлы `-wal` и `-shm` лежат рядом с базой и переносятся вместе с ней; все процессы — на одной машине. При постоянном чтении WAL может расти — периодически `PRAGMA wal_checkpoint(RESTART)`.
- Бэкап: `VACUUM INTO '/backup/app-<дата>.db'` или `conn.backup(...)` (Python), `backup()` (`node:sqlite`, better-sqlite3).

## Запрещено

- SQL из строк с данными (`f"... {x}"`, `` `... ${x}` ``, `+`).
- Таблицы без `STRICT` и без первичного ключа в новой схеме.
- Файл базы, `-wal`, `-shm` в гите; база на сетевом диске (NFS/SMB).
- Копировать живую базу `cp` без `-wal` — теряются подтверждённые транзакции.
- Держать транзакцию открытой во время сетевого вызова или ввода пользователя.

## Частые ошибки

- `database is locked`: не задан `busy_timeout` или транзакция начинается как `DEFERRED` и упирается при повышении до записи — `BEGIN IMMEDIATE`.
- Прагму `foreign_keys` ставят один раз «для базы» — она живёт только на соединении; внутри транзакции не действует.
- Время — ISO 8601 в UTC или целое Unix-время, один формат на проект.
- `ALTER TABLE` умеет мало: сложные изменения — новая таблица, копия, переименование, в одной транзакции.

## Готово, когда

- пустая база создаётся миграциями, `PRAGMA user_version` совпадает с последним шагом;
- `PRAGMA foreign_keys`, `journal_mode`, `busy_timeout` проверены тестом на открытом соединении;
- файл базы не в гите, запросы с параметрами (проверки машиной), бэкап описан в README.
