---
id: github-actions
вид: основа
применяется: files=action.yml,action.yaml,dependabot.yml,actions.lock; code=(?m)^\s*runs-on:|(?m)^\s*-?\s*uses:\s*[\w.-]+/[\w./-]+@
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/github/docs/main/content/actions/reference/security/secure-use.md https://raw.githubusercontent.com/github/docs/main/content/actions/tutorials/authenticate-with-github_token.md https://raw.githubusercontent.com/github/docs/main/content/actions/concepts/security/openid-connect.md https://raw.githubusercontent.com/github/docs/main/content/actions/concepts/security/workflow-dependency-lockfiles.md https://raw.githubusercontent.com/github/docs/main/content/actions/reference/workflows-and-actions/workflow-syntax.md https://raw.githubusercontent.com/rhysd/actionlint/main/README.md https://raw.githubusercontent.com/actions/checkout/main/README.md
проверки: test -z "$(grep -L '^permissions:' .github/workflows/*.y*ml 2>/dev/null)" || test -f .github/workflows/actions.lock -o -z "$(grep -rhoE "uses:[[:space:]]*[\"']?[A-Za-z0-9_.-]+/[^@[:space:]\"']+@[^[:space:]\"'#]+" .github 2>/dev/null | grep -vE '@[0-9a-f]{40}$' | grep -vE "uses:[[:space:]]*[\"']?(actions|github)/")" || ! grep -rnE '\$\{\{[^}]*github\.(head_ref|event\.(issue|pull_request|comment|review|review_comment|discussion|discussion_comment|pages|commits|head_commit)[^}]*\.(title|body|message|name|email|ref|label))' .github/workflows 2>/dev/null | grep -vE '^[^:]+:[0-9]+:[[:space:]]*(-[[:space:]]*)?(if|[A-Za-qs-z_][A-Za-z0-9_-]*|r|r[A-Za-tv-z0-9_-][A-Za-z0-9_-]*|ru|ru[A-Za-mo-z0-9_-][A-Za-z0-9_-]*|run[A-Za-z0-9_-]+):' || if command -v actionlint >/dev/null && test -d .github/workflows; then actionlint; fi
---
# Основа: рабочие процессы GitHub Actions

## Коротко

- В каждом workflow — верхний `permissions:` с минимумом (`contents: read`); больше прав — только нужной задаче (`jobs.<id>.permissions`).
- Сторонние action — по полному SHA коммита с тегом в комментарии (`uses: owner/x@<40 hex> # v3`); `actions/*` можно по тегу. Обновляет Dependabot (`package-ecosystem: "github-actions"`).
- Недоверенный ввод (`github.event.*.title/body`, `github.head_ref`…) не подставлять `${{ }}` прямо в `run:` — только через `env:` и `"$VAR"`.
- `pull_request_target` и `workflow_run` — не без нужды; там никогда не делай checkout кода из PR.
- Секреты — `secrets.*` и environments с ревьюерами; в облако — OIDC (`id-token: write`), не долгие ключи.
- У задачи — `timeout-minutes` (по умолчанию 360), у workflow — `concurrency` с `cancel-in-progress`, кэш зависимостей, `matrix` для версий.
- Готово, когда: `actionlint` чист, проверки из заголовка проходят, workflow зелёный на PR.

## Устройство

```yaml
# .github/workflows/ci.yml
name: ci
on:
  push: {branches: [main]}
  pull_request:
permissions:
  contents: read
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
jobs:
  test:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    strategy:
      matrix: {python: ["3.12", "3.13"]}
    steps:
      - uses: actions/checkout@v7
        with: {persist-credentials: false}
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with: {python-version: "${{ matrix.python }}", enable-cache: true}
      - run: uv run pytest -q
```

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule: {interval: weekly}
```

- Деплой — отдельная задача с `environment: production` (ревьюеры, свои секреты) и `permissions: {id-token: write, contents: read}` для OIDC.
- Повторяющиеся шаги — составной action (`.github/actions/<имя>/action.yml`) или переиспользуемый workflow (`on: workflow_call`); его вызов (`jobs.<id>.uses`) — тоже по SHA.
- Если включён lockfile (`.github/workflows/actions.lock`, генерирует `gh actions-lock`) — он заменяет ручное закрепление по SHA; руками не править.

## Запрещено

- Workflow без `permissions:`; `permissions: write-all`.
- `run: echo "${{ github.event.issue.title }}"` и любой недоверенный `${{ }}` внутри скрипта.
- `pull_request_target` + `actions/checkout` с `ref: ${{ github.event.pull_request.head.sha }}`.
- Секреты в файлах workflow, в `echo`, в артефактах; JSON/YAML целиком в одном секрете (маскирование не сработает).
- Сторонний action по `@main`/`@v1` без строки в `route/craft-deviations.md`.

## Частые ошибки

- Долгий ключ облака в секретах вместо OIDC — его надо ротировать, а утечка живёт долго.
- Токен, полученный в шаге (JWT и т.п.), не зарегистрирован через `::add-mask::` — попадает в лог.
- SHA взят из форка, а не из репозитория action.
- Нет `timeout-minutes` — зависшая задача висит до 6 часов.
- Кэш без ключа по lock-файлу — устаревшие зависимости.

## Готово, когда

- `actionlint` без замечаний (с shellcheck для `run:`);
- проверки из заголовка проходят: у всех workflow есть `permissions:`, сторонние action по SHA, недоверенный ввод — через `env`;
- есть `dependabot.yml` с `github-actions`, workflow зелёный на тестовом PR.
