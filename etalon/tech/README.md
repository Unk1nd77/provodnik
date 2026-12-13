# Эталон технологий

Карточка на каждую технологию — язык, фреймворк, библиотеку, базу, ОС, сервер, сервис, инструмент. Собираются машиной из открытых реестров, проверяются разведчиком лениво — когда технологию берут в проект.

`etalon/stack.json` отвечает на «чем делают такую работу» (вид задачи → 2–4 варианта). Здесь — «что это за технология сейчас»: последняя версия, срок поддержки, лицензия, живость, откуда данные и кто их проверил. Строки `stack.json` ссылаются сюда по тем же id: `pypi:django`, `npm:react`, `cargo:serde`.

```
python3 scripts/stack_library.py find gleam web                  # слова по-английски
python3 scripts/stack_library.py find orm --lang rust --kind library
python3 scripts/stack_library.py find "" --status проверено        # что уже проверено разведчиком
python3 scripts/stack_library.py show eol:postgresql
python3 scripts/stack_library.py stats
python3 scripts/stack_library.py refresh npm:react               # перечитать версию из реестра (сеть)
python3 scripts/stack_library.py mark pypi:django --by scout \
    --source https://www.djangoproject.com/download/ --note "6.1.4, LTS 5.2 до 2028-04"
python3 scripts/stack_library.py build                           # пересобрать всё (сеть, около часа: crates.io — запрос в секунду)
python3 scripts/stack_library.py build --only npm,pypi           # заново только эти источники
python3 scripts/stack_library.py build --offline                 # всё из кэша, без сети; пустой кэш — ошибка
```

## Карточка

| Поле | Что |
|---|---|
| `id` | `экосистема:имя` — `eol:python`, `npm:react`, `pypi:django`, `cargo:serde`, `hex:phoenix`, `go:github.com/gin-gonic/gin`, `gh:owner/repo` |
| `name`, `description` | имя и описание из реестра |
| `kind`, `kind_by` | `language`, `framework`, `library`, `database`, `os`, `server`, `app`, `service`, `device`, `standard`, `tool`. `kind_by`: `endoflife.date` — их категория; `догадка по описанию` — у пакетов, по словам (tool — только по описанию, не по имени; `@types/…` — library). Догадку не выдавать за факт |
| `ecosystem`, `lang` | где распространяется (`endoflife`, `npm`, `pypi`, `cargo`, `hex`, `go`, `github`) и на каком языке |
| `domains` | разделы awesome-списков и метки endoflife.date: «Web Frameworks», «Databases»… |
| `latest` | `{version, date}` — последняя стабильная версия по реестру и дата её выпуска; `null` — реестр не знает или не ответил (записи только из списка). `prerelease: true` — реестр отдаёт как последнюю предвыпуск (`-rc`, `-next`, `b1`, псевдоверсию Go `v0.0.0-…`). У модулей Go с мажором от v2 ещё `module` — путь для `import` (`github.com/jackc/pgx/v5`): id карточки остаётся без `/vN` |
| `support` | циклы выпуска и конец поддержки по endoflife.date (`product`, `cycles`: `cycle`, `released`, `eol`, `lts`, `latest`); пакету — если endoflife.date знает его по purl |
| `license`, `repo`, `downloads` | лицензия, репозиторий, загрузки `{count, period}` — у каждого реестра свой период |
| `sources` | откуда карточка: страница реестра, репозиторий, endoflife.date, awesome-список |
| `collected` | дата сборки — когда реестры это сказали |
| `checked` | отметка разведчика `{date, by, sources, note}` или `null` |

## Ленивая проверка

Сборка — это слова реестров, не проверка. Состояние карточки:

- **не проверено** — `checked` пусто: так у всех карточек после сборки;
- **проверено** — разведчик сверил с официальными источниками не дольше 90 дней назад;
- **устарело** — отметке больше 90 дней, перепроверить.

Порядок для архитектора и разведчика: нашёл карточку → если не «проверено», нанимается разведчик → он сверяет версию, срок поддержки и годность по официальной документации → `mark <id> --by <кто> --source <url>…`. Без `--by` и хотя бы одной ссылки отметка не ставится. `refresh` только обновляет версию из реестра и отметку не ставит; реестр не ответил — «реестр не ответил», код выхода 1, карточка не тронута. Дата отметки (`--date`) не может быть из будущего. Пересборка отметки не стирает; если источник карточку больше не даёт, `build` называет потерянные отметки.

Нет карточки — не писать по памяти: разведчик находит технологию и заводит её (строкой в `stack.json` или источником в `sources.json`).

## Источники

`sources.json`: endoflife.date (репозиторий, ~490 продуктов с циклами и концом поддержки), hex.pm (по загрузкам), crates.io (по загрузкам; дата версии — дата её выпуска, отдельным запросом на крейт), PyPI (верх списка hugovk/top-pypi-packages), npm (поиск по ~90 темам; порог загрузок в неделю — `min_weekly` в `sources.json`, сейчас 100 000), awesome-go (каждая запись — модуль, версия из proxy.golang.org: `@latest` и мажоры `/vN` — без них у перешедших на `/vN` выходит выпуск до перехода), awesome-rust, awesome-elixir, awesome-gleam, awesome-zig, awesome-python, awesome-nodejs (разделы — к пакетам по репозиторию, остальное — карточки `gh:`; записи из разделов с программами, играми, примерами и чтением — `NOT_TECH` в скрипте — карточек `gh:` не заводят).

deps.dev, API endoflife.date, Maven Central и NuGet облачной сессии закрыты; Java/.NET пока только как продукты endoflife.date. Новый источник — запись в `sources.json`, новый тип — функция `fetch_*` и `*_cards` в скрипте.
