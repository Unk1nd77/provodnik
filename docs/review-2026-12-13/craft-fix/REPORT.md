# Перепроверка 5 записей крафта по первоисточникам — 2026-12-13

Исходники: `origin/claude/great-einstein-wbstpu:craft/vercel.md`, `origin/claude/sleepy-lovelace-iz2hw9:craft/{telegram-bot,payments,email-sending,browser-extension}.md`.
Исправленные записи лежат рядом в этой папке. Длина считалась в символах (python `len`): все записи ≤6 000, «Коротко» ≤1 200.
Статус оставлен «черновик — в прогоне не проверено». В репозитории ничего не менялось.

## vercel
Открыто: vercel.com/docs — region, duration, fluid-compute, deployment-protection, vercel-authentication, environment-variables, cli/env, vercel-functions-package, vercel-ts, cdn-cache, cache-control-headers, functions memory, cli/logs, cli/domains.

Было → стало:
- Спорный вопрос «может ли Hobby выбрать регион» → **может**: регион задаётся через `regions` или настройки, но на Hobby он один (Pro — 5, Enterprise — все; превышение лимита ломает выкладку до сборки). Источник: /functions/configuring-functions/region.
- Спорный вопрос «защищены ли превью по умолчанию» → **да**: «New projects start with Standard Protection and Vercel Authentication» (закрыто всё, кроме продакшен-доменов). Источник: /deployment-protection/…/vercel-authentication. Добавил строку в «Коротко», в «Запрещено» и ошибку про `VERCEL_URL`.
- «При Fluid память — только в настройках проекта» → память **вообще не задаётся в vercel.json** (с Fluid и без), Pro/Enterprise — настройки или `vercel project update --function-cpu`, Hobby — всегда 2 ГБ. Источник: /functions/configuring-functions/memory.
- `vercel.ts`: импорт уточнён — `@vercel/config/v1` (было без `/v1`). Источник: /project-configuration/vercel-ts.
- `env pull`: «значение типа секрет не читается — будет заглушка» → уточнено: pull сливает значения с существующим файлом и сохраняет локальное значение Secret, а заглушку пишет только при его отсутствии. Secret — тип по умолчанию для Production и Preview в CLI. `--git-branch` требует CLI ≥ 64.6.0; есть `vercel env run`. Источник: /cli/env.
- Тайм-ауты: добавлено, что Fluid включён по умолчанию с 23.04.2025, умолчание 300 с на всех тарифах, и есть расширенный предел до 1 800 с (Pro/Enterprise, бета, задаётся только на функцию). Источник: /functions/configuring-functions/duration.
- Предупреждение «сайт закрыт сетью» убрано из статуса.

Подтвердилось: умолчание `iad1`; потолки Hobby 300 с и Pro/Enterprise 800 с; порядок код → vercel.json → панель; `waitUntil` делит `maxDuration`, а незавершённое отменяется; для Next 15.1+ рекомендован `after()`; CDN кэширует только с `s-maxage`, есть `Vercel-CDN-Cache-Control` и `x-vercel-cache`; правило «только один из `vercel.json`/`vercel.ts`»; `vercel domains add <домен> <проект>`; у `vercel logs` есть `--environment/--since/--query` (CLI ≥ 64); переменные действуют только на новые выкладки.

Не разрешено: сама документация противоречит себе — на странице регионов у Pro «5 regions», в таблице Fluid «Up to 3». В записи это помечено как противоречие.

## telegram-bot
Открыто: core.telegram.org/bots/api (Bot API 10.5 от 22.11.2026), core.telegram.org/bots/faq. Ссылки на вики PTB заменены официальными.

