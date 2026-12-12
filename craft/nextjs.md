---
id: nextjs
вид: основа
применяется: files=next.config.js,next.config.mjs,next.config.ts,proxy.ts,proxy.js; deps=npm:next; code=from ['"]next/|^['"]use client['"]|^['"]use server['"]
покрывает: npm:next, npm:eslint-config-next, npm:server-only
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://github.com/vercel/next.js/blob/v16.5.1/docs/01-app/01-getting-started/08-caching.mdx https://github.com/vercel/next.js/blob/v16.5.1/docs/01-app/02-guides/data-security.mdx https://github.com/vercel/next.js/blob/v16.5.1/docs/01-app/02-guides/environment-variables.mdx https://github.com/vercel/next.js/blob/v16.5.1/docs/01-app/02-guides/upgrading/version-16.mdx https://github.com/vercel-labs/agent-skills/blob/main/skills/react-best-practices/SKILL.md
проверки: npx --no-install eslint . || npx --no-install next build || ! grep -q "next lint" package.json || ! grep -rInE "NEXT_PUBLIC_[A-Z0-9_]*(SECRET|PASSWORD|PRIVATE|SERVICE_ROLE)" --exclude-dir=node_modules --exclude-dir=.next --exclude-dir=.git .
---
# Основа: приложение на Next.js (App Router)

Сверено с документацией Next.js 16.5.1. React — `react`, язык — `typescript`, выкладка — `vercel`.

## Коротко

- Старт: `npx create-next-app@latest <имя> --yes` (TypeScript, ESLint, App Router, Cache Components). Только `app/`, не Pages.
- Компоненты серверные по умолчанию. `'use client'` — только в листовых интерактивных файлах. Данные — на сервере, независимые запросы параллельно.
- Server Action — публичный POST: в КАЖДОМ проверять ввод (схемой) и права на объект. БД — в модуле с `import 'server-only'`.
- Кэш: `cacheComponents: true`, `'use cache'` + `cacheLife(...)`; свежие данные — в `<Suspense>`. После изменения — `updateTag`/`revalidateTag(tag, 'max')`.
- Секреты — без `NEXT_PUBLIC_` (такие вшиваются в бандл при сборке). `.env*.local` — не в гите.
- Next 16: `middleware` → `proxy.ts`; `next lint` удалён — `eslint .`; `params`, `cookies()` — асинхронные.
- Готово, когда: `eslint .` и `next build` чисто, в каждом действии проверка прав.

## Устройство

```
app/layout.tsx page.tsx         # серверные; metadata, next/font
app/loading.tsx error.tsx not-found.tsx
app/<раздел>/[id]/page.tsx      # params: Promise<{ id: string }>
app/api/<что>/route.ts          # для внешних клиентов и вебхуков
app/_components/LikeButton.tsx  # 'use client' — маленький лист
lib/dal.ts      # import 'server-only'; запросы + проверка прав
lib/actions.ts  # 'use server'; тонкие: проверка → dal → updateTag
```

- Изменения — Server Actions из `<form action>`. Ожидаемые ошибки (валидация) — возвращать значением в `useActionState`, не бросать; `error.tsx` — для непредвиденного.
- `'use cache'` — на функции данных или компоненте, с `cacheLife('hours')` и `cacheTag('posts')`. `cookies()`, `headers()`, `searchParams` внутри кэша нельзя — читать снаружи и передавать аргументом; компонент с ними — в `<Suspense>`. `fetch` сам не кэшируется. Без `cacheComponents` — «предыдущая модель» (`revalidate`, `force-cache`).
- `updateTag` — только в Server Action (пользователь сразу видит своё); `revalidateTag(tag, 'max')` — обновление в фоне.
- `next/image` (внешние — `images.remotePatterns`), `next/font`, `export const metadata`/`generateMetadata` вместо `<head>` руками.
- После ответа (журнал, аналитика) — `after()` из `next/server`; долгое — `export const maxDuration`.
- `proxy.ts` — редиректы, переписывания, заголовки, быстрая проверка cookie; не авторизация и не данные.
- ESLint: `eslint-config-next/core-web-vitals` (+ `/typescript`) в `eslint.config.mjs`, скрипт `"lint": "eslint ."`.

## Запрещено

- Server Action без проверки сессии и владения; `formData`, `params`, `searchParams` без схемы.
- Ключи, пароли, `service_role` в `NEXT_PUBLIC_*`; серверный модуль (БД, секреты) в файле с `'use client'`.
- `'use client'` на `layout`/`page` «чтобы заработало» — вынести интерактив в лист.
- Серверный компонент ходит `fetch('/api/...')` в свой же Route Handler; в клиентский — целые записи БД.
- `<img>`, `<a>` на свои страницы вместо `next/image`, `next/link`; `middleware.ts` в новом коде.

## Частые ошибки

- Последовательные `await` независимых запросов — водопад; `Promise.all` или `<Suspense>`.
- Синхронный доступ к `params`/`searchParams`.
- `NEXT_PUBLIC_*` поменяли после сборки — значение уже вшито, нужна пересборка.
- Ждут, что `next build` проверит линт — в 16 не проверяет.

## Готово, когда

- `npx eslint .` и `npx next build` проходят, в `package.json` нет `next lint` (проверки машиной);
- каждое действие проверяет ввод и права, данные — через `server-only`-модуль;
- нет секретов в `NEXT_PUBLIC_*`, есть `.env.example`;
- у разделов есть `loading`/`error`/`not-found`, у страниц — `metadata`.
