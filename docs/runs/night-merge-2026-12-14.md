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
| `origin/night/2026-12-14-8` | `scripts/hooks/journal.py`: `fixed()` прячет сбой хука, если файл хука | принять | нет | нет | 4 из 4 | кандидат |

## Все вместе

Все кандидаты сливаются друг с другом по порядку без конфликтов.
CI на слиянии всех: 4 из 4.

## Команды слияния (выполняет владелец, по порядку)

```bash
git switch main
git pull --ff-only
git merge --no-ff origin/night/2026-12-13-6 -m 'Ночь 2026-12-13-6: --help и -h у craft.py, decisions.py, defects.py,' || { python3 tools/night.py merge-fix && git commit --no-edit; }
git merge --no-ff origin/night/2026-12-14-7 -m 'Ночь 2026-12-14-7: --help и -h у holdout.py, radar.py, registry.py, s' || { python3 tools/night.py merge-fix && git commit --no-edit; }
git merge --no-ff origin/night/2026-12-14-8 -m 'Ночь 2026-12-14-8: scripts/hooks/journal.py: fixed() прячет сбой хука' || { python3 tools/night.py merge-fix && git commit --no-edit; }
python3 -W error::ResourceWarning -m unittest discover -s tests
```

Примечания (вручную, «Dark factory»):
- `night/2026-12-13-issue-16`: правку мутатора уже взял main (70ea1fe). Правку `gate.py` переносит «Библиотека».
  Разбор: `docs/runs/night/review-2026-12-13-issue-16.md`. Ветку закрыть, не сливать.
- Теневого аудита нет ни у одной ветки: все ночи были до 0a3ea8c. «Аудит: нет» — не находка, просто проверки не было.
- Ветки идут от разных баз main. CI проверен на слиянии с origin/main на момент проверки. Если перед слиянием
  main ушёл вперёд, сначала заново `python3 tools/night.py merge-check`.
