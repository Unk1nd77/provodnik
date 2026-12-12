---
id: cloudflare-workers
вид: основа
применяется: files=wrangler.toml,wrangler.json,wrangler.jsonc,.dev.vars*; deps=npm:wrangler,npm:@cloudflare/workers-types,npm:@cloudflare/vitest-plugin,npm:@cloudflare/vitest-pool-workers; code=satisfies ExportedHandler<|from ["']cloudflare:workers["']
покрывает: npm:wrangler, npm:@cloudflare/workers-types, npm:@cloudflare/vitest-plugin, npm:@cloudflare/vitest-pool-workers
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers/wrangler/configuration.mdx https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers/languages/typescript/index.mdx https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers/platform/limits.mdx https://github.com/cloudflare/cloudflare-docs/blob/production/src/content/docs/workers/testing/vitest-integration/migration-guides/migrate-to-vitest-plugin.mdx https://github.com/cloudflare/skills/blob/main/skills/workers-best-practices/SKILL.md
проверки: ! git ls-files | grep -E '(^|/)(\.dev\.vars|\.env)(\.[A-Za-z0-9_-]+)?$' | grep -vE '\.(example|sample|template)$' || test -z "$(grep -rL --include=wrangler.jsonc --include=wrangler.json --include=wrangler.toml --exclude-dir=node_modules compatibility_date .)" || ! grep -rnE '^(export )?interface Env\b' --include=*.ts --exclude=*.d.ts --exclude-dir=node_modules .
---
# Основа: Cloudflare Worker

## Коротко

- Конфиг — `wrangler.jsonc` (часть новых функций — только в JSON). `compatibility_date` — сегодняшняя у нового Worker, `compatibility_flags: ["nodejs_compat"]` для модулей Node.
- Ресурсы — через привязки в конфиге (KV, D1, R2, Durable Objects, Queues) и `env.X` в коде, а не REST API Cloudflare и не глобальные клиенты.
- Типы `Env` — только `npx wrangler types` (файл `worker-configuration.d.ts`), руками не писать. Перезапуск — после каждой правки привязок.
- Секреты — `npx wrangler secret put <ИМЯ>`, локально — `.dev.vars` (или `.env`, не оба) вне гита. В `vars` — только не секретное.
- Никакого изменяемого состояния на уровне модуля между запросами. Фоновая работа после ответа — `ctx.waitUntil(promise)`, иначе её оборвут.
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
  "compatibility_date": "2026-12-12",
  "compatibility_flags": ["nodejs_compat"],
  "secrets": { "required": ["API_TOKEN"] },
  "observability": { "enabled": true, "traces": { "enabled": true } }
}
```

- Язык — записи `typescript`/`javascript`, CI — `github-actions`. Обработчик тонкий: разбор запроса → функция логики с `env` параметром → ответ.
- Нужна общая память между запросами (счётчик, комната, блокировка) — Durable Object, а не переменная модуля.
- Логи — JSON (`console.log(JSON.stringify({...}))`, ошибки — `console.error`); `observability` включить, трассировки — отдельным `traces.enabled`.
- Лимиты: память 128 МБ на изолят; CPU на запрос — 10 мс на Free, на Paid по умолчанию 30 с (до 5 мин). Ожидание сети в CPU не считается. Большие тела — потоком, не `await res.text()`.

## Запрещено

- Секреты в коде, в `vars`, в закоммиченных `.dev.vars`/`.env`.
- Рукописный `interface Env`, `any` на `env`/параметрах обработчика, `as unknown as`.
- Переменные модуля, в которые пишут во время запроса (кэш пользователя, «текущий запрос»).
- Промис, запущенный без `await`, `return` или `ctx.waitUntil()`; `const { waitUntil } = ctx` (теряется `this`).
- `Math.random()` для токенов и id — `crypto.randomUUID()`/`crypto.getRandomValues()`.
- Новый проект на `wrangler.toml`.

## Частые ошибки

- `env.X` в коде есть, а привязки `X` в конфиге нет — падает только в рантайме.
- Durable Object: нет записи в `migrations` или `class_name` не равен экспорту.
- `.dev.vars` и `.env` одновременно: при наличии `.dev.vars` файл `.env` не читается.
- `@cloudflare/vitest-pool-workers` заменён на `@cloudflare/vitest-plugin`: переход — `npx @cloudflare/codemods vitest:pool-workers-to-vitest-plugin`.

## Готово, когда

- в гите нет `.dev.vars`/`.env`, у каждого wrangler-конфига есть `compatibility_date`, рукописного `Env` нет (проверки машиной);
- `npx wrangler types` не меняет `worker-configuration.d.ts`, проверка типов и `npx vitest run` зелёные;
- `npx wrangler dev` поднимается и отвечает на основной маршрут.
