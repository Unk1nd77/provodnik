---
id: cloudflare-workers
вид: основа
применяется: files=wrangler.toml,wrangler.json,wrangler.jsonc,.dev.vars*; deps=npm:wrangler,npm:@cloudflare/workers-types,npm:@cloudflare/vitest-plugin,npm:@cloudflare/vitest-pool-workers; code=satisfies ExportedHandler<|from ["']cloudflare:workers["']
покрывает: npm:wrangler, npm:@cloudflare/workers-types, npm:@cloudflare/vitest-plugin, npm:@cloudflare/vitest-pool-workers
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://developers.cloudflare.com/workers/best-practices/workers-best-practices/ https://developers.cloudflare.com/workers/wrangler/configuration/ https://developers.cloudflare.com/workers/configuration/secrets/ https://developers.cloudflare.com/workers/languages/typescript/ https://developers.cloudflare.com/workers/platform/limits/ https://developers.cloudflare.com/workers/testing/vitest-integration/migration-guides/migrate-to-vitest-plugin/
проверки: ! git ls-files | grep -E '(^|/)(\.dev\.vars|\.env)(\.[A-Za-z0-9_-]+)?$' | grep -vE '\.(example|sample|template)$' || test -z "$(grep -rL --include=wrangler.jsonc --include=wrangler.json --include=wrangler.toml --exclude-dir=node_modules compatibility_date .)" || ! grep -rnE '^(export )?interface Env\b' --include=*.ts --exclude=*.d.ts --exclude-dir=node_modules .
---
# Основа: Cloudflare Worker

## Коротко

- Конфиг — `wrangler.jsonc` (часть новых функций — только в JSON). `compatibility_date` — сегодняшняя у нового Worker, `compatibility_flags: ["nodejs_compat"]` для модулей Node.
- Ресурсы — привязки в конфиге (KV, D1, R2, Durable Objects, Queues) и `env.X` в коде, а не REST API Cloudflare.
- Типы `Env` — только `npx wrangler types` (файл `worker-configuration.d.ts`), руками не писать; перезапускать после каждой правки привязок.
- Секреты — `npx wrangler secret put <ИМЯ>`, локально — `.dev.vars` (или `.env`, не оба) вне гита. В `vars` — только не секретное.
- Никакого изменяемого состояния на уровне модуля между запросами. Фоновая работа после ответа — `ctx.waitUntil(promise)` (до 30 с), иначе её оборвут.
- Тесты — Vitest внутри рантайма Workers (`@cloudflare/vitest-plugin`), локальный запуск — `npx wrangler dev`.
- Готово, когда: секретов нет в гите, `compatibility_date` задана, `Env` сгенерирован, тесты зелёные, `wrangler dev` отвечает.

## Устройство

```
wrangler.jsonc             # конфиг и привязки
worker-configuration.d.ts  # из `wrangler types`, не править
.dev.vars.example          # имена секретов; .dev.vars — в .gitignore
src/index.ts               # export default { fetch, ... } satisfies ExportedHandler<Env>
test/*.test.ts, vitest.config.ts  # cloudflareTest() из @cloudflare/vitest-plugin
```

```jsonc
{
  "name": "my-worker", "main": "src/index.ts",
  "compatibility_date": "2026-12-13",
  "compatibility_flags": ["nodejs_compat"],
  "secrets": { "required": ["API_TOKEN"] },
  "observability": { "enabled": true, "traces": { "enabled": true } }
}
```

- Язык — `typescript`/`javascript`, CI — `github-actions`. Обработчик тонкий: запрос → логика с `env` параметром → ответ.
- Общее состояние между запросами (счётчик, комната) — Durable Object, не переменная модуля.
- Логи — JSON через `console.log`, ошибки — `console.error`; в `observability` трассировки — отдельным `traces.enabled`.
- Лимиты: память 128 МБ на изолят; CPU на запрос — 10 мс на Free, на Paid по умолчанию 30 с (до 5 мин). Ожидание сети в CPU не входит. Большие тела — потоком, не `await res.text()`.

## Запрещено

- Секреты в коде, в `vars`, в закоммиченных `.dev.vars`/`.env`.
- Рукописный `interface Env`, `any` на `env`/параметрах обработчика, `as unknown as`.
- Писать в переменные модуля во время запроса.
- Промис, запущенный без `await`, `return` или `ctx.waitUntil()`; `const { waitUntil } = ctx` (теряется `this`).
- `Math.random()` для токенов и id — `crypto.randomUUID()`/`crypto.getRandomValues()`.
- Новый проект на `wrangler.toml`.

## Частые ошибки

- `env.X` без привязки в конфиге: без `wrangler types` и `tsc` всплывёт только в рантайме.
- Durable Object: класса нет в `exports` (`"type": "durable-object", "storage": "sqlite"`; `migrations` — legacy) или `class_name` привязки ≠ экспорту.
- `.dev.vars` и `.env` одновременно: при наличии `.dev.vars` файл `.env` не читается. При `secrets.required` ключи не из списка и не из `vars` локально отбрасываются.
- `@cloudflare/vitest-pool-workers` заменён на `@cloudflare/vitest-plugin`: переход — `npx @cloudflare/codemods vitest:pool-workers-to-vitest-plugin`.

## Готово, когда

- в гите нет `.dev.vars`/`.env`, у каждого wrangler-конфига есть `compatibility_date`, рукописного `Env` нет (проверки машиной);
- `npx wrangler types` не меняет `worker-configuration.d.ts`, проверка типов и `npx vitest run` зелёные;
- `npx wrangler dev` отвечает на основной маршрут.
