---
id: redis
вид: основа
применяется: deps=npm:redis,npm:ioredis,pypi:redis,cargo:redis; code=rediss?://[^\s"']+
покрывает: npm:redis, npm:ioredis, pypi:redis, cargo:redis
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/redis/docs/main/content/commands/keys.md https://raw.githubusercontent.com/redis/docs/main/content/develop/using-commands/keyspace.md https://raw.githubusercontent.com/redis/docs/main/content/develop/clients/patterns/distributed-locks.md https://raw.githubusercontent.com/redis/docs/main/content/develop/reference/eviction/index.md https://raw.githubusercontent.com/redis/docs/main/content/operate/oss_and_stack/management/persistence.md
проверки: ! grep -rnE '(^|[^[:alnum:]_.])(redis|rdb|client|r|cache|conn)\.keys\(' --include=*.py --include=*.js --include=*.ts --include=*.rs --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . || ! grep -rnE 'rediss?://[^@/[:space:]]*:[^@[:space:]]+@' --include=*.py --include=*.js --include=*.ts --include=*.rs --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git . | grep -vE '@(localhost|127\.0\.0\.1|redis)[:/]' | grep -q .
---
# Основа: Redis — кэш, очереди, счётчики

Сверено с исходниками официальной документации (`redis/docs`); redis.io был недоступен.

## Коротко

- Redis — кэш, очередь, счётчики, блокировки, сессии. Не основная база: данные, которые нельзя потерять, — в `postgres`/`sqlite`, если персистентность (AOF) не включена и не проверена.
- У каждого ключа кэша — TTL (`SET k v EX 300`). Обычный `SET` без опций стирает прежний TTL.
- Ключи по схеме `<приложение>:<тип>:<id>` (`shop:user:42`), имена — в одном модуле.
- `KEYS` в коде запрещён — блокирует сервер; перебор — `SCAN` с `MATCH`/`COUNT`.
- Много команд подряд — пайплайн; «прочитал-изменил-записал» — атомарно: `INCR`, `MULTI/EXEC` с `WATCH` или Lua. Блокировка — `SET key <случайное> NX PX <мс>`, снятие — только своей.
- Адрес — `REDIS_URL` из окружения; в проде TLS (схема `rediss`), пароль/ACL, тайм-ауты подключения и команд.
- Готово, когда: у ключей кэша есть TTL, нет `KEYS` и паролей в коде, приложение переживает недоступность Redis.

## Устройство

- Один модуль `cache`: клиент один раз из `REDIS_URL`, функции по смыслу (`get_user_cached(id)`), сборка имён ключей.
- Кэш: «из кэша → нет → из базы → положи с TTL». Ошибка Redis — журнал и ответ из базы, не падение.
- Сервер: `maxmemory` задан. Для чистого кэша — `maxmemory-policy allkeys-lru` (или `allkeys-lfu`). Если в том же Redis очереди/блокировки, которые нельзя вытеснять, — `noeviction` или отдельный экземпляр.
- Персистентность: RDB при сбое теряет минуты данных, AOF с `appendfsync everysec` — до секунды. Выбор — в README.
- Пайплайн — пачками по тысячам команд: ответы копятся в памяти сервера.
- Блокировка на одном экземпляре: `SET lock:<ресурс> <случайный токен> NX PX 30000`; снятие — `DELEX key IFEQ <токен>` (Redis 8.4+) или Lua-скрипт «удали, если значение моё». Работа под блокировкой короче её срока.
- Очереди — `Streams` (`XADD`/`XREADGROUP`/`XACK`) или библиотека по карточке, не список без подтверждений.
- Тесты — на настоящем Redis в контейнере (см. `docker`).

## Запрещено

- `KEYS`, `FLUSHALL`/`FLUSHDB` в коде приложения.
- Ключи кэша без срока жизни; данные без копии в основной базе при выключенной персистентности.
- Снятие блокировки простым `DEL` — снимешь чужую.
- Пароль в коде, в гите, в журнале; Redis без пароля, открытый наружу.
- Мегабайтные значения и огромные коллекции в одном ключе — дели; большие удаляй `UNLINK`.

## Частые ошибки

- `SET` поверх ключа с TTL — TTL пропал, ключ вечный. Нужен прежний срок — `KEEPTTL`.
- В `MULTI/EXEC` нет отката: ошибка одной команды не отменяет остальные.
- `SCAN` может вернуть ключ дважды — обработка должна быть повторяемой.
- Ключи истекают разом — лавина в базу; добавляй к TTL случайный разброс.
- Без тайм-аута запрос висит при сбое сети; без переподключения приложение умирает после рестарта Redis.

## Готово, когда

- нет `KEYS` и паролей в коде (проверки машиной); у ключей кэша TTL;
- `maxmemory-policy` и персистентность выбраны и записаны в README;
- при остановленном Redis приложение отвечает (медленнее), а не падает.
