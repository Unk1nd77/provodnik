---
id: browser-extension
вид: рецепт
применяется: deps=npm:wxt,npm:plasmo,npm:webextension-polyfill,npm:@crxjs/vite-plugin,npm:@types/chrome; code=chrome\.runtime\.|browser\.runtime\.|chrome\.scripting\.|"manifest_version"
покрывает: npm:wxt, npm:plasmo, npm:webextension-polyfill, npm:@types/chrome
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://developer.chrome.com/docs/extensions/reference/manifest/content-security-policy https://developer.chrome.com/docs/extensions/develop/migrate/remote-hosted-code https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/events https://developer.chrome.com/docs/extensions/develop/concepts/activeTab https://developer.chrome.com/docs/extensions/develop/concepts/network-requests https://developer.chrome.com/docs/extensions/reference/api/storage https://developer.chrome.com/docs/webstore/cws-dashboard-privacy https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/Content_Security_Policy
проверки: ! grep -rInE "unsafe-eval|unsafe-inline" --include=manifest.json --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rIn "<all_urls>" --include=manifest.json --exclude-dir=node_modules --exclude-dir=.git .
---
# Рецепт: расширение браузера

Основы — `typescript`, `react` (если интерфейс на нём). Сервер расширения — `http-api`, вход — `auth-login`.

## Коротко

- Манифест **версии 3**. Каркас (WXT, Plasmo) — если нужна сборка под несколько браузеров и перезагрузка при разработке; выбор — карточкой решения.
- Права — минимальные: `activeTab` вместо доступа ко всем сайтам; доступ к сайтам (`host_permissions`) — точными шаблонами; редкие возможности — в `optional_permissions`/`optional_host_permissions` и запрашиваются при нужде. `<all_urls>` — только со словом владельца.
- Весь код — в пакете: удалённый JS/WASM, `eval`, встроенные скрипты запрещены (CSP MV3 по умолчанию `script-src 'self'; object-src 'self'`). Ослабить сильнее `'wasm-unsafe-eval'` нельзя — расширение не установится; удалённый код — отказ в Chrome Web Store.
- Скрипт на странице (content script) работает в изолированном мире, но **страница ему враг**: данные со страницы и из `postMessage` — недоверенный ввод.
- Фоновая часть в MV3 — сервис-воркер: останавливается через 30 с простоя, глобальные переменные теряются. Состояние — в `storage`, таймеры — `alarms` (от 30 с, Chrome 120+).
- Секретов в расширении нет: код читается любым пользователем.
- Готово, когда: расширение собирается, загружается «распакованным» без ошибок, права в манифесте объяснены в README.

## Устройство

```
всплывающее окно / страница настроек ─┐
                                      ├─ сообщения ⇄ фоновый сервис-воркер ⇄ storage, сеть, API браузера
скрипт на странице (изолированный) ───┘          (проверка отправителя и формы сообщения)
```

- **Фоновая часть** — единственное место с сетью к своему серверу и с правами; скрипт на странице просит её сообщением.
- **Сообщения** (`runtime.sendMessage`, порты `runtime.connect`): у каждого — тип и схема; приёмник проверяет `sender` (своё ли расширение, какая вкладка) и форму данных; ответ — только нужное.
- **Скрипт на странице**: читает и меняет DOM, но в мире `ISOLATED` (по умолчанию) не видит переменных страницы; мир `MAIN` видит, но и страница видит его — без нужды не брать. Вставка текста — `textContent`, не `innerHTML`. Его запросы идут от имени страницы и подчиняются её CORS даже при `host_permissions` — сеть через фоновую часть.
- **Внедрение по требованию** — `scripting.executeScript` с `activeTab` + `scripting` вместо постоянного скрипта на всех сайтах: `activeTab` не даёт предупреждения при установке, доступ к вкладке — после действия пользователя (кнопка, меню, горячая клавиша) и до ухода со страницы.
- **Хранение**: `storage.local` (10 МБ, больше — `unlimitedStorage`) для данных; `storage.sync` — мелкие настройки (≈100 КБ, 8 КБ на ключ, 120 записей в минуту); `storage.session` — в памяти, до 10 МБ, скрипту на странице по умолчанию недоступно — для токенов.
- **Сервис-воркер**: подписки на события — синхронно на верхнем уровне файла; после пробуждения состояние берётся из `storage`. Одно событие дольше 5 минут и `fetch` без ответа дольше 30 с — воркер остановят.
- **Сборка**: один исходник, манифесты под Chrome и Firefox; версии поднимаются при каждой публикации.

## Запрещено

- Загружать и исполнять код с сервера (включая «конфиг», который содержит скрипт).
- Обработчик `postMessage` от страницы, который исполняет или передаёт дальше полученное без проверки.
- Широкие права «на будущее»: Chrome Web Store требует обоснование каждого права (вкладка Privacy), пользователи видят предупреждение.
- Ключи API в коде расширения.
- `'unsafe-eval'` и `'unsafe-inline'` в CSP расширения (для WebAssembly есть отдельный `'wasm-unsafe-eval'`).

## Частые ошибки

- Состояние в глобальной переменной сервис-воркера пропадает через 30 с простоя.
- Обработчик события зарегистрирован асинхронно — событие, разбудившее воркер, теряется.
- Ожидание, что скрипт на странице видит функции сайта — он в изолированном мире.
- Скрипт не внедряется на служебные страницы (`chrome://`, магазин) и по умолчанию в `about:blank`/`data:` (`match_about_blank`, `match_origin_as_fallback` — false) — это норма, обработай отсутствие.
- В Firefox CSP MV3 по умолчанию содержит `upgrade-insecure-requests`: `http:`/`ws:` повышаются до `https:`/`wss:` — локальный сервер без TLS «не отвечает». В Chrome такого умолчания нет; для `http:` нужен отдельный шаблон в `host_permissions`.

## Готово, когда

- манифест MV3, CSP без `unsafe-*`, каждое право объяснено в README (проверка в шапке);
- приёмники сообщений проверяют отправителя и схему (тесты логики без браузера);
- расширение загружается распакованным без ошибок в консоли воркера, переживает засыпание воркера;
- сборки для целевых браузеров — одной командой.
