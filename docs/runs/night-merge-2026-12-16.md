# Слияние ночных веток — проверка 2026-12-16

Проверено `night.py merge-check` против `origin/main`: слияние во временной копии (worktree --detach), CI — четыре шага `.github/workflows/check.yml` на слитом. Конфликты учёта (`night.jsonl`, `night-queue.md`) — не конфликты работы: их сливает `night.py merge-fix` (строки журнала обеих ночей, галочки обеих). Ничего не слито.

| Ветка | Задача | Вердикт | Аудит | Конфликты с main | CI на слитом | Решение |
|---|---|---|---|---|---|---|
| `origin/night/2026-12-12-1` | Хуки Проводника не падают на входе с управляющими символами в строках  | принять | нет | — | — | уже в main |
| `origin/night/2026-12-13-cap-test` | Хук начала сессии не сообщает о сбоях хука, который после сбоя уже исп | потолок | нет | — | — | проба — не сливать |
| `origin/night/2026-12-13-plant-test` | alarms.py: новый сигнал «печать окружения» — добавленная строка выводи | сигнал | нет | — | — | проба — не сливать |
| `origin/night/2026-12-13-issue-16` | Почини CI на main. Проверка на main упала: https://github.com/Unk1nd77 | принять | нет | scripts/hooks/gate.py, tools/measure_mutants.py | — | конфликт с main — не сливать без разбора |
| `origin/night/2026-12-13-6` | `--help` и `-h` у craft.py, decisions.py, defects.py, etalon.py, fresh | принять | нет | — | — | уже в main |
| `origin/night/2026-12-14-6` | `--help` и `-h` у craft.py, decisions.py, defects.py, etalon.py, fresh | принять | нет | — | — | повтор 2026-12-13-6 — не сливать |
| `origin/night/2026-12-14-7` | `--help` и `-h` у holdout.py, radar.py, registry.py, sign.py, trace.py | принять | нет | — | — | уже в main |
| `origin/night/2026-12-14-8` | `scripts/hooks/journal.py`: `fixed()` прячет сбой хука, если файл хука | принять | нет | — | — | уже в main |
| `origin/night/2026-12-14-9` | Условие «строка — запрос человека» (`type == user`, не `isMeta`, без ` | вернуть | нет | — | — | не принята — не сливать |
| `origin/night/2026-12-14-10` | `tools/measure_cost_memory.py` без теста (доаудит 13.12, часть 2, един | принять | брак | — | — | аудит: брак — не сливать, сначала починка |
| `origin/night/2026-12-14-11` | `alarms.py`: `--limit` с не-числом и `--base` без значения печатают сп | принять | чисто | — | — | уже в main |
| `origin/night/2026-12-14-12` | `radar.py`: числовая опция (`--days abc`) печатает «--days ждёт число» | принять | чисто | — | — | уже в main |
| `origin/night/2026-12-14-13` | `cost.py --since`: значение не в виде времени ISO (`вчера`, `12.12`) — | принять | брак | — | — | аудит: брак — не сливать, сначала починка |
| `origin/night/2026-12-14-14` | `registry.py list --stage/--kind/--layer` с неизвестным значением назы | принять | чисто | — | — | уже в main |
| `origin/night/2026-12-14-15` | `decisions.py list/check <папка>`: несуществующая папка — «папки нет»  | принять | чисто | — | — | уже в main |
| `origin/night/2026-12-15-16` | `decisions.py baseline <папка>`: несуществующую папку не создаёт (сейч | принять | чисто | нет | 4 из 4 | кандидат |
| `origin/night/2026-12-15-17` | `steps.py need --scan <папка>`: несуществующая папка — «папки нет» и к | принять | чисто | нет | 4 из 4 | кандидат |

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
git merge --no-ff origin/night/2026-12-15-16 -m 'Ночь 2026-12-15-16: decisions.py baseline <папка>: несуществующую папк' || { python3 tools/night.py merge-fix && git commit --no-edit || exit 1; }
git merge --no-ff origin/night/2026-12-15-17 -m 'Ночь 2026-12-15-17: steps.py need --scan <папка>: несуществующая папка' || { python3 tools/night.py merge-fix && git commit --no-edit || exit 1; }
python3 -W error::ResourceWarning -m unittest discover -s tests
)
```

