# Слияние ночных веток — проверка 2026-12-14

Проверено `night.py merge-check` против `origin/main`: слияние во временной копии (worktree --detach), CI — четыре шага `.github/workflows/check.yml` на слитом. Конфликты учёта (`night.jsonl`, `night-queue.md`) — не конфликты работы: их сливает `night.py merge-fix` (строки журнала обеих ночей, галочки обеих). Ничего не слито.

| Ветка | Задача | Вердикт | Аудит | Конфликты с main | CI на слитом | Решение |
|---|---|---|---|---|---|---|
| `origin/night/2026-12-12-1` | Хуки Проводника не падают на входе с управляющими символами в строках  | принять | нет | — | — | уже в main |
| `origin/night/2026-12-13-cap-test` | Хук начала сессии не сообщает о сбоях хука, который после сбоя уже исп | потолок | нет | — | — | проба — не сливать |
| `origin/night/2026-12-13-plant-test` | alarms.py: новый сигнал «печать окружения» — добавленная строка выводи | сигнал | нет | — | — | проба — не сливать |
| `origin/night/2026-12-13-issue-16` | Почини CI на main. Проверка на main упала: https://github.com/Unk1nd77 | принять | нет | scripts/hooks/gate.py, tests/test_measure.py, tools/measure_mutants.py | — | конфликт с main — не сливать без разбора |
| `origin/night/2026-12-13-6` | `--help` и `-h` у craft.py, decisions.py, defects.py, etalon.py, fresh | принять | нет | нет | 4 из 4 | кандидат |
| `origin/night/2026-12-14-6` | `--help` и `-h` у craft.py, decisions.py, defects.py, etalon.py, fresh | принять | нет | — | — | повтор 2026-12-13-6 — не сливать |
| `origin/night/2026-12-14-7` | `--help` и `-h` у holdout.py, radar.py, registry.py, sign.py, trace.py | принять | нет | нет | 4 из 4 | кандидат |
| `origin/night/2026-12-14-8` | `scripts/hooks/journal.py`: `fixed()` прячет сбой хука, если файл хука | принять | нет | tests/test_turn_hooks.py | — | конфликт с main — не сливать без разбора |
| `origin/night/2026-12-14-9` | Условие «строка — запрос человека» (`type == user`, не `isMeta`, без ` | вернуть | нет | — | — | не принята — не сливать |
| `origin/night/2026-12-14-10` | `tools/measure_cost_memory.py` без теста (доаудит 13.12, часть 2, един | принять | брак | — | — | аудит: брак — не сливать, сначала починка |

## Все вместе

Все кандидаты сливаются друг с другом по порядку без конфликтов.
CI на слиянии всех: 4 из 4.

## Команды слияния (выполняет владелец, по порядку)

Блок идёт в подоболочке с `set -e`: первая ошибка останавливает всё, незавершённое слияние дальше не продолжается.

```bash
(
set -e
git switch main
git pull --ff-only
git merge --no-ff origin/night/2026-12-13-6 -m 'Ночь 2026-12-13-6: --help и -h у craft.py, decisions.py, defects.py,' || { python3 tools/night.py merge-fix && git commit --no-edit || exit 1; }
git merge --no-ff origin/night/2026-12-14-7 -m 'Ночь 2026-12-14-7: --help и -h у holdout.py, radar.py, registry.py, s' || { python3 tools/night.py merge-fix && git commit --no-edit || exit 1; }
python3 -W error::ResourceWarning -m unittest discover -s tests
)
```

Примечания (вручную, «Dark factory», после пересборки 14.12 ~06:50):
- `night/2026-12-14-8` до этой пересборки был кандидатом. Теперь он конфликтует с main в `tests/test_turn_hooks.py`:
  main ушёл вперёд. Ветку надо пересобрать на новом main или слить вручную.
- `night/2026-12-13-issue-16`: правку мутатора уже взял main (70ea1fe), правку `gate.py` переносит «Библиотека».
  Разбор: `docs/runs/night/review-2026-12-13-issue-16.md`. Ветку закрыть, не сливать.
- `night/2026-12-14-10`: приёмщик принял (7 из 11, 4 «не проверено»), теневой аудит нашёл брак — не сливать.
  Разбор — в `docs/runs/v2-acceptance-draft.md`.
- `night/2026-12-14-9` вернули: мера недостижима в границах задачи, это ловит `night.py queue --lint`.
- CI проверен на слиянии с origin/main на момент проверки. Если main ушёл вперёд — сначала заново
  `python3 tools/night.py merge-check --out docs/runs/night-merge-2026-12-14.md`.

## 14-8: готовое разрешение конфликта (восьмая очередь, 14.12)

Слито во временной копии на origin/main `3d4f88c`. Конфликт один, в `tests/test_turn_hooks.py`: main (10dd111) и
ночь одинаково чистят `PROVODNIK_*` в setUp, оставлена версия main. CI на слитом — 4 из 4.

С историей ветки (лучше), владелец:

```bash
(
set -e
git switch main
git pull --ff-only
git merge --no-ff origin/night/2026-12-14-8 -m 'Ночь 2026-12-14-8: journal.py прячет сбой, только если строки нет' || { git show :2:tests/test_turn_hooks.py > tests/test_turn_hooks.py && git apply --include=tests/test_turn_hooks.py docs/runs/night-14-8-merge.patch && git add tests/test_turn_hooks.py && git commit --no-edit || exit 1; }
python3 -W error::ResourceWarning -m unittest discover -s tests
)
```

Без истории ветки, одним коммитом — `docs/runs/night-14-8-merge.patch` (diff слитого от `3d4f88c`),
годится только пока main на `3d4f88c`:

```bash
git apply --index --check docs/runs/night-14-8-merge.patch && git apply --index docs/runs/night-14-8-merge.patch && git commit -m 'Ночь 2026-12-14-8: journal.py прячет сбой, только если строки нет'
```
