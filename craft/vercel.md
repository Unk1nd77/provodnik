---
id: vercel
вид: основа
применяется: files=vercel.json,vercel.ts,.vercelignore; deps=npm:vercel,npm:@vercel/functions,npm:@vercel/config; code=from ['"]@vercel/functions|from ['"]@vercel/config
покрывает: npm:vercel, npm:@vercel/functions, npm:@vercel/config
проверено: 2026-12-12
статус: черновик — в прогоне не проверено; страницы vercel.com прочитаны только в выдаче поиска (сайт закрыт сетью), перепроверить
источники: https://vercel.com/docs/environment-variables https://vercel.com/docs/cli/env https://vercel.com/docs/fluid-compute https://vercel.com/docs/functions/configuring-functions/duration https://vercel.com/docs/functions/configuring-functions/region https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package https://vercel.com/docs/project-configuration/vercel-ts https://vercel.com/docs/caching/cache-control-headers
проверки: ! git ls-files | grep -E "(^|/)\.vercel/|(^|/)\.env(\.[a-z]+)?\.local$" || ! ( test -f vercel.json && test -f vercel.ts ) || node -e "const f=require('fs');f.existsSync('vercel.json')&&JSON.parse(f.readFileSync('vercel.json','utf8'))"
---
# Основа: выкладка на Vercel

Сверено по vercel.com/docs (декабрь 2026). Приложение — по записи фреймворка (`nextjs`, `react`), база — `postgres`/`supabase`.

## Коротко

- Выкладка из Git: ветка продакшена (обычно `main`) → Production, другие ветки и PR → превью со своим адресом. `vercel --prod` руками — исключение.
- Переменные — в проекте Vercel, отдельно для Production, Preview, Development. Локально — `vercel env pull .env.local`. `.env*.local` и `.vercel/` — в `.gitignore`.
- Регион функций — рядом с БД (по умолчанию `iad1`): `"regions": ["fra1"]` или настройки проекта.
- Функции на Fluid compute (по умолчанию у новых проектов): тайм-аут 300 с; больше — `maxDuration` в коде маршрута.
- После ответа — `waitUntil` из `@vercel/functions` (в Next — `after()`), в том же тайм-ауте. Обязательное и с повторами — очередь.
- Конфиг минимальный: нет нужды — нет файла; иначе один `vercel.json` или `vercel.ts`.
- Готово, когда: в гите нет `.vercel/` и `.env*.local`, превью ветки открывается, логи чистые.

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

- `vercel link` связывает папку с проектом (`.vercel/project.json`). После смены переменных — снова `vercel env pull .env.local`; значение типа «секрет» не читается — будет заглушка.
- Превью — значения из Preview, ветке можно дать свои (`--git-branch`). Боевые ключи и БД превью не отдавать.
- `vercel.ts` (`@vercel/config`) — когда конфиг считается кодом: `export const config: VercelConfig = {...}`, `routes.rewrite/redirect/cacheControl`, `deploymentEnv('KEY')`.
- Тайм-аут: код функции (в Next `export const maxDuration = 60`) → `vercel.json` → настройки проекта. Предел: Hobby 300 с, Pro/Enterprise 800 с. При Fluid память — только в настройках проекта.
- CDN-кэш ответа функции — только с `s-maxage` (`public, s-maxage=60, stale-while-revalidate=300`); один `max-age` не кэширует. Только для CDN Vercel — `Vercel-CDN-Cache-Control`. Проверять заголовок `x-vercel-cache`. В Next кэш и ISR — средствами Next (`nextjs`).
- Домены — `vercel domains add <домен> <проект>`; сертификат выпускается после проверки DNS.
- Логи — `vercel logs` (`--environment`, `--since`, `--query`).

## Запрещено

- `.vercel/`, `.env.local`, `.env.*.local` в гите; `VERCEL_TOKEN` в коде, конфиге, командах.
- Секреты в конфиге (`env` в `vercel.json`/`vercel.ts`) — только переменные проекта.
- Одни боевые ключи для Production и Preview.
- `vercel.json` и `vercel.ts` вместе; дублировать в конфиге то, что Vercel определяет сам.
- `waitUntil` для того, что нельзя потерять (оплата, важное письмо).

## Частые ошибки

- Поменяли переменную в панели и ждут эффекта — нужна новая выкладка (и `env pull` локально).
- `NEXT_PUBLIC_*` задан только в Production — превью собрано с пустым значением.
- Склонировали репозиторий с `.vercel/` — привязка не к тому проекту; удалить и `vercel link`.
- Ответ функции не кэшируется: есть `max-age`, нет `s-maxage`.
- Тайм-аут из-за хвоста `waitUntil` — он делит тот же `maxDuration`.

## Готово, когда

- в гите нет `.vercel/` и `.env*.local` (проверка машиной), есть `.env.example`;
- конфиг — не больше одного файла, `vercel.json` — валидный JSON (проверка машиной);
- переменные заданы во всех трёх средах, регион функций совпадает с регионом БД;
- превью ветки открывается, в `vercel logs` нет ошибок после выкладки.