Было → стало:
- Лимиты «≈30/с всего, ≈20/мин в группу» → подтверждены и дополнены третьим: в один чат — не чаще 1 сообщения в секунду (FAQ).
- `allow_paid_broadcast` «обходит лимит за деньги» → конкретно: до 1 000 сообщений в секунду, 0,1 Star за каждое сообщение сверх 30/с, списание с баланса бота. По FAQ для платной рассылки нужно ≥100 000 Stars на балансе и ≥100 000 активных за месяц (API, FAQ).
- 429 «ждать RetryAfter» → поле `parameters.retry_after` (API, ResponseParameters).
- `secret_token`: добавлен формат (1–256 знаков `A-Za-z0-9_-`) и имя заголовка `X-Telegram-Bot-Api-Secret-Token`.
- Самоподписанный сертификат: добавлено, что его загружают через `certificate` файлом, а не строкой, CN должен точно совпадать с доменом, а wildcard может не работать (FAQ).
- Свой сервер: «загрузка до 2000 МБ» → скачивание без предела, отправка до 2 000 МБ, вебхук по HTTP, на любом порту и локальном IP. Добавлены облачные пределы: скачивание 20 МБ, отправка 50 МБ. После `logOut` вернуться в облако можно не раньше чем через 10 минут.
- Добавлено: `callback_data` — 1–64 байта; id пользователя бывает до 52 бит, хранить в 64-битном типе; обновления хранятся не дольше 24 часов; `drop_pending_updates`.

Подтвердилось: порты 443/80/88/8443; `getUpdates` не работает при установленном вебхуке; `getWebhookInfo`; `logOut` перед переходом на свой сервер.

Не удалось открыть: — (всё открылось).

## payments
Открыто: docs.stripe.com/webhooks, /checkout/fulfillment (full page), /api/idempotent_requests, /error-low-level, /keys-best-practices; README stripe-node (maxNetworkRetries).

Было → стало:
- **Главная поправка.** «Выдача только по вебхуку; страница “успех” только показывает статус», а в «Запрещено» — «выдача по редиректу» → Stripe требует вебхук, но **рекомендует вызывать ту же функцию выдачи и со страницы успеха**: по `session_id`, запросив сессию у Stripe и проверив `payment_status`. Поэтому выдача должна быть идемпотентной, в том числе при параллельном вызове. Запрет переписан: «выдача по параметру URL без запроса сессии у провайдера» и «выдача без вебхука».
- Ключ идемпотентности: «SDK ставит сам» → SDK ставит его только для своих повторов. Между вызовами и после перезапуска нужен свой сохранённый ключ. Ключ — до 255 знаков, хранится ≥24 ч; тот же ключ с другими параметрами даёт ошибку.
- Добавлено: повторы — до 3 суток в боевом режиме и 3 раза за несколько часов в песочнице; 3xx считается сбоем; отвечать 2xx до сложной логики; допуск по времени в SDK — 5 минут, `0` отключает защиту; исключить маршрут вебхука из CSRF; секрет свой у каждого эндпоинта и режима.
- Добавлено: события Checkout `checkout.session.completed` и `async_payment_succeeded/failed`; Checkout ждёт ответа вебхука до 10 с перед редиректом.
- Добавлено: новые эндпоинты — это «event destinations»; Stripe рекомендует thin-события (`parse_event_notification`), для них нужен отдельный эндпоинт.
- Источники: README заменены документацией Stripe.

Подтвердилось: подпись по сырому телу; повторы и неупорядоченность; журнал id событий; объект брать из API; ограниченные ключи; ключей нет в коде.

Не проверялось (вне Stripe): Paddle, Lemon Squeezy, ЮKassa — в записи они только перечислены, фактов о них нет.

## email-sending
Открыто: support.google.com/a/answer/81126 (требования к отправителям), /a/answer/14229414 (FAQ), senders.yahooinc.com/best-practices, rfc-editor.org/rfc/rfc8058 (+ .txt), support.microsoft.com (NDR 550 5.7.515).

