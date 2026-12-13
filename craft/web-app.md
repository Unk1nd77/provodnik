---
id: web-app
вид: рецепт
применяется: deps=npm:next,npm:nuxt,npm:@sveltejs/kit,npm:@remix-run/node,npm:react-router,pypi:django,npm:@angular/core,npm:vite; code=dangerouslySetInnerHTML|v-html=|mark_safe\(|autoescape off
покрывает: npm:next, npm:nuxt, npm:@sveltejs/kit, pypi:django
проверено: 2026-12-12
статус: проверено в прогоне 2026-12-13 (веб-приложение TS/React/Tailwind, только клиентская часть SPA) — docs/runs/craft/2026-12-13-B.md
источники: https://github.com/OWASP/CheatSheetSeries/blob/master/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.md https://github.com/OWASP/CheatSheetSeries/blob/master/cheatsheets/Content_Security_Policy_Cheat_Sheet.md https://github.com/OWASP/CheatSheetSeries/blob/master/cheatsheets/Session_Management_Cheat_Sheet.md https://github.com/OWASP/CheatSheetSeries/blob/master/cheatsheets/Authorization_Cheat_Sheet.md
проверки: ! grep -rInE "@csrf_exempt|csrf *: *false|WTF_CSRF_ENABLED *= *False" --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=route .
---
# Рецепт: веб-приложение

Основы — `react`, `nextjs`, `typescript`, `python` и др.; данные — `postgres`; сессии и кэш — `redis`; выкладка — `docker`. Вход — рецепт `auth-login`, API для других клиентов — `http-api`, файлы — `file-upload`, админка — `admin-panel`.

## Коротко

- Каркас выбирай по команде и задаче: много интерактива — React/Next, Svelte/SvelteKit, Vue/Nuxt; формы и данные, мало интерактива — серверные шаблоны (Django, Rails, Laravel). Выбор — карточкой решения.
- Вывод пользовательских данных — только через экранирование шаблонизатора. Обход (`dangerouslySetInnerHTML`, `v-html`, `|safe`, `mark_safe`, `innerHTML`) — только для очищенного HTML (санитайзер со списком разрешённых тегов).
- Изменение состояния — только не-GET запросами и с защитой от CSRF: встроенная в каркас, иначе токен; плюс `SameSite` у куки.
- Права — на сервере, на каждом запросе и объекте. Скрытая кнопка в интерфейсе — не защита.
- CSP заголовком, строгая: `script-src 'nonce-…' 'strict-dynamic'; object-src 'none'; base-uri 'none'`, без `'unsafe-inline'`.
- Секреты — только на сервере. Переменные с префиксом `NEXT_PUBLIC_`, `VITE_`, `PUBLIC_` видны всем.
- Готово, когда: тесты на чужой объект, CSRF и XSS-ввод зелёные, страницы работают без ошибок в консоли.

## Устройство

```
браузер → маршруты и страницы → серверные действия / API → сервисы → хранилище
          (рендер, формы)        (проверка ввода, права)    (логика)
```

- **Граница клиент–сервер** видна в коде: что выполняется в браузере, а что на сервере. Код с секретом или запросом в базу не импортируется в клиентский.
- **Формы**: проверка на клиенте — для удобства, на сервере — обязательно и по той же схеме.
- **Сессия**: кука `HttpOnly; Secure; SameSite=Lax` (или `Strict`), лучше с префиксом `__Host-`; токены не в `localStorage`.
- **Состояние интерфейса**: серверные данные — через загрузку с кэшем (запросы каркаса или библиотека запросов), локальное — в компоненте. Одна правда на каждый кусок данных.
- **Ошибки**: страница ошибки без стека; сбой одной части экрана не валит всю страницу.
- **SPA без своего сервера** (Vite + чужой API): CSRF, сессии и права — на стороне API (`http-api`); в SPA — экранирование вывода, `fetch` с тайм-аутом и разбором ошибок (статус, не-JSON, вид данных), ошибка загрузки видна пользователю. Nonce негде взять: CSP для `dist/` — заголовком хостинга, `script-src 'self'` (Vite в сборке inline-скриптов не кладёт, в dev — кладёт, там CSP не ставить).
- **Заголовки**: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, CSP с `frame-ancestors`, `Referrer-Policy`.

## Запрещено

- Отключать CSRF-защиту ради «форма не отправляется».
- Строить HTML склейкой строк с пользовательским вводом.
- `eval`, `new Function`, строки в `setTimeout` — и `'unsafe-eval'` в CSP ради них.
- Хранить роль или права только на клиенте.
- Наивная «двойная кука» для CSRF без подписи; `Access-Control-Allow-Origin: *` вместе с учётными данными.
- Перенаправление по адресу из параметра без списка разрешённых.

## Частые ошибки

- Санитайзер есть, но вывод идёт мимо него в одном шаблоне — ищи все обходы экранирования поиском по проекту.
- Ссылки `javascript:` в пользовательских URL: проверяй схему (только `https:`, `http:`, `mailto:`).
- Серверное действие без проверки прав: в новых каркасах это обычная публичная точка входа.
- Кэш общих страниц отдаёт личные данные другому пользователю — личное с `Cache-Control: private` или `no-store`.
- После выхода сессия жива на сервере — выход должен её уничтожать.

## Готово, когда

- тест: строка `<script>alert(1)</script>` в каждом поле ввода выводится как текст;
- тест: изменение без CSRF-токена или с чужого сайта отклоняется (SPA без сервера — у API);
- тест: чужой объект недоступен по прямому адресу (SPA без сервера — у API);
- заголовки CSP и куки сессии проверены в ответе; сборка и тесты — по одной команде из README.
