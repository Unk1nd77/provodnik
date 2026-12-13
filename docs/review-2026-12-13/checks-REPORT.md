# Проверки книги крафта: прогон на образцах (2026-12-13, macOS 27.2)

Записи взяты через `git show` (github-actions, terraform, nextjs, kubernetes — `origin/claude/great-einstein-wbstpu`;
swift — `origin/claude/brave-lamport-q5tzzp`). `craft.py check` из main эти записи не видит (в main их нет, плюс нужен
ROUTE.md и `take`), поэтому команды гонял `checks/run.py` — он делит поле `проверки:` по `||` и запускает каждую часть
через `shell=True` в папке образца, ровно как `cmd_check`. Образцы: `checks/<id>/good|bad|bad2`.

| Запись | Команда (часть поля) | Правильный | Сломанный | Вывод при ошибке | Что исправить в записи |
|---|---|---|---|---|---|
| github-actions | [1] каждый workflow с `permissions:` | 0 | 1 | (пусто) | — |
| github-actions | [2] сторонние `uses:` по 40-hex SHA или `actions.lock` | 0 | 1 | (пусто) | — |
| github-actions | [3] `${{ github.event.*.title… }}` прямо в `run:` | 0 | 1 / 1 (bad2: многострочный `run: \|`) | `ci.yml:10: - run: echo "${{ github.event.pull_request.title }}"` | — (`env:`, `if:`, `name:` верно пропускает) |
| github-actions | [4] `actionlint` | 0 | 1 / 1 | `property "nope" is not defined`; `"github.event.issue.title" is potentially untrusted` | Вне git-репозитория падает ложно с кодом 3 (`no project was found…`). В проекте с `.git` — норма; можно добавить условие `git rev-parse` или `actionlint .github/workflows/*.y*ml` |
| terraform | [1] `terraform fmt -check -recursive` | 0 | 3 | `main.tf` | — |
| terraform | [2] `.terraform.lock.hcl` есть | 0 | 1 | (пусто) | — |
| terraform | [3] `init -backend=false -lockfile=readonly` + `validate` (провайдер hashicorp/random ~> 3.6, скачан) | 0 | bad: 0 (нет lock — шаг молча пропущен), bad2: 1 | `An input variable with the name "nope" has not been declared` | Без lock-файла validate не запускается вовсе; ловит только [2]. Терпимо, но лучше: validate по папкам с `*.tf`, а не с lock. BSD `xargs -r` на macOS работает |
| terraform | [4] state/.terraform не в git | 0 | 1 | `terraform.tfstate` | — |
| nextjs | [1] `npx --no-install eslint .` (eslint 9.39, eslint-config-next 16.5.1, flat config) | 0 | 1 | `1 error, 1 warning` (no-unused-vars, prefer-const) | — |
| nextjs | [2] `npx --no-install next build` (Next 16.5.1) | 0 | 1 | `TS2322: Type 'string' is not assignable to type 'number'. Failed to type check.` | Побочный эффект: `next build` переписывает `tsconfig.json` (добавил `.next/dev/types/**/*.ts`) — проверка меняет файлы проекта. Сказать в записи: tsconfig от create-next-app, изменение коммитить |
| nextjs | [3] нет `next lint` в package.json | 0 | 1 | (пусто) | — |
| nextjs | [4] `NEXT_PUBLIC_*SECRET…` | 0 | 1 | `./.env:2:NEXT_PUBLIC_STRIPE_SECRET=sk_test_x` | Ложно упадёт на README/доках, где это имя приведено как плохой пример; можно ограничить `--include` кодом и `.env*` |
| kubernetes | [1] нет `image: …:latest` | 0 | 1 | `deployment.yaml:15: image: nginx:latest` | Образ без тега (`image: busybox`) не ловит, хотя «Коротко» это запрещает |
| kubernetes | [2] нет privileged/hostNetwork/… `: true` | 0 | 1 | `hostNetwork: true`, `privileged: true` | — |
| kubernetes | [3] нет `kind: Secret` в YAML | 0 | 1 | `./deploy/deployment.yaml` | — |
| kubernetes | (вне поля) `kubectl kustomize deploy` | 0 | 0 | — | Собирает, но схему не проверяет (`containerPort: "80"` прошло) |
| kubernetes | (вне поля) `kubectl create/apply --dry-run=client --validate=false` | не прогнать | не прогнать | `connection refused localhost:8080` | Без кластера kubectl не работает даже в client dry-run (нужен discovery API). Схемы манифестов в поле нет и прогнать нечем: kubeconform не установлен. Если добавлять — `command -v kubeconform && kubeconform -strict -summary …` с условием |
| swift | [1] `swift build` | 1 (ложно) | 1 | `Undefined symbols … PackageDescription.Package.__allocating_init … ld: symbol(s) not found` | Не прогнано: тулчейн машины сломан (CLT 26.0 / Swift 6.2 на macOS 27.2 — не линкуется манифест даже у `swift package init`). Запись не виновата |
| swift | [2] `swift test` | 1 (ложно) | 1 | то же | то же |
| swift | [3] `swift format lint --strict --recursive Sources Tests` | 0 | 1 | `[Indentation] unindent by 2 spaces` | Свежий `swift package init` падает (шаблон с 4 пробелами, swift-format по умолчанию — 2). Добавить в запись: после init один раз `swift format --in-place --recursive Sources Tests` или `.swift-format` с `indentation: 4`. Отсутствие `Tests/` — не ошибка (код 0) |

## Не прогнано
- swift build / swift test — сломан локальный тулчейн (ни один пакет не собирается); вариант — Xcode или `docker run swift:6.x` (не качал: загрузка образа вне проверки).
- Схема манифестов Kubernetes — kubeconform не установлен, без кластера kubectl не валидирует.
- dotnet, php/composer, go, gradle — не установлены, записи под них не смотрел.
