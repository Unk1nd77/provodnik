# Библиотека Проводника

Общая библиотека фабрики, не под один стек. Агент роли до кода ищет здесь своё:

1. **Книга крафта** (`craft/`) — как делается такая вещь: основы по технологиям, рецепты по видам модулей.
2. **Каталог** (`library/catalog.jsonl`) — все скиллы, агенты и инструкции из внешних библиотек, по карточке на каждый.
3. **Склад** (`shelf/`) — то, что уже взяли из каталога и проверили; оттуда нанимают в проект (`registry.py hire`).
4. **Эталоны** (`etalon/`) — чем делают сегодня (стек) и как уже решали такие задачи (решения).
5. **Библиотека технологий** (`etalon/tech.jsonl`) — карточка на каждую технологию: язык, фреймворк, библиотеку, базу, платформу.

Принцип: сначала думаем, как делать, потом делаем. Инструкция → кто и чем → как делают другие → план → сборка.

## Каталог

```
python3 scripts/library.py find telegram bot                 # слова по-английски
python3 scripts/library.py find "" --stage безопасность --tech python --tier official
python3 scripts/library.py show anthropics/pdf
python3 scripts/library.py stats
python3 scripts/library.py build                             # пересобрать из sources.json, нужна сеть
python3 scripts/library.py mark                              # статусы из etalon-skills.json и склада, без сети
```

Карточка: `id`, `name`, `kind` (skill, agent, instruction, link), `description`, `stages` (этапы реестра — по ним ищет роль), `tech`, `tier`, `repo`, `commit`, `path`, `license`, `copies` (склеенные копии), `same_name` (одноимённые из других библиотек — кандидаты на сравнение), `status`.

- `tier`: `official` — от авторов технологии или Anthropic; `curated` — проверенные сборники; `raw` — большие сборники, только сырьё; `link` — ссылка из каталога VoltAgent без файла.
- Этапы и технологии проставлены по словам описания — это подсказка для поиска, не проверка.
- `status`: `эталон` — выбран эталоном темы (`library/etalon-skills.json`); `на складе` — файл перенесён на склад (`shelf/`, поле `catalog` в `card.json`); остальное — `не проверен`. Ставит `library.py mark`, `build` ставит сам.
- Скилл переносится на склад при взятии: прочитать целиком, сверить лицензию (MIT, Apache — да; CC-BY-SA — пометить; без лицензии — только ссылка), проверить на вредное (NVIDIA SkillSpector и чтение глазами), написать `card.json` с полем `catalog`, источник — в `NOTICE.md`.

## Эталоны по темам

`library/etalon-skills.json` — по каждому этапу реестра и частому виду работы (тесты, отладка, рефакторинг, API, базы, фронтенд, мобильное, LLM-агенты, документация, git, CI): эталонный скилл (`etalon`), парный ему (`also`), эталонный агент (`agent`), запасные (`reserve`, чем хуже — `reserve_notes`), отвергнутые с причиной (`rejected`) и где лежит на складе (`shelf`). Роль сначала берёт эталон своей темы, запасной — если эталон не подходит к проекту. Проверка SkillSpector — `docs/skillspector-2026-12-13.md`.

Статусы карточек склада: `эталон`; `запасной` — годен, но эталон темы лучше (в `not_when` сказано, какой); `устарел` — есть лучше и этот не брать без причины; `кандидат` — темы-эталона нет, делом не проверен.
- Источники и коммиты, с которых собран каталог, — `library/sources.json`.

## Библиотека технологий

Единица — технология, а не вид задачи. `etalon/stack.json` отвечает «чем делают такую работу сегодня» (десятки строк), `etalon/tech.jsonl` — «что это за технология и жива ли она» (тысячи карточек, растёт с каждым проектом).

```
python3 scripts/tech.py find web framework rust              # любые слова; --kind framework --domain backend
python3 scripts/tech.py show npm:react
python3 scripts/tech.py stale                                # на проверку: checked пуст или старше 90 дней
python3 scripts/tech.py stub hex:gleam_http                  # заготовка для того, чего нет
python3 scripts/tech.py verify npm:react --when "…" --not-when "…" --source https://…
python3 scripts/tech.py check                                # целостность файла
python3 scripts/tech.py collect [--limit N] [--only npm] [--id eco:имя]   # пересобрать факты, нужна сеть
```

Карточка (одна JSON-строка, по id): `id` (`eco:имя` для пакетов npm, pypi, cargo, go, maven, nuget, gem, composer, hex; иначе `lang:`, `db:`, `svc:`, `tool:`), `name`, `kind` (language, framework, library, database, platform, tool, service), `domain`, `what`, `repo`, `latest {version, date}`, `alive {releases_12m, stars, scorecard, deprecated}`, `license`, `eol {cycle, until, lts}` или null, `alternatives`, `links {craft, tasks, skills}`, `when`, `not_when`, `sources`, `collected`, `checked`.

- Факты собирает машина: api.deps.dev, endoflife.date, реестры (npm, PyPI, crates.io, hex.pm, Packagist, RubyGems), списки awesome-* по указателю sindresorhus/awesome. Домен и kind — по словам, подсказка для поиска.
- `when`, `not_when`, `checked` пишет только разведчик через `verify`, со ссылкой, открытой в задании. `checked: null` — никто не проверял.
- `links.craft` — записи книги, `links.tasks` — строки `stack.json`, где пакет в now/was, `links.skills` — сколько карточек каталога с этой технологией.
- Путь: архитектор ищет `tech.py find` → берёт карточку → `checked` пуст или старый — нанимается разведчик, он пишет `verify`; карточки нет — `stub` и разведка. `etalon.py check` предупреждает о пакетах эталона без карточки.
- Пересборка (`collect`) обновляет факты и сохраняет вывод разведчика.
