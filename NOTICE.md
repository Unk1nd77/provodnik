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

## Эталонные скиллы и агенты (13.12.2026)

Выбор и причины — `library/etalon-skills.json`. Источник и коммит каждого файла — в его `card.json` (поле `source`). Содержимое перенесено без изменений, кроме отмеченного ниже. Проверка: чтение целиком и NVIDIA SkillSpector 2.13.9 (`docs/skillspector-2026-12-13.md`).

| Откуда | Коммит | Лицензия | Что взято |
|---|---|---|---|
| github.com/addyosmani/agent-skills (Addy Osmani) | `57d90c8b288b6d87787e6451f24af6e095ef4488` | MIT, `docs/licenses/addyosmani__agent-skills-LICENSE.txt` | скиллы spec-driven-development, planning-and-task-breakdown, incremental-implementation, source-driven-development, test-driven-development, code-simplification, code-review-and-quality, security-and-hardening, shipping-and-launch, observability-and-instrumentation, ci-cd-and-automation, git-workflow-and-versioning, api-and-interface-design, frontend-ui-engineering, documentation-and-adrs; агенты test-engineer, code-reviewer (на складе — quality-reviewer), security-auditor, accessibility-auditor, web-performance-auditor |
| github.com/obra/superpowers (Jesse Vincent) | `522986dabe61efd8bee711a6ffe30df679cf6195` | MIT, `docs/licenses/obra__superpowers-LICENSE.txt` | скиллы systematic-debugging, verification-before-completion |
| github.com/anthropics/skills (Anthropic) | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Apache-2.0, `LICENSE.txt` в папке каждого скилла | скиллы frontend-design, webapp-testing |
| github.com/vercel-labs/agent-skills (Vercel) | `18e8440f8e9eebe072fe1617bf19af957e942a97` | MIT по README и заголовку SKILL.md; файла LICENSE в репозитории нет | скилл vercel-react-native-skills (SKILL.md и rules/) |
| github.com/Jeffallan/claude-skills | `06f89ecb6b66044e720cc2d8c082546ee1c1e038` | MIT, `docs/licenses/Jeffallan__claude-skills-LICENSE.txt` | скилл architecture-designer |
| github.com/alirezarezvani/claude-skills (Alireza Rezvani) | `40b19f35dbeb989f87fae219f700cbc7af635a61` | MIT, `docs/licenses/alirezarezvani__claude-skills-LICENSE.txt` | скиллы database-designer, mobile-release (со скриптами); агент cs-mobile-release |
| github.com/trailofbits/skills (Trail of Bits) | `c8b882174a4a67ef0ff56ea9eb1f02fd62e764e5` | CC-BY-SA-4.0, `docs/licenses/trailofbits__skills-LICENSE.txt`; изменённые файлы распространяются под той же лицензией | скиллы differential-review, sharp-edges, agentic-actions-auditor |
| github.com/wshobson/agents (Seth Hobson) | `36715e2bc3094d584612ec4cf91d290bfb526ac8` | MIT, `docs/licenses/wshobson__agents-LICENSE.txt` | агент search-specialist |
| github.com/github/awesome-copilot (GitHub) | `661f6a79af554bc8dde726805b757a35b3a6224a` | MIT, `docs/licenses/github__awesome-copilot-LICENSE.txt` | скилл agentic-eval |
| github.com/affaan-m/ECC (Affaan Mustafa) | `4adeee6732a12d1540f49a4d50a38ce8c97f9a53` | MIT, `docs/ECC-LICENSE.txt` | скилл seo, агент seo-specialist |

Изменения при переносе (решение владельца 13.12.2026: ссылки на чужие команды, пути и скиллы заменить на соглашения Проводника):

- В заголовок агентов addyosmani (test-engineer, code-reviewer, security-auditor, accessibility-auditor, web-performance-auditor), wshobson/search-specialist и alirezarezvani/cs-mobile-release дописана строка `tools:` — без неё агент получает все инструменты, а реестр требует их список.
- addyosmani/code-reviewer переименован в `quality-reviewer` (строка `name:`): имя `code-reviewer` занято агентом ядра.
- Агенты addyosmani: раздел «Composition» (команды `/ship`, `/review`, `/test`, `/a11y`, `/webperf`, `docs/agents.md`) заменён на наём оркестратором Проводника через реестр; пути к чек-листам указывают на папки наших скиллов; `performance-optimization` заменён агентом `performance-optimizer`.
- planning-and-task-breakdown, spec-driven-development: план и список задач ведутся в `ROUTE.md` (раздел «Шаги») вместо `tasks/plan.md` и `tasks/todo.md`; убраны упоминания команды `/build` и скилла context-engineering.
- Ссылки на скиллы, которых нет на складе, заменены нашими: `superpowers:*` → имена без префикса; debugging-and-error-recovery → systematic-debugging; browser-testing-with-devtools → webapp-testing; accessibility-engineering → агент accessibility-auditor; deprecation-and-migration и constraint-driven-development убраны; в seo — список связанных, в architecture-designer — `related-skills`.
- trailofbits: `{baseDir}/` убран из путей agentic-actions-auditor; в differential-review убраны агент adversarial-modeler и скилл issue-writer, отчёт не пишется в `~/.claude` и на рабочий стол без вопроса; в sharp-edges агент sharp-edges-analyzer заменён указанием отдать работу отдельному агенту. Условные упоминания `audit-context-building` в `methodology.md` оставлены: там же сказано, что делать без него.
- cs-mobile-release: пути к скриптам — `.claude/skills/mobile-release/…`, куда скилл попадает при найме.
- Не перенесены: у vercel-react-native-skills — `REFERENCE.md` (сборка всех правил в один файл), `README.md`, `metadata.json`.