Было → стало:
- «Страницы требований не открылись, сверить» → сверено и вписано:
  - массовый отправитель — от 5 000 писем в день (Gmail, Yahoo, Outlook);
  - SPF + DKIM + DMARC, `p=none` допустим, но DMARC должен проходить с выравниванием «От»; DKIM ≥1024 бит, лучше 2048;
  - one-click по RFC 8058 плюс видимая ссылка в теле; исполнить отписку за 48 ч (Gmail) или 2 дня (Yahoo);
  - спам ниже 0,1%, никогда не 0,3%;
  - TLS и PTR; RFC 5322: один `Message-ID`, заголовки без повторов;
  - с ноября 2025 Gmail усиливает проверку вплоть до отклонения писем; Outlook отклоняет с кодом 550 5.7.515.
- Детали RFC 8058: в `List-Unsubscribe` ровно один HTTPS URI; `List-Unsubscribe-Post: List-Unsubscribe=One-Click`; оба заголовка под подписью DKIM; POST приходит без cookie и авторизации; редирект запрещён. GET-ссылка ведёт на страницу подтверждения — так сделано из-за автоматических переходов антиспама, это мотив самого RFC (§1).
- Служебные письма: one-click им не обязателен (FAQ Gmail: только маркетинговые); рекламу в них не подмешивать.
- «Минимум TLS 1.2» для SMTP — в первоисточниках не нашёл. Заменено на «TLS обязателен (Gmail)».

Подтвердилось: SPF/DKIM/DMARC, адрес «От» на своём домене, отписка.

Не открывал: документацию сервисов доставки (Postmark, SES и т. п.) — в записи нет их чисел.

## browser-extension
Открыто: developer.chrome.com — manifest/content-security-policy, migrate/remote-hosted-code, service-workers/lifecycle и events, activeTab, network-requests, api/storage, manifest/content-scripts, declare-permissions, webstore/cws-dashboard-privacy; MDN CSP (raw с GitHub).

Было → стало:
- **Ошибка.** «`http:`/`ws:` в MV3 автоматически повышаются до https» → это верно **только для Firefox**: там CSP MV3 по умолчанию содержит `upgrade-insecure-requests` (MDN). В Chrome такого умолчания нет (CSP по умолчанию — `script-src 'self'; object-src 'self'`), а для `http:` нужен отдельный шаблон в `host_permissions`.
- CSP: «`script-src 'self'`» → по умолчанию `script-src 'self'; object-src 'self'`. Ослабить сильнее, чем `'wasm-unsafe-eval'`, нельзя — расширение не установится. Удалённый JS/WASM — отказ в Chrome Web Store («Blue Argon»).
- «Засыпает» → конкретно: остановка через 30 с простоя; событие дольше 5 мин или `fetch` без ответа дольше 30 с — тоже остановка; `alarms` — от 30 с (Chrome 120+).
- Скрипт на странице: добавлены миры `ISOLATED` (по умолчанию) и `MAIN` и риск `MAIN`. Запросы со страницы подчиняются её CORS даже при `host_permissions`.
- `activeTab`: не даёт предупреждения при установке; доступ — по действию пользователя и до ухода со страницы; с `executeScript` нужен ещё `scripting`.
- Хранение: добавлены квоты — local 10 МБ, sync ≈100 КБ / 8 КБ на ключ / 120 записей в минуту, session 10 МБ в памяти, скрипту на странице по умолчанию недоступен. Токены — в `storage.session`, а не «с коротким сроком».
- `about:blank`/`data:`: уточнено, что внедрение выключено по умолчанию флагами `match_about_blank`/`match_origin_as_fallback`.
- «Каталог требует объяснить каждое право» → подтверждено (вкладка Privacy в CWS) и уточнено.

Подтвердилось: MV3; запрет `eval`/удалённого кода; синхронная регистрация слушателей на верхнем уровне; потеря глобальных переменных; `optional_permissions`/`optional_host_permissions`.

Не подтверждено первоисточником: `new Function` прямо не назван на странице про remote hosted code. Он подпадает под запрет «string evaluation» в CSP, поэтому оставлен в общей формулировке.
