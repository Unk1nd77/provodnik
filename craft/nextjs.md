---
id: nextjs
вид: основа
применяется: files=next.config.js,next.config.mjs,next.config.ts,proxy.ts,proxy.js; deps=npm:next; code=from ['"]next/|^['"]use client['"]|^['"]use server['"]
покрывает: npm:next, npm:eslint-config-next, npm:server-only
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://nextjs.org/docs/app/getting-started/installation https://nextjs.org/docs/app/getting-started/caching https://nextjs.org/docs/app/guides/data-security https://nextjs.org/docs/app/guides/environment-variables https://nextjs.org/docs/app/guides/upgrading/version-16 https://nextjs.org/docs/app/api-reference/config/eslint https://nextjs.org/docs/app/api-reference/file-conventions/proxy https://nextjs.org/docs/app/api-reference/functions/updateTag https://nextjs.org/docs/app/api-reference/functions/after
проверки: npx --no-install eslint . || ! grep -q "next lint" package.json || ! grep -rInE "NEXT_PUBLIC_[A-Z0-9_]*(SECRET|PASSWORD|PRIVATE|SERVICE_ROLE)" --exclude-dir=node_modules --exclude-dir=.next --exclude-dir=.git .
---
# Основа: приложение на Next.js (App Router)

Сверено с nextjs.org/docs (Next.js 16.5.1). См. `react`, `typescript`, `vercel`.

## Коротко

- Старт: `npx create-next-app@latest <имя> --yes` (TS, ESLint, Tailwind, App Router, Cache Components). Только `app/`, не Pages.
- Компоненты серверные по умолчанию. `'use client'` — только в листовых интерактивных файлах. Данные — на сервере, независимые запросы параллельно.
- Server Action — публичный POST: в КАЖДОМ проверять ввод (схемой) и права на объект. БД — в модуле с `import 'server-only'`.
- Кэш: `cacheComponents: true` (+ `partialPrefetching: true`), `'use cache'` + `cacheLife(...)`; свежие данные — в `<Suspense>`. После изменения — `updateTag`/`revalidateTag(tag, 'max')`.
- Секреты — без `NEXT_PUBLIC_` (такие вшиваются в бандл при сборке). `.env*.local` — не в гите.
- Next 16: `middleware` → `proxy.ts`; `next lint` удалён — `eslint .`; `params`, `cookies()` — асинхронные.
- Готово, когда: `eslint .` и `next build` чисто, в каждом действии проверка прав.

## Устройство

```
app/layout.tsx page.tsx         # серверные; metadata, next/font
app/loading.tsx error.tsx not-found.tsx
app/<раздел>/[id]/page.tsx      # params: Promise<{ id: string }>
app/api/<что>/route.ts          # для внешних клиентов и вебхуков
app/_components/Like.tsx        # 'use client' — лист
lib/dal.ts      # import 'server-only'; запросы + проверка прав
lib/actions.ts  # 'use server'; тонкие: проверка → dal → updateTag
```

- Изменения — Server Actions из `<form action>`; ошибки валидации — значением в `useActionState`, `error.tsx` — для непредвиденного.
- `'use cache'` — на функции данных или компоненте, с `cacheLife('hours')` и `cacheTag('posts')`. `cookies()`, `headers()`, `searchParams` внутри `'use cache'` нельзя — читать снаружи и передавать аргументом (или `'use cache: private'`); компонент с ними — в `<Suspense>`. Без `cacheComponents` — «предыдущая модель» (`revalidate`, `force-cache`).
- `updateTag` — только в Server Action (сразу видно своё); `revalidateTag(tag, 'max')` — фоновое обновление.
- `next/image` (внешние — `images.remotePatterns`), `next/font`, `metadata`/`generateMetadata` вместо `<head>`.
- После ответа (журнал, аналитика) — `after()` из `next/server`: без повторов, в пределах `maxDuration`.
- `proxy.ts` (только Node.js) — редиректы, переписывания, заголовки, быстрая проверка cookie; права всё равно проверять в каждом действии.
- ESLint: `eslint-config-next/core-web-vitals` (+ `/typescript`) в `eslint.config.mjs`; `"lint": "eslint ."`.

## Запрещено

- Server Action без проверки сессии и владения; `formData`, `params`, `searchParams` без схемы.
- Ключи, пароли, `service_role` в `NEXT_PUBLIC_*`; серверный модуль (БД, секреты) в файле с `'use client'`.
- `'use client'` на `layout`/`page` «чтобы заработало».
- Серверный компонент ходит `fetch('/api/...')` в свой же Route Handler; в клиентский — целые записи БД.
- `<img>`, `<a>` на свои страницы вместо `next/image`, `next/link`; `middleware.ts` в новом коде.

## Частые ошибки

- `await` независимых запросов подряд — водопад; `Promise.all` или `<Suspense>`.
- `NEXT_PUBLIC_*` поменяли после сборки — значение уже вшито, нужна пересборка.
- Ждут, что `next build` проверит линт — в 16 не проверяет.
- `next build` дописывает `tsconfig.json` (include, plugins): правку закоммитить, а не считать порчей проверки.

## Готово, когда

- `npx eslint .` чисто, в `package.json` нет `next lint` (проверки машиной);
- `npx next build` проходит;
- каждое действие проверяет ввод и права, данные — через `server-only`-модуль;
- нет секретов в `NEXT_PUBLIC_*`, есть `.env.example`;
- у разделов есть `loading`/`error`/`not-found`, у страниц — `metadata`.
