---
id: vercel
вид: основа
применяется: files=vercel.json,vercel.ts,.vercelignore; deps=npm:vercel,npm:@vercel/functions,npm:@vercel/config; code=from ['"]@vercel/functions|from ['"]@vercel/config
покрывает: npm:vercel, npm:@vercel/functions, npm:@vercel/config
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://vercel.com/docs/functions/configuring-functions/region https://vercel.com/docs/functions/configuring-functions/duration https://vercel.com/docs/fluid-compute https://vercel.com/docs/deployment-protection https://vercel.com/docs/cli/env https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package https://vercel.com/docs/project-configuration/vercel-ts https://vercel.com/docs/caching/cdn-cache https://vercel.com/docs/cli/logs https://vercel.com/docs/limits 
проверки: ! git ls-files | grep -E "(^|/)\.vercel/|(^|/)\.env(\.[a-z]+)?\.local$" || ! ( test -f vercel.json && test -f vercel.ts ) || node -e "const f=require('fs');f.existsSync('vercel.json')&&JSON.parse(f.readFileSync('vercel.json','utf8'))"
---
# Основа: выкладка на Vercel

Приложение — по записи фреймворка (`nextjs`, `react`), база — `postgres`/`supabase`.

## Коротко

- Выкладка из Git: ветка продакшена (обычно `main`) → Production, другие ветки и PR → превью со своим адресом. `vercel --prod` руками — исключение.
- Превью закрыты по умолчанию (Standard Protection + вход Vercel у новых проектов). Не снимать.
- Переменные — в проекте, по средам Production/Preview/Development; локально `vercel env pull` (→ `.env.local`). `.env*.local`, `.vercel/` — в `.gitignore`.
- Регион функций — рядом с БД (по умолчанию `iad1`): `"regions": ["fra1"]`. Hobby — один регион, выбрать можно.
- Fluid compute (умолчание с 23.04.2025): тайм-аут 300 с; потолок Hobby 300, Pro 800 с.
- После ответа — `waitUntil` (`@vercel/functions`; Next ≥15.1 — `after()`), в том же тайм-ауте.
- Конфиг — не больше одного: `vercel.json` или `vercel.ts`.
- Готово: нет `.vercel/` и `.env*.local` в гите, превью открывается, логи чистые.

## Устройство

```
.gitignore     # .vercel  .env*.local
.env.example   # имена переменных без значений — в гит
vercel.json    # только то, что не выводится само (или vercel.ts)
```
```json
{ "regions": ["fra1"],
  "functions": { "api/report.ts": { "maxDuration": 120 } } }
```

- `vercel link` — привязка папки (`.vercel/`). После смены переменных — снова `vercel env pull` (сливает с файлом). Secret (умолчание CLI для Production/Preview) не читается — будет заглушка. Без файла — `vercel env run -- <команда>`.
- Превью — значения из Preview; ветке можно дать свои: `vercel env add NAME --environment preview --git-branch <ветка>` (CLI ≥ 64.6.0). Боевые ключи и БД превью не отдавать.
- `vercel.ts`: `import { routes, type VercelConfig } from '@vercel/config/v1'`; `export const config: VercelConfig = {...}`.
- Тайм-аут: код функции (в Next `export const maxDuration = 60`) → `vercel.json` → настройки проекта → умолчание Fluid. До 1800 с (Pro, бета) — только на функцию. Память в `vercel.json` не задаётся: Pro — настройки или `vercel project update --function-cpu`, Hobby — 2 ГБ.
- Регионов: Hobby 1, Pro 5, Enterprise все; лишние — выкладка падает до сборки. (Таблица на странице Fluid пишет у Pro «до 3» — устарела: страница лимитов `/docs/limits` ссылается на раздел лимитов страницы регионов, где 5.)
- CDN-кэш ответа функции — только с `s-maxage` (`public, s-maxage=60, stale-while-revalidate=300`); один `max-age` не кэширует. Только для CDN Vercel — `Vercel-CDN-Cache-Control`. Проверять `x-vercel-cache` (MISS → HIT/STALE). Мимо кэша: `set-cookie`, `Authorization`, `Vary: Cookie`.
- Домены — `vercel domains add <домен> <проект>`; DNS — `vercel domains verify`.
- Логи — `vercel logs` (CLI ≥ 64: `--environment`, `--since`, `--query 'level:error'`).

## Запрещено

- `.vercel/`, `.env.local`, `.env.*.local` в гите; `VERCEL_TOKEN` в коде, конфиге, командах.
- Секреты в конфиге (`env` в `vercel.json`/`vercel.ts`) — только переменные проекта, тип Secret.
- Одни боевые ключи для Production и Preview.
- `vercel.json` и `vercel.ts` вместе; дублировать в конфиге то, что Vercel определяет сам.
- Снимать защиту превью без слова владельца.
- `waitUntil` для того, что нельзя потерять (оплата, важное письмо).

## Частые ошибки

- Поменяли переменную в панели и ждут эффекта — действует только на новые выкладки (и `env pull` локально).
- `NEXT_PUBLIC_*` задан только в Production — превью собрано с пустым значением.
- Склонировали репозиторий с `.vercel/` — привязка не к тому проекту; удалить и `vercel link`.
- Ответ функции не кэшируется: есть `max-age`, нет `s-maxage`.
- Тайм-аут из-за хвоста `waitUntil` — он делит тот же `maxDuration`, незавершённое отменяется.
- Запрос к `VERCEL_URL` из кода упирается во вход Vercel — ходить относительным путём или на домен запроса.

## Готово, когда

- в гите нет `.vercel/` и `.env*.local` (проверка машиной), есть `.env.example`;
- конфиг — не больше одного файла, `vercel.json` — валидный JSON (проверка машиной);
- переменные заданы во всех трёх средах, регион функций совпадает с регионом БД;
- превью ветки открывается (за входом Vercel), в `vercel logs` нет ошибок после выкладки.
