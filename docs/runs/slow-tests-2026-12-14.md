# Медленные тесты Проводника, 14.12.2026

Замер на чистом снимке `HEAD` (`git archive`, до `5558c3a`), по каждому тесту — время от `startTest` до `stopTest`.
Всего **846 тестов, сумма 81 с**, ошибок нет. Скрипт замера лежит вне репозитория: свой `TestResult`
с `perf_counter` поверх `unittest discover`. Повторить без скрипта: `python3 -m unittest discover -s tests --durations 10`
(есть в unittest с Python 3.12).

## 10 самых медленных тестов

| № | Тест | с |
|---|---|---|
| 1 | `test_page.PageTest.test_measure_page_recounts_from_files_and_catches_a_wrong_number` | 0.98 |
| 2 | `test_hooks.GuardTests.test_shell_commands_that_destroy_a_test_are_denied` | 0.96 |
| 3 | `test_rules.WorkChecksTest.test_patch_loop_looks_only_at_last_twelve_commits_and_names_the_hottest` | 0.93 |
| 4 | `test_holdout.AcceptTests.test_accept_word_is_checked_against_the_count` | 0.77 |
| 5 | `test_hooks.GuardMoreTests.test_more_shell_forms_that_destroy_a_test` | 0.75 |
| 6 | `test_rules.WorkChecksTest.test_drift_fifteen_code_commits_without_a_recorded_check` | 0.73 |
| 7 | `test_night.NightTest.test_cloud_clone_without_night_branches_still_skips_taken_task` | 0.69 |
| 8 | `test_page.PageTest.test_night_runs_from_main_and_night_branches_and_goals` | 0.66 |
| 9 | `test_stack_library.Shipped.test_cli` | 0.59 |
| 10 | `test_measure.MutantsTest.test_measure_counts_killed_in_a_copy_of_the_saved_tree` | 0.59 |

Вместе 10 тестов дают около 8 с из 81. **Медленных одиночек нет.** Время уходит на сотни тестов по 0,05–0,3 с,
и почти в каждом запускается подпроцесс: `python3` хука или скрипта, `git init` и `commit`. Ускорять отдельные тесты
почти бесполезно.

## По модулям (первые 8)

| Модуль | Тестов | с | мс на тест |
|---|---|---|---|
| `test_turn_hooks` | 87 | 16.0 | 184 |
| `test_hooks` | 60 | 11.1 | 185 |
| `test_night` | 44 | 10.6 | 240 |
| `test_holdout` | 19 | 6.9 | 364 |
| `test_sign` | 24 | 6.0 | 249 |
| `test_page` | 10 | 5.3 | 528 |
| `test_fresh` | 28 | 5.2 | 187 |
| `test_rules` | 39 | 4.0 | 102 |

## Что действительно ускоряет: прогон по файлам параллельно

Проверено на том же снимке: каждый `tests/test_*.py` — отдельным процессом, по 4 одновременно:

```bash
ls tests/test_*.py | xargs -P 4 -n 1 sh -c 'python3 -W error::ResourceWarning -m unittest discover -q -s tests -p "$(basename "$1")"' _
```

Подряд — **87 с**, параллельно по 4 — **41 с**. Ни один тест не упал из-за соседства. Повтор: 35 с, код 0. Если упал хоть один файл,
`xargs` выходит с ненулевым кодом (проверено подложенным падающим тестом: на macOS 1, в GNU 123), так что для CI команда годится.
- Вызов `-m unittest tests.test_control_chars` (модулем, не через `discover`) падает: тест рассчитывает на путь `tests/`,
  который даёт `discover`. Поэтому в команде `discover -p <файл>`, а не имя модуля.
- Проверки не ослабляются: тот же набор, те же флаги. Меняется только то, что файлы идут одновременно.
- Чей это файл, решает диспетчер: `docs/TESTING.md`, CI в `.github/workflows/check.yml`.

## Мои файлы

| Модуль | Тестов | с | Решение |
|---|---|---|---|
| `test_v1` | 16 | 1,3 | не ускорял: `PlantTest.setUp` делает `git init` и `commit` (4 вызова git, ~40 мс). Шаблон репозитория на класс сэкономил бы ~0,4 с — 0,5 % набора, не стоит правки файла, который сейчас разбирает В6 |
| `test_steps` | 23 | 1,0 | не ускорял: самые долгие — подпись отчёта через `sign.py` подпроцессом (0,1–0,2 с), это и проверяется |
| `test_autonomy` | 31 | 0,05 | быстрый |

Ни один мой тест не входит в первые 15.

## Авторам (если ускорять поштучно)

- `test_turn_hooks` (16 с на 87) и `test_hooks` (11 с на 60): каждый тест запускает хук отдельным `python3`.
  Где проверяется логика, а не связка с Claude Code, хук можно звать в процессе (`main()` с подменой stdin).
  Связку подпроцессом оставить в одном-двух тестах на хук.
- `test_night` (10,6 с на 44) и `test_holdout`, `test_sign`: временный git-репозиторий в каждом `setUp`. Можно собрать
  шаблон один раз в `setUpClass` и копировать (`shutil.copytree`).
- `test_page.test_measure_page_recounts…` (1 с) и `test_rules.test_patch_loop…` (0,9 с) строят историю из десятков
  коммитов. Её можно собрать один раз на класс.
