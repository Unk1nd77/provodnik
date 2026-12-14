# Общий код `tools/night.py` и `tools/v1.py` — задел В6 «вынести повторившееся» (14.12.2026)

Только чтение, ни один из файлов не тронут. Метод: AST-сравнение функций верхнего уровня с одинаковыми именами,
`difflib` по тексту для пар с разными именами (порог 0.6), потом каждую пару читал глазами.
Строки — на main 5e13f30.

## Дубли

| # | night.py | v1.py | Совпадение | Чем отличаются |
|---|---|---|---|---|
| 1 | `money(text)` | `money(text)` | тело одинаково | только docstring у night |
| 2 | `sh(args, cwd, timeout, env=None)` | `sh(args, cwd, timeout)` | 0.90 | night берёт `env` параметром (по умолчанию `os.environ`), v1 — константу `ENV` |
| 3 | `prompt_for(wt, words, returned)` | `build_prompt(wt, words, returned)` | 0.97 | v1: «правка в scripts/, тест в tests/» и «ROUTE.md и route/ не трогай»; night: правка где угодно и запрет ещё на `docs/runs/`. Остальной текст и хвост «Приёмка вернула работу…» — слово в слово |
| 4 | `accept(wt)` | кусок `run_one` (строки ~268–275) | логика одинакова | повтор приёмщика при «не отделил», расход по `money`, чтение последнего отчёта из `route/acceptance/`. В v1 это не функция, а код внутри цикла |
| 5 | `scenarios(wt)` | кусок `run_one` (~247–253) | вызов один и тот же: `holdout.py write wt --words route/words.md` | v1 ещё пропускает сценариста, если сценарии уже есть (`holdout.py count`) — повтор после сбоя |
| 6 | `prepare(item, run_id, base)` | `worktree(n, words, base)` | 0.75 | одна схема: worktree с веткой, `ROUTE.md` из шаблона, `route/words.md`. night проверяет код `git worktree add` и падает с причиной, v1 — нет; имена веток `night/<id>` и `v1/<nn>` |
| 7 | `ROUTE` (шаблон) | `ROUTE` (шаблон) | разница в 3 строках | заголовок, «Масштаб», у v1 строка «Бюджет: $2 на строителя» |
| 8 | `alarms(wt, base)` | `alarm_kinds(wt, base)` | 0.64 | один вызов `alarms.py --json`; night возвращает сигналы целиком, v1 — только виды. v1 вызывает `alarms.py` из `ROOT`, night — из `HOME` |
| 9 | константа `TESTS` | константа `TESTS` | строка одинакова | — |

Не дубли, хотя имена совпадают:
- `forecast`: v1 уже вызывает `night.forecast` через импорт — повтора нет, но есть зависимость v1 → night;
- `plant`: night подкладывает один файл с `except: pass` (проверка сигналов), v1 портит добавленные строки
  мутациями (проверка приёмки и аудита) — у них разные задачи.

Вызов строителя (`claude -p`) тоже не дубль в узком смысле. v1 `claude()` идёт через `--output-format json` с
`--max-budget-usd`, night `builder()` — через `stream-json` ради замера окна подписки. Общая часть —
список инструментов и разбор `total_cost_usd`.

## Что вынести, если В6 решит

Кандидат — новый модуль `tools/runner.py` или `scripts/`, если правила проекта позволят:
- `sh`: с `env` параметром;
- `money`;
- `TESTS`;
- `builder_prompt(wt, words, returned, scope)`: различие v1 и night — параметр `scope`;
- `prepare_worktree(branch, wt, base, route_text, words_line)`: с проверкой кода, как у night;
- `scenarios(wt, reuse=False)`: `reuse` — повтор после сбоя, как у v1;
- `accept(wt)`: как у night, v1 переходит на вызов;
- `alarms(wt, base)`: v1 берёт виды из результата.

Около 90 строк повторяющегося кода уходят в один модуль. Тесты `test_night` и `test_v1` подменяют эти функции
по имени модуля (`mock.patch.object(night, "scenarios")`). Поэтому после выноса подмены должны идти по месту
вызова — это основная цена правки. Её делает владелец `tools/v1.py` вместе с «Dark factory», одним коммитом.
