# Заимствованные материалы

Часть файлов этого репозитория взята из проекта **ECC** (Everything Claude Code), автор Affaan Mustafa, лицензия MIT.

- Источник: https://github.com/affaan-m/ECC, версия 2.2.3, коммит `d2ef2680594f9a17526a6e1a2e18b3d242c5d17b`
- Текст лицензии: `docs/ECC-LICENSE.txt`

## Что взято

Без изменений содержания:

- `shelf/agents/*/agent.md` — typescript-reviewer, python-reviewer, rust-reviewer, silent-failure-hunter, build-error-resolver, performance-optimizer, marketing-agent
- `shelf/skills/*/` (кроме файлов `card.json`) — product-lens, market-research, deep-research, search-first, documentation-lookup, intent-driven-development, architecture-decision-records, frontend-design-direction, design-system, browser-qa, click-path-audit, verification-loop, security-review, docker-patterns, deployment-patterns

С изменением только строки `description` в заголовке файла:

- `agents/architect.md`, `agents/planner.md`, `agents/code-reviewer.md`, `agents/security-reviewer.md`

## Что своё

Всё остальное: `skills/provodnik/`, `agents/critic.md`, `scripts/`, `registry/`, файлы `card.json`, `docs/MAINTENANCE.md`.
