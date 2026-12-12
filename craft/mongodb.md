---
id: mongodb
вид: основа
применяется: deps=npm:mongodb,npm:mongoose,pypi:pymongo,pypi:motor,cargo:mongodb; code=mongodb(\+srv)?://[^\s"']+|\bfrom pymongo import\b|\bimport pymongo\b|\bfrom motor\b|from ['"]mongoose['"]|from ['"]mongodb['"]|require\(['"]mongoose['"]\)|require\(['"]mongodb['"]\)|\buse mongodb::
покрывает: npm:mongodb, npm:mongoose, pypi:pymongo, cargo:mongodb
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://github.com/mongodb/docs/blob/main/content/node/current/source/connect/mongoclient.txt https://github.com/mongodb/docs/blob/main/content/pymongo-driver/current/source/reference/migration.txt https://github.com/mongodb/docs/blob/main/content/manual/manual/source/data-modeling/design-antipatterns/unbounded-arrays.txt https://github.com/mongodb/docs/blob/main/content/manual/manual/source/tutorial/equality-sort-range-guideline.txt https://github.com/Automattic/mongoose/blob/master/docs/guide.md
проверки: ! grep -rInE '\$where|^[[:space:]]*(from|import)[[:space:]]+motor|\.(find|findOne|findOneAndUpdate|updateOne|updateMany|deleteOne|deleteMany|countDocuments)\([[:space:]]*req\.(query|body|params)' --include=*.js --include=*.mjs --include=*.cjs --include=*.ts --include=*.py --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=.venv . || ! grep -rInE 'mongodb(\+srv)?://[A-Za-z0-9._~-]+:[A-Za-z0-9._~%!*-]+@' --include=*.js --include=*.mjs --include=*.cjs --include=*.ts --include=*.py --include=*.rs --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=.venv --exclude-dir=target .
---
# Основа: работа с MongoDB из приложения

## Коротко

- Один клиент (`MongoClient` / подключение Mongoose) на процесс: создать при старте, переиспользовать, закрыть при остановке. URI — только из окружения (`MONGODB_URI`).
- Схема есть всегда: `$jsonSchema`-валидатор коллекции или Mongoose-схема.
- Индекс под каждый частый запрос (ключи: равенство → сортировка → диапазон); `explain()` без `COLLSCAN`.
- Встраивай то, что читается вместе и ограничено; растущее без предела — отдельная коллекция со ссылкой (документ ≤ 16 МБ).
- Вход — только значениями: не `req.query`/`req.body` целиком в фильтр, не `$where`. Отдавай проекцию, страницы — по ключу, не `skip`.
- Python async — `AsyncMongoClient` из `pymongo`; Motor устарел (с 14.05.2026).
- Готово, когда: проверки чисты, запросы идут по индексам, строки подключения нет в коде.

## Устройство

- Модуль `db` отдаёт клиент и коллекции; Node: `new MongoClient(process.env.MONGODB_URI)` один раз; Mongoose: `mongoose.connect(...)` при старте; Python: `MongoClient` / `AsyncMongoClient`.
- Валидаторы и индексы — код в репозитории (`createCollection` с `validator: { $jsonSchema }`, `collMod`, `createIndex`). Mongoose в проде: `autoIndex: false`, индексы — отдельным шагом развёртывания.
- Форма документа — от частых запросов. Немногие и «читается вместе» — встраивание; без предела и многие-ко-многим — ссылки `_id` и `$lookup`.
- Один документ меняется атомарно — обычно хватает. Транзакция — только для нескольких документов, короткая (`withTransaction` / `with_transaction`).
- Страницы: `find({ _id: { $gt: last } }).sort({ _id: 1 }).limit(n)`; `skip` сканирует пропущенное.
- Вход проверяй на границе (см. `typescript`, `python`).

## Запрещено

- Логин и пароль в строке подключения в коде, README, образе.
- `$where`, `$function`, `$accumulator` и строки JavaScript в запросах.
- Фильтр из объекта запроса как есть (`Model.find(req.query)`). Бери поля по одному и приводи к типу; в Mongoose — `sanitizeFilter: true`.
- Массив без предела роста (комментарии, события в документе пользователя).
- `skip` для глубоких страниц; `find()` без `limit` в API; Motor в новом коде.

## Частые ошибки

- Составной индекс с диапазоном перед сортировкой → сортировка в памяти. Порядок ESR, проверка `explain("executionStats")`.
- Нет уникального индекса там, где нужна уникальность (email, внешний id) — проверка перед вставкой не спасает от гонки.
- `_id` строкой вместо `ObjectId` — ничего не находится. Приводи явно, неверный формат → 400.
- Нет тайм-аутов: задай `serverSelectionTimeoutMS` / `timeoutMS` (CSOT).

## Готово, когда

- проверки проходят;
- для каждого частого запроса есть индекс, `explain()` показывает `IXSCAN`, а не `COLLSCAN`;
- валидаторы/схемы и индексы создаются кодом из репозитория;
- клиент один, URI из окружения; массивов без предела нет; API отдаёт проекцию и страницу по ключу.
