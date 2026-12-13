---
id: browser-extension
вид: рецепт
применяется: deps=npm:wxt,npm:plasmo,npm:webextension-polyfill,npm:@crxjs/vite-plugin,npm:@types/chrome; code=chrome\.runtime\.|browser\.runtime\.|chrome\.scripting\.|"manifest_version"
покрывает: npm:wxt, npm:plasmo, npm:webextension-polyfill, npm:@types/chrome
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://developer.chrome.com/docs/extensions/develop/concepts/service-workers/lifecycle https://developer.chrome.com/docs/extensions/develop/security-privacy/stay-secure https://developer.chrome.com/docs/extensions/develop/migrate/what-is-mv3 https://github.com/mdn/content/blob/main/files/en-us/mozilla/add-ons/webextensions/content_security_policy/index.md https://github.com/mdn/content/blob/main/files/en-us/mozilla/add-ons/webextensions/manifest.json/permissions/index.md https://github.com/mdn/content/blob/main/files/en-us/mozilla/add-ons/webextensions/content_scripts/index.md
проверки: ! grep -rInE "unsafe-eval|unsafe-inline" --include=manifest.json --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rIn "<all_urls>" --include=manifest.json --exclude-dir=node_modules --exclude-dir=.git .
---
# Рецепт: расширение браузера

Основы — `typescript`, `react` (если интерфейс на нём). Сервер расширения — `http-api`, вход — `auth-login`.

## Коротко

- Манифест **версии 3**. Каркас (WXT, Plasmo) — если нужна сборка под несколько браузеров и перезагрузка при разработке; выбор — карточкой решения.
- Права — минимальные: `activeTab` вместо доступа ко всем сайтам; доступ к сайтам (`host_permissions`) — точными шаблонами; редкие возможности — в `optional_permissions`/`optional_host_permissions` и запрашиваются при нужде. `<all_urls>` — только со словом владельца.
- Весь код — в пакете расширения: удалённые скрипты, `eval`, `new Function`, встроенные обработчики запрещены политикой (CSP MV3: `script-src 'self'`). Ослабление CSP ради чужих скриптов — отказ в каталоге.
- Скрипт на странице (content script) работает в изолированном мире, но **страница ему враг**: данные со страницы и из `postMessage` — недоверенный ввод.
- Фоновая часть в MV3 — сервис-воркер: Chrome гасит его после 30 с простоя, при запросе дольше 5 мин и ответе `fetch` дольше 30 с; глобальные переменные теряются. Состояние — в `storage`, таймеры — через `alarms`.
- Готово, когда: расширение собирается, загружается «распакованным» без ошибок, права в манифесте объяснены в README.

## Устройство

```
всплывающее окно / страница настроек ─┐
                                      ├─ сообщения ⇄ фоновый сервис-воркер ⇄ storage, сеть, API браузера
скрипт на странице (изолированный) ───┘          (проверка отправителя и формы сообщения)
```

- **Фоновая часть** — единственное место с сетью к своему серверу и с правами; скрипт на странице просит её сообщением.
- **Сообщения** (`runtime.sendMessage`, порты `runtime.connect`): внешние источники — только перечисленные в `externally_connectable`; у каждого сообщения — тип и схема; приёмник проверяет `sender` (своё ли расширение, какая вкладка) и форму данных; ответ — только нужное.
- **Скрипт на странице**: читает и меняет DOM, но не видит переменных страницы; вставка текста — через `textContent`, не `innerHTML`; в MV3 его запросы подчиняются CORS страницы.
- **Внедрение по требованию** — `scripting.executeScript` с `activeTab` вместо постоянного скрипта на всех сайтах.
- **Хранение**: `storage.local` для данных, `storage.sync` — только мелкие настройки; токены — с коротким сроком, не в `sync`.
- **Сервис-воркер**: подписки на события — синхронно на верхнем уровне файла; после пробуждения состояние берётся из `storage`.
- **Сборка**: один исходник, манифесты под Chrome и Firefox; версии поднимаются при каждой публикации.

## Запрещено

- Загружать и исполнять код с сервера (включая «конфиг», который содержит скрипт).
- Обработчик `postMessage` от страницы, который исполняет или передаёт дальше полученное без проверки.
- Широкие права «на будущее»: каталог требует объяснить каждое, пользователи видят предупреждение.
- Ключи API в коде расширения.
- `'unsafe-eval'` и `'unsafe-inline'` в CSP расширения (для WebAssembly есть отдельный `'wasm-unsafe-eval'`).

## Частые ошибки

- Состояние в глобальной переменной сервис-воркера пропадает через 30 секунд простоя.
- Обработчик события зарегистрирован асинхронно — событие, разбудившее воркер, теряется.
- Ожидание, что скрипт на странице видит функции сайта — он в изолированном мире.
- Скрипт не внедряется на служебные страницы и в `about:blank`/`data:` — это норма, обработай отсутствие.
- `http:` и `ws:` в MV3 автоматически повышаются до `https:`/`wss:` — локальный сервер без TLS «не отвечает».

## Готово, когда

- манифест MV3, CSP без `unsafe-*`, каждое право объяснено в README (проверка в шапке);
- приёмники сообщений проверяют отправителя и схему (тесты логики без браузера);
- расширение загружается распакованным без ошибок в консоли воркера, переживает засыпание воркера;
- сборки для целевых браузеров — одной командой.
