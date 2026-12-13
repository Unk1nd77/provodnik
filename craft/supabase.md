---
id: supabase
вид: основа
применяется: deps=npm:@supabase/supabase-js,npm:@supabase/ssr,pypi:supabase; code=[a-z0-9]+\.supabase\.co\b|from ['"]@supabase/supabase-js['"]|from ['"]@supabase/ssr['"]|\bfrom supabase import\b|\bauth\.uid\(\)
покрывает: npm:@supabase/supabase-js, npm:@supabase/ssr, npm:supabase, pypi:supabase
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://supabase.com/docs/guides/database/postgres/row-level-security https://supabase.com/docs/guides/getting-started/api-keys https://supabase.com/docs/guides/auth/server-side/creating-a-client https://supabase.com/docs/guides/deployment/database-migrations https://supabase.com/docs/guides/storage/security/access-control https://supabase.com/docs/guides/database/testing https://supabase.com/docs/guides/api/rest/generating-types
проверки: ! grep -rInE '(NEXT_PUBLIC|VITE|EXPO_PUBLIC|NUXT_PUBLIC|PUBLIC|REACT_APP)_[A-Z0-9_]*(SERVICE_ROLE|SECRET_KEY)' --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=.next --exclude-dir=dist . || ! git grep --untracked -nIE 'sb_secret_[A-Za-z0-9_-]{12}' || test "$(cat supabase/migrations/*.sql 2>/dev/null | grep -ciE 'create table( if not exists)? ("?public"?\.)?"?[a-z0-9_]+"?[[:space:]]*\(')" -le "$(cat supabase/migrations/*.sql 2>/dev/null | grep -ciE 'enable row level security')"
---
# Основа: приложение на Supabase

Supabase — Postgres (см. `postgres`) с API поверх: доступ решают роли и RLS в базе, не код клиента.

## Коротко

- Каждая таблица в открытой схеме (`public`): `enable row level security`, только нужные гранты, политика на каждую операцию `to authenticated` с `(select auth.uid())`.
- Publishable-ключ `sb_publishable_…` (раньше `anon`) — клиенту; secret `sb_secret_…` (раньше `service_role`, старые ключи уходят в начале 2027) обходит RLS — только на сервере, не в `NEXT_PUBLIC_*` и не в гите.
- Схема — только миграциями CLI в `supabase/migrations/`: `supabase start`, `migration new` или `db diff -f`, проверка `db reset`, выкладка `db push --remote`. Удалённую базу руками не менять.
- Типы — `supabase gen types typescript > database.types.ts`.
- SSR — `@supabase/ssr`, не `auth-helpers`. На сервере пользователь — из `getClaims()`/`getUser()`, не `getSession()`.
- Storage — приватные бакеты, политики на `storage.objects`.
- Готово, когда: у таблиц RLS и политики, `supabase test db` зелёный, секрета нет в клиенте и гите.

## Устройство

```
supabase/
  migrations/*.sql      # схема, RLS, гранты, политики
  tests/*.sql           # pgTAP: allow/deny для anon и authenticated
  seed.sql              # данные для локального стека
```

- Клиенты: браузер — `createBrowserClient(url, publishableKey)`; сервер — `createServerClient` с `cookies.getAll/setAll`, новый на каждый запрос. Next.js: обновление сессии в `proxy.ts` (до Next 16 — `middleware.ts`), вернуть ответ, собранный последним `setAll`, вместе с его заголовками `Cache-Control`/`Expires`/`Pragma`.
- Админ-клиент с secret-ключом — отдельный серверный модуль, после своей проверки прав.
- `using` проверяет старую строку, `with check` — новую; `update` — обе. Колонки политик — с индексами.
- Права в JWT — только из `app_metadata`; `user_metadata` пользователь меняет сам.
- Представления по умолчанию обходят RLS: `with (security_invoker = true)` или вне открытой схемы.
- Storage: путь `<user_id>/<файл>`, политика по `bucket_id` и `(storage.foldername(name))[1]`; публичный бакет отдаёт всё по пути.

## Запрещено

- Таблица в `public` без RLS; политика `using (true)` для `anon` на непубличных данных.
- Secret/`service_role` ключ в браузере, мобильном приложении, `NEXT_PUBLIC_*`, репозитории.
- Изменения схемы через Dashboard/SQL Editor на удалённой базе — ломают историю миграций.
- `@supabase/auth-helpers-*` в новом коде; `getSession()` как проверка доступа на сервере.
- Политики на основе `user_metadata`; `security definer`-функция в открытой схеме или без `set search_path = ''`.

## Частые ошибки

- RLS включён, политик нет — пусто без ошибки. Нет гранта — ошибка прав. Сначала гранты, потом политики.
- `auth.uid()` без `(select …)` — вызывается на каждую строку, медленно.
- Политика без `to authenticated` применяется и к `anon`.
- Типы не перегенерированы после миграции.

## Готово, когда

- проверки проходят;
- `supabase db reset` поднимает схему с нуля, `supabase test db` зелёный;
- `database.types.ts` соответствует последней миграции.
