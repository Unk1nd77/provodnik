---
id: vercel
вид: основа
применяется: files=vercel.json,vercel.toml,vercel.ts,.vercelignore; deps=npm:vercel,npm:@vercel/functions,npm:@vercel/config; code=from ['"]@vercel/functions|from ['"]@vercel/config
покрывает: npm:vercel, npm:@vercel/functions, npm:@vercel/config
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://vercel.com/docs/environment-variables https://vercel.com/docs/cli/env https://vercel.com/docs/deployment-protection https://vercel.com/docs/functions/configuring-functions/region https://vercel.com/docs/functions/configuring-functions/duration https://vercel.com/docs/fluid-compute https://vercel.com/docs/functions/functions-api-reference/vercel-functions-package https://vercel.com/docs/project-configuration https://vercel.com/docs/caching/cache-control-headers https://vercel.com/docs/git
проверки: ! git ls-files | grep -E "(^|/)\.vercel/|(^|/)\.env(\.[a-z]+)?\.local$" || test "$(ls vercel.json vercel.toml vercel.ts 2>/dev/null | wc -l)" -le 1 || node -e "const f=require('fs');f.existsSync('vercel.json')&&JSON.parse(f.readFileSync('vercel.json','utf8'))"
---
# Основа: выкладка на Vercel

Сверено с vercel.com/docs. Фреймворк — `nextjs`/`react`, база — `postgres`/`supabase`.

## Коротко

- Выкладка из Git: ветка продакшена (обычно `main`) → Production, остальные ветки и PR → превью. У новых проектов превью закрыты входом Vercel (Standard Protection), продакшен-домен открыт.
- Переменные — в проекте Vercel, отдельно для Production, Preview, Development; действуют только на новые выкладки. Локально — `vercel env pull` (в `.env.local`) или `vercel env run -- <команда>`.
- `.vercel/` и `.env*.local` — в `.gitignore`. Секреты не в `vercel.json`/`vercel.ts`.
- Регион функций — рядом с БД (по умолчанию `iad1`): `"regions": ["fra1"]` или настройки проекта. Hobby — один регион, несколько — Pro/Enterprise.
- Fluid compute (по умолчанию у новых проектов): тайм-аут 300 с; больше — `maxDuration` (Pro/Enterprise до 800 с).
- После ответа — `waitUntil` (в Next — `after()`), в том же тайм-ауте; важное — в очередь.
- Готово, когда: в гите нет `.vercel/` и `.env*.local`, конфиг один, превью открывается, логи чистые.

## Устройство

```json
{ "regions": ["fra1"],
  "functions": { "api/report.ts": { "maxDuration": 120 } } }
```

- `vercel link` пишет `.vercel/project.json`; в CI — `VERCEL_ORG_ID` + `VERCEL_PROJECT_ID`. В гит — `.env.example`.
- Переменная — Config или Secret (не читается; у CLI по умолчанию для Production/Preview). Вместо Secret `env pull` пишет заглушку.
- Ветке превью можно переопределить значения (`--git-branch <ветка>`).
- Защита: Standard Protection — всё, кроме продакшен-доменов; All Deployments — и их. Автотестам — Protection Bypass for Automation.
- Конфиг — один файл: `vercel.json`, `vercel.toml` или `vercel.ts` (`export const config: VercelConfig` из `@vercel/config/v1`, `routes.*`, `deploymentEnv('KEY')`).
- Тайм-аут: код (`export const maxDuration = 60`) → `vercel.json` → настройки проекта. Память при Fluid — только в настройках.
- Пул БД — `attachDatabasePool(pool)` из `@vercel/functions`.
- CDN-кэш функции: по умолчанию не кэшируется; нужен `s-maxage` (`max-age=0, s-maxage=86400`) или `Vercel-CDN-Cache-Control`; личное — `private`. Проверка — `x-vercel-cache`. В Next — средствами Next.
- Логи — `vercel logs --environment production --since 1h --query 'level:error'`.

## Запрещено

- `.vercel/`, `.env*.local` в гите; `VERCEL_TOKEN` в коде, конфиге, командах.
- Секреты в конфиге (`env` в `vercel.json`, текст в `vercel.ts`) — только переменные проекта.
- Одни боевые ключи для Production и Preview.
- Два файла конфига; дублировать то, что Vercel определяет сам.
- `waitUntil`/`after` для того, что нельзя потерять (оплата, важное письмо).

## Частые ошибки

- Поменяли переменную в панели и ждут эффекта — нужна новая выкладка (и `env pull` локально).
- `NEXT_PUBLIC_*` не задан для Preview — превью собрано с пустым значением.
- Тайм-аут из-за хвоста `waitUntil` — он делит тот же `maxDuration`, недоделанное отменяется.
- Вебхук или автотест не проходит на превью — это защита; нужен обход.

## Готово, когда

- в гите нет `.vercel/` и `.env*.local` (проверка машиной), есть `.env.example`;
- конфиг — не больше одного файла, `vercel.json` — валидный JSON (проверка машиной);
- переменные заданы во всех нужных средах, регион функций совпадает с регионом БД;
- превью ветки открывается, в `vercel logs` нет ошибок после выкладки.
