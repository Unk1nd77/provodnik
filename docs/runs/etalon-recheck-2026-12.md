# Перепроверка эталонов, 13.12.2026

Решение владельца 13.12, п. 9 (`docs/night-2026-12-13.md`): разведчик перепроверяет спорное и непроверенное.
Предмет — пункты «Ждёт решения» и «Не проверено» из PR #3: BigQuery/Haiku, дубли llm-agent и background-jobs, строки от 13.11, десять непроверенных строк.

**Как проверяли.** Четыре разведчика работали параллельно по `agents/scout.md`. Это агенты общего назначения с ролью разведчика: типа `provodnik:scout` в облачной сессии нет. Ключевые правки главный агент сверил сам: Hugo, Bot API, пост Spring, ключи Supabase, passlib, python-jose.

**Источники.** Только страницы, открытые 2026-12-13. Ряд хостов закрыт прокси: gohugo.io, isocpp.org, iso.org, gcc.gnu.org, clang.llvm.org, pydantic.dev, langfuse.com, psycopg.org, valkey.io, laravel.com, adoptium.net, docs.cloud.google.com и API GitHub. Для них взят тот же текст из официального репозитория проекта (raw.githubusercontent.com или git по тегу) — так решил владелец 13.12, п. 1.

## Итог

| Строка | Вердикт | Главный источник |
|---|---|---|
| **postgres** | подтверждено; пометка «не проверено» снята | postgresql.org: «19.0 · 2026-11-19»; README psycopg2 советует psycopg 3 для нового кода (psycopg.org закрыт) |
| **sqlite** | подтверждено | sqlite.org: «Latest Release 3.55.0 (2026-12-07)», releaselog 3_55_0 |
| **git** | подтверждено, добавлена дата | git-scm.com: «2.56.1 (2026-10-26)»; RelNotes 2.56.1 — исправление безопасности |
| **redis** | подтверждено. Добавлены даты 8.12.2 и Valkey 9.2.2, лицензия Valkey BSD-3. «Под Linux Foundation» не проверено, оговорено в строке | 00-RELEASENOTES redis 8.12.2 и valkey 9.2.2; LICENSE.txt redis; COPYING valkey |
| **php** | подтверждено. Поправлено: Symfony 8 требует PHP ≥ 8.4.1, Laravel 13 в CI проверяется и на 8.6 | php.net: «PHP 8.6.0 Released» 19.11.2026; packagist (laravel, symfony, composer, phpstan); tests.yml laravel 13.x |
| **java** (Spring Boot) | поправлено. 4.2.0 подтверждён постом spring.io. Совместим до Java **27** (было «до 26»). Temurin убран (adoptium.net закрыт) | spring.io/blog/2026/11/19/spring-boot-4-2-0-available-now; system-requirements.adoc в теге v4.2.0; дорожная карта Oracle Java SE |
| **cpp** (C++26) | поправлено. C++26 только экспериментально: GCC 16 «highly experimental», Clang «Partial» без рефлексии и контрактов, у MSVC таблицы нет. C++23 тоже поддержан не до конца. Публикация в ISO **не проверена** | invoke.texi и standards.texi в теге GCC 16.1.0; cxx_status.html llvm; таблица соответствия MSVC на learn.microsoft.com |
| **supabase** (ключи) | поправлено. Отключение anon и service_role — «early 2027» (не «конец 2026»). Проекты с 01.11.2025 не получают старые ключи. Точного дня нет | supabase.com/docs/guides/api/api-keys (обновлена 18.11.2026); migrating-to-new-api-keys |
| **telegram-bot** (Bot API) | подтверждено: 10.5 от 22.11.2026; «10.3» было по устаревшей копии. Пометки сняты | core.telegram.org/bots/api-changelog; aiogram 3.34.0 и grammy 1.48.0 в реестрах |
| **static-site** (Hugo) | поправлено: Hugo **0.172.2** (тег 12.12.2026), совпадает с hugo-bin. Образ с 0.165.0 устарел | git-теги gohugoio/hugo; registry.npmjs.org/hugo-bin |
| **jwt-python** (13.11) | подтверждено, добавлена версия pyjwt 2.15.1. У python-jose 3.5.0 уязвимость CVE-2026-85394 без исправления. PR mealie заменён первичными источниками | исходник учебника FastAPI oauth2-jwt.md; PyPI JSON pyjwt и python-jose |
| **password-hash-python** (13.11) | поправлено: **passlib ожил**. Имя на PyPI занял форк notypecheck/passlib, 1.9.5–1.9.6 вышли в ноябре–декабре 2026. Фраза «без выпусков с 2020» неверна | PyPI JSON passlib; README notypecheck/passlib; учебник FastAPI (pwdlib[argon2]) |
| **recipe-html-parse** (13.11) | подтверждено, добавлена версия 15.14.0. «Режим для незнакомых сайтов» не нашёлся в README — формулировка смягчена | README recipe-scrapers; PyPI JSON |
| **task-queue-async-python-small** (13.11) | подтверждено. Вторичный encore.dev заменён README arq («maintenance only mode»). Дата «с октября 2025» не проверена и убрана | README arq и procrastinate; PyPI JSON |
| **llm-agent-loop-python** (13.11) | подтверждено, добавлены версии pydantic-ai 2.81.0. Ссылки pydantic.dev и openrouter заменены документацией из репозитория | pydantic-ai docs/agent.md, output.md (коммит a710693); PyPI |
| **llm-tracing-small** (13.11) | подтверждено и дополнено. Logfire Personal бесплатен, 10 млн событий в месяц. Облачный Langfuse Hobby бесплатен, 50 тыс. единиц. «Не проверено» снято | logfire-costs.md (pydantic/logfire); PricingTable.tsx и architecture-description-v3.mdx (langfuse-docs) |
| **llm-agent** (дубль) | подтверждено, все версии и id моделей сходятся. Решение по дублю — **развести** | platform.claude.com models/overview; code.claude.com agent-sdk/overview; PyPI/npm |
| **background-jobs** (дубль) | подтверждено; River теперь и на SQLite. Решение по дублю — **развести** | README river и solid_queue; npm bullmq; rubygems |
| **auth-login** (попутно) | поправлено одно утверждение: «passlib не работает на 3.13+» верно только для исходного 1.7.4. Остальное в строке не перепроверялось | PyPI JSON passlib: форк поддерживает Python 3.10–3.15 |
| **haiku-captions** (решение) | подтверждено. Уточнено: запрос длиннее 100 тыс. токенов стоит $0,50/$2,50, пакетный режим — $0,05/$0,25. prices.json сходится со страницей | platform.claude.com/docs/en/about-claude/pricing |
| **bigquery-free-limits** (решение) | цены подтверждены: $6,25/ТиБ, 1 ТиБ и 10 ГиБ бесплатно, песочница без карты. Условия песочницы (60 дней, без DML) **не перепроверены**: docs.cloud.google.com закрыт. Поэтому `checked` оставлен 2026-11-17 | cloud.google.com/bigquery/pricing |
| **python-stt-mac** (решение, 13.11) | подтверждено: новых выпусков нет, репозитории живы (коммиты 2025-12 и 2026-11) | PyPI JSON mlx-whisper и faster-whisper; mlx-examples и faster-whisper на GitHub |

