---
id: git
вид: основа
применяется: files=.gitignore,.gitattributes
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (HTTP API на Python, SQLite, Docker, CI) — docs/runs/craft/2026-12-13-A.md; урок общего индекса — docs/runs/dark-night-2026-12-14.md
источники: https://git-scm.com/docs/git-commit https://git-scm.com/docs/git-worktree https://git-scm.com/docs/SubmittingPatches https://git-scm.com/docs/git-push https://git-scm.com/docs/gitignore https://git-scm.com/docs/gitattributes https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github https://docs.github.com/en/repositories/working-with-files/managing-large-files/configuring-git-large-file-storage
проверки: test -f .gitignore || ! git ls-files | grep -iE '(^|/)(\.env|\.dev\.vars)(\.[a-z0-9_-]+)?$|(^|/)id_(rsa|ecdsa|ed25519)$' | grep -viE '\.(example|sample|template)$' || ! git ls-files | grep -E '(^|/)(node_modules|\.venv|venv|__pycache__|\.terraform)/'
---
# Основа: работа с git в проекте

## Коротко

- `.gitignore` — до первого коммита: секреты (`.env*`, ключи), зависимости (`node_modules/`, `.venv/`), сборка и кэши. Образец настроек — `.env.example` без значений.
- Одна задача — одна ветка. В `main` напрямую не пушить; история, которую уже видели другие, не переписывается. Нужен force — только `git push --force-with-lease` и только в свою ветку.
- Коммит маленький и про одно. Сообщение: заголовок до 50 знаков (предел 72), пустая строка, тело — что и зачем.
- В индекс — только свои файлы по именам (`git add <путь>`), не `git add -A`/`git add .` вслепую. Перед коммитом — `git status` и `git diff --staged`.
- Секрет попал в коммит — сначала отозвать или сменить ключ. Переписывать историю имеет смысл только для того, что отозвать нельзя.
- Концы строк — `.gitattributes` (`* text=auto`), большие бинарники — Git LFS, а не обычный коммит.
- Готово, когда: `.gitignore` есть, в `git ls-files` нет `.env`, ключей, `node_modules/`, рабочее дерево чистое, ветка не `main`.

## Устройство

```
.gitignore         # .env*, !.env.example, node_modules/, .venv/, dist/, build/, *.log, .DS_Store
.gitattributes     # * text=auto; *.sh text eol=lf; *.png binary
.env.example       # имена переменных без значений — в гит
```

- Порядок: `git switch -c <ветка>` → правки → `git add <файлы>` → `git diff --staged` → `git commit` → `git push -u origin <ветка>` → PR.
- Сообщение:
  `Add retry limit to webhook sender` / пустая строка / `Sender retried forever on 5xx and blocked the queue.` Заголовок повелительный, без точки; язык — как принято в репо.
- Концы строк в живом репо: `* text=auto` в `.gitattributes`, затем `git add --renormalize .` отдельным коммитом.
- `--force-with-lease` перезапишет удалённую ветку, только если она там же, где твоя копия её отслеживания; отказ — кто-то успел запушить. Фоновый `git fetch` эту защиту обходит.
- Файл >50 МиБ — предупреждение при push, >100 МиБ GitHub блокирует: такие — `git lfs track "*.bin"` до первого коммита с ними.
- Секрет утёк: отозвать/сменить ключ → убрать из кода, читать из окружения. Историю (`git filter-repo --sensitive-data-removal`) — только для неотзываемого и по слову владельца: ломает клоны и PR, а на GitHub коммиты ещё видны по SHA.

## Запрещено

- Коммитить `.env`, `.dev.vars`, приватные ключи, токены, дампы баз, `node_modules/`, `.venv/`, результаты сборки.
- `git push --force` (без lease), push в `main`/`master`, переписывать опубликованную чужую историю (`rebase`, `commit --amend`, `reset` уже запушенного в общую ветку).
- `git add -A`, `git add .`, `git commit -a`, если не проверил, что именно попадёт в коммит.
- Один коммит «WIP»/«fix»/«update» без тела на всю задачу.
- Считать, что удаление файла новым коммитом убрало секрет из истории.

## Частые ошибки

- `.gitignore` добавлен после коммита — на отслеживаемый файл правило не действует: `git rm --cached <путь>`.
- `.env*` в `.gitignore` скрыл и `.env.example` — верни строкой `!.env.example` (не сработает, если игнорируется вся папка).
- `.sh` с CRLF не запускается в Linux — `*.sh text eol=lf`.
- Несколько агентов в одной рабочей папке делят **один индекс**: `git add` одного попадает в коммит другого. Каждому — своя копия (`git worktree add`), а в общей папке — только `git commit -- <свои файлы>`, без `add -A`, `commit -a`, `stash`, смены ветки (ночь 14.12).

## Готово, когда

- `.gitignore` есть (проверка машиной) и покрывает секреты, зависимости, сборку; концы строк — в `.gitattributes`;
- в `git ls-files` нет `.env`, ключей, папок зависимостей;
- коммиты про одно, с осмысленным сообщением, ветка своя, `git status` чистый.
