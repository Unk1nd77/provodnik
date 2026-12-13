---
id: github-actions
вид: основа
применяется: files=action.yml,action.yaml,.github/workflows/*.yml,.github/workflows/*.yaml,.github/dependabot.yml; code=(?m)^\s*runs-on:|(?m)^\s*-?\s*uses:\s*[\w.-]+/[\w./-]+@
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (HTTP API на Python, SQLite, Docker, CI) — docs/runs/craft/2026-12-13-A.md
источники: https://docs.github.com/en/actions/reference/security/secure-use https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax https://docs.github.com/en/actions/tutorials/authenticate-with-github_token https://docs.github.com/en/actions/concepts/security/openid-connect https://docs.github.com/en/code-security/dependabot/working-with-dependabot/keeping-your-actions-up-to-date-with-dependabot https://raw.githubusercontent.com/rhysd/actionlint/main/README.md https://raw.githubusercontent.com/actions/checkout/main/README.md
проверки: test -z "$(grep -L '^permissions:' .github/workflows/*.y*ml 2>/dev/null)" || test -z "$(grep -rhoE "uses:[[:space:]]*[\"']?[A-Za-z0-9_.-]+/[^@[:space:]\"']+@[^[:space:]\"'#]+" .github 2>/dev/null | grep -vE '@[0-9a-f]{40}$' | grep -vE "uses:[[:space:]]*[\"']?(actions|github)/")" || ! grep -rnE '\$\{\{[^}]*github\.(head_ref|event\.(issue|pull_request|comment|review|review_comment|discussion|discussion_comment|pages|commits|head_commit)[^}]*\.(title|body|message|name|email|ref|label))' .github/workflows 2>/dev/null | grep -vE '^[^:]+:[0-9]+:[[:space:]]*(-[[:space:]]*)?(if|[A-Za-qs-z_][A-Za-z0-9_-]*|r|r[A-Za-tv-z0-9_-][A-Za-z0-9_-]*|ru|ru[A-Za-mo-z0-9_-][A-Za-z0-9_-]*|run[A-Za-z0-9_-]+):' || if command -v actionlint >/dev/null && test -d .github/workflows; then actionlint; fi
---
# Основа: рабочие процессы GitHub Actions

## Коротко

- В каждом workflow — верхний `permissions:` с минимумом (`contents: read`); больше прав — только нужной задаче (`jobs.<id>.permissions`).
- Сторонние action — по полному SHA коммита с тегом в комментарии (`uses: owner/x@<40 hex> # v3`); `actions/*` можно по тегу. Обновляет Dependabot (`package-ecosystem: "github-actions"`).
- Недоверенный ввод (`github.event.*.title/body`, `github.head_ref`…) не подставлять `${{ }}` прямо в `run:` — только через `env:` и `"$VAR"`.
- `pull_request_target` и `workflow_run` — не без нужды; там никогда не делай checkout кода из PR.
- Секреты — `secrets.*` и environments с ревьюерами; в облако — OIDC (`id-token: write`), не долгие ключи.
- У задачи — `timeout-minutes` (по умолчанию 360), у workflow — `concurrency` с `cancel-in-progress`, кэш зависимостей, `matrix` — для версий библиотеки.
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
    steps:
      - uses: actions/checkout@v7
        with: {persist-credentials: false}
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with: {enable-cache: true}   # Python — из .python-version
      - run: uv lock --check
      - run: uv run --locked pytest -q
```

```yaml
# .github/dependabot.yml
version: 2
updates:
  - package-ecosystem: github-actions
    directory: /
    schedule: {interval: weekly}
```

- `matrix` по версиям Python — для библиотеки; приложение проверяется на версии из `.python-version`, а матрица ниже `requires-python` падает.
- Dependabot: рядом с `github-actions` — экосистемы проекта (`uv`, `docker` для digest базового образа).

- Деплой — отдельная задача с `environment: production` (ревьюеры, свои секреты) и `permissions: {id-token: write, contents: read}` для OIDC.
- Повторяющиеся шаги — составной action (`.github/actions/<имя>/action.yml`) или переиспользуемый workflow (`on: workflow_call`); его вызов (`jobs.<id>.uses`) — тоже по SHA.

## Запрещено

- Workflow без `permissions:`; `permissions: write-all`.
- `run: echo "${{ github.event.issue.title }}"` и любой недоверенный `${{ }}` внутри скрипта.
- `pull_request_target` + `actions/checkout` с `ref: ${{ github.event.pull_request.head.sha }}`.
- Секреты в файлах workflow, в `echo`, в артефактах; JSON/YAML целиком в одном секрете (маскирование не сработает).
- Сторонний action по `@main`/`@v1` без строки в `route/craft-deviations.md`.

## Частые ошибки

- `actionlint` вне git-репозитория падает с кодом 3 («no project was found»): запускать из корня репозитория.
- `actionlint` не установлен — проверка из заголовка молча пропускается. Поставить: пакет `actionlint-py` с PyPI (бинарь внутри) или релиз с GitHub; shellcheck — `shellcheck-py`.
- Долгий ключ облака в секретах вместо OIDC — его надо ротировать, а утечка живёт долго.
- Токен, полученный в шаге (JWT и т.п.), не зарегистрирован через `::add-mask::` — попадает в лог.
- SHA взят из форка, а не из репозитория action. Сверка: `git ls-remote https://github.com/<владелец>/<action> refs/tags/<тег>`.
- Нет `timeout-minutes` — зависшая задача висит до 6 часов.
- Кэш без ключа по lock-файлу — устаревшие зависимости.

## Готово, когда

- `actionlint` без замечаний (с shellcheck для `run:`);
- проверки из заголовка проходят: у всех workflow есть `permissions:`, сторонние action по SHA, недоверенный ввод — через `env`;
- есть `dependabot.yml` с `github-actions`, workflow зелёный на тестовом PR.