## Дубли — решение

Развести, не сливать. Общая строка — выбор для любого языка; частная — узкий случай, и в ней есть то, чего нет в общей.
- `llm-agent` — агент на Claude (Claude API или Agent SDK). `llm-agent-loop-python` — цикл на Python, не привязанный к поставщику модели, со схемой ответа.
- `background-jobs` — очередь для любого языка. `task-queue-async-python-small` — асинхронный Python с Postgres; arq снят.
- Каждая строка теперь ссылается на парную в поле `not_when`.

## Не тронуто
- `etalon/sources.json` — это источники Радара (Telegram, GitHub, Reddit). В перепроверке они не участвовали, счётчики `checked`/`confirmed` менять нечем.
- `etalon/prices.json` — сверен, расхождений нет.

## Осталось не проверено
1. Публикация C++26 в ISO: iso.org и open-std.org закрыты.
2. Условия песочницы BigQuery.
3. Valkey под Linux Foundation.
4. Официальная запись Laravel о поддержке PHP 8.6.
5. Сроки поддержки Temurin.
6. Точная дата отключения старых ключей Supabase: официально только «early 2027».
7. Статус Jekyll.

## Заметили по дороге
- `fresh.py` помечает passlib 1.9.x как «заменён» по строке auth-login, хотя пакет снова выпускается. Скрипт в эту задачу не входит.
- Страница redis.io/downloads отстаёт: показывает 8.10 при вышедшем 8.12.2.
- Procrastinate в README ищет дополнительных мейнтейнеров — риск для опоры.
