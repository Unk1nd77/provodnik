---
id: postgres
вид: основа
применяется: deps=npm:pg,npm:postgres,pypi:psycopg,pypi:psycopg2,pypi:psycopg2-binary,pypi:asyncpg,cargo:tokio-postgres,cargo:postgres; code=postgres(ql)?://[^\s"']+
покрывает: npm:pg, npm:postgres, pypi:psycopg, pypi:psycopg-pool, pypi:psycopg2, pypi:psycopg2-binary, pypi:asyncpg, cargo:tokio-postgres, cargo:postgres
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/datatype.sgml https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/ddl.sgml https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/perform.sgml https://raw.githubusercontent.com/postgres/postgres/master/doc/src/sgml/config.sgml
проверки: ! grep -rnE '(^|[^[:alnum:]_])(f"|`) *(SELECT|INSERT|UPDATE|DELETE) [^`"]*\{' --include=*.py --include=*.js --include=*.ts --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . || ! grep -rnE 'postgres(ql)?://[^:/@[:space:]]+:[^@[:space:]]+@' --include=*.py --include=*.js --include=*.ts --include=*.rs --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . | grep -vE '@(localhost|127\.0\.0\.1|postgres|db)[:/]' | grep -q . || find . -name node_modules -prune -o -type d \( -name "*migrations*" -o -name alembic -o -name drizzle \) -print | grep -q .
---
# Основа: база данных PostgreSQL

Сверено с исходниками официальной документации (`doc/src/sgml`); postgresql.org был недоступен.

## Коротко

- Схема — только миграциями: файлы в гите, по порядку, только вперёд. Применённую миграцию не правят — пишут новую.
- Значения в SQL — только параметрами драйвера (`$1`, `%s`, тегированный шаблон `` sql`…${x}` ``). Склейка строк, f-строки, `format!` в SQL — запрещены.
- Пул соединений один на процесс, с тайм-аутами. Строка подключения — `DATABASE_URL` из окружения.
- Типы: `timestamptz`, `text`, `bigint generated always as identity`, `numeric` для денег, `jsonb` — только для свободной формы.
- Целостность — в базе: `NOT NULL`, `FOREIGN KEY` + индекс на ссылающемся столбце, `UNIQUE`, `CHECK`. Связанные записи — в одной транзакции.
- Приложение ходит своей ролью с минимальными правами, не суперпользователем.
- Готово, когда: миграции поднимают пустую базу с нуля, тесты идут на настоящем Postgres в контейнере, в коде нет склейки SQL и паролей.

## Устройство

- `migrations/` (`alembic/`, `prisma/migrations`, `drizzle/`) — инструмент по стеку. Применяются отдельным шагом до запуска приложения.
- Один модуль `db`: пул, помощник транзакции, функции по смыслу (`get_user(id)`). Остальной код SQL не собирает.
- Сервис postgres в `compose.yaml` (см. `docker`); `.env.example` без настоящих паролей.
- Тайм-ауты: подключения и запроса — в драйвере; на сервере для роли приложения — `statement_timeout`, `idle_in_transaction_session_timeout`.
- Индексы — под реальные `WHERE`/`JOIN`/`ORDER BY`. Внешний ключ индекс сам не создаёт. Медленный запрос — `EXPLAIN (ANALYZE, BUFFERS)`; он запрос исполняет, изменения проверяй внутри `BEGIN … ROLLBACK`.
- Роли: владелец схемы (миграции) и роль приложения с `GRANT SELECT, INSERT, UPDATE, DELETE` на нужные таблицы.
- Тесты: Postgres той же версии в контейнере, схема — теми же миграциями, тест — в транзакции с откатом.

## Запрещено

- SQL из строк с данными: `"… WHERE id = " + id`, `f"SELECT … {x}"`, шаблонная строка без тега драйвера.
- Правка схемы руками на боевой базе; `CREATE TABLE IF NOT EXISTS` в коде вместо миграций.
- `timestamp` без пояса для моментов времени; `float`/`money` для денег; `serial` в новых таблицах.
- Пароль или строка подключения в коде, в гите, в журнале.
- Тесты на SQLite «вместо Postgres» — другие типы, блокировки, SQL.

## Частые ошибки

- Соединение не вернулось в пул при ошибке — `with`/`try…finally`.
- Внутри транзакции сетевой вызов — блокировки висят. В транзакции — только база.
- «Прочитал — проверил — записал» без блокировки: гонка. `UNIQUE` + `INSERT … ON CONFLICT`, `SELECT … FOR UPDATE` или одно `UPDATE … WHERE`.
- `OFFSET` на больших таблицах — медленно; ключевая пагинация `WHERE id > $1 ORDER BY id LIMIT n`.
- Индекс на живой большой таблице — `CREATE INDEX CONCURRENTLY` (вне транзакции).

## Готово, когда

- пустая база поднимается миграциями одной командой из README;
- запросы — через параметры, `DATABASE_URL` из окружения (проверки машиной);
- тесты зелёные на Postgres в контейнере.
