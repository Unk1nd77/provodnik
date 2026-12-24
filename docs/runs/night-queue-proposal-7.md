# Предложение в очередь ночей, часть 7 (24.12.2026)

Двадцать строк класса «правка скрипта». Зона — скрипты, которых прошлые пачки почти не касались:
`scripts/registry.py`, `library.py`, `install_hooks.py`, `status.py`, плюс остатки в `etalon.py`, `trace.py`,
`cost.py`, `steps.py`, `tools/page.py`, `tools/measure_cost_memory.py`. В очередь не внесены: вносит диспетчер.

Как отбирались. Каждая строка воспроизведена 24.12 на main 798067a: копия репозитория (`git archive HEAD`)
во временной папке вне рабочей копии, временный `HOME`, без сети и ключей. Что увидел — в скобках «сейчас …»,
команда — в «Воспроизвести» (`<копия>` — корень копии, `<пусто>` — пустая временная папка). Правило размера
прежнее: **один файл кода и его тест**, один узкий случай, 5–15 минут строителя. Тест в каждой строке красный
до правки. Строки не повторяют очередь и сделанное: сверено с `docs/runs/night-queue.md` целиком.

Оговорки. Строки про `tools/page.py` задевают `tests/test_page.py` — тесты «Описания», перед внесением
согласовать. Оград (`guard.py`, `gate.py`, `alarms.py`, `holdout.py`) в пачке нет: ни одна строка проверку не
ослабляет. Не проверялись битые `route/gates.json` и хранилище подписей: сторож не даёт писать их из оболочки.

## scripts/registry.py

- [ ] `scripts/registry.py list`: опция `--stage`, `--kind` или `--layer` без значения — «--stage ждёт значение» и код 2 (сейчас `list --stage` — Traceback IndexError из `args[args.index(flag) + 1]`, код 1). Тест в `tests/test_registry.py`: три вызова отдельным процессом — код 2, нет «Traceback», имя опции в выводе; `list --stage <известный этап>` — как раньше. Воспроизвести: `python3 scripts/registry.py list --stage`.
- [ ] `scripts/registry.py hire|fire|brigade`: `--project` без значения — «Нужна папка проекта: --project <папка>» и код 1, как при отсутствии опции (сейчас `hire architect --project` — Traceback IndexError из `sys.argv[sys.argv.index("--project") + 1]`). Тест в `tests/test_registry.py`: `hire architect --project` и `brigade --project` отдельным процессом — код 1, нет «Traceback», фраза есть. Воспроизвести: `python3 scripts/registry.py hire architect --project`.
- [ ] `scripts/registry.py list` с неизвестной опцией — «неизвестная опция: --bda; есть --stage, --kind, --layer» и код 2 (сейчас `list --bda` печатает весь реестр, код 0 — опечатка в `--kind` выглядит как неотобранный список). Тест в `tests/test_registry.py`: `list --bda` — код 2, карточек в stdout нет; `list` и `list --kind agent` — как раньше. Воспроизвести: `python3 scripts/registry.py list --bda; echo $?` → 0.

## scripts/library.py

- [ ] `scripts/library.py find <слова> -n abc` — «-n ждёт число карточек больше нуля» и код 2 (сейчас Traceback ValueError из голого `int()`, код 1; у `stack_library.py find` это уже строка и код 2). Тест в `tests/test_library.py`: `find x -n abc` отдельным процессом — код 2, нет «Traceback»; `find x -n 5` — как раньше. Воспроизвести: `python3 scripts/library.py find x -n abc`.
- [ ] `scripts/library.py find <слова> -n`: ноль и отрицательное — «-n ждёт число карточек больше нуля» и код 2 (сейчас `find x -n -1` печатает весь каталог — 7218 строк, а `find x -n 0` — «в каталоге пусто — библиотека этого не знает», хотя `find x` находит 20 карточек: агент получает ложное «пусто» и пишет по памяти). Не-число в этой задаче не трогать. Тест в `tests/test_library.py`: `-n 0` и `-n -1` — код 2, в выводе нет «пусто»; `-n 1` — одна карточка. Воспроизвести: `python3 scripts/library.py find x -n 0`.
- [ ] `scripts/library.py find <слова> --kind <вид>`: вид не из `skill`, `agent`, `instruction`, `link` — «вид bogus неизвестен; есть skill, agent, instruction, link» и код 2 (сейчас `find x --kind bogus` — «в каталоге пусто — библиотека этого не знает», код 0: опечатка в виде выглядит как пробел библиотеки). Тест в `tests/test_library.py`: `--kind bogus` — код 2, четыре вида в выводе, нет «пусто»; `--kind skill` — как раньше. Воспроизвести: `python3 scripts/library.py find x --kind bogus; echo $?` → 0.

## scripts/install_hooks.py

- [ ] `scripts/install_hooks.py --settings` без пути — «--settings ждёт файл» и код 2, настройки не тронуты (сейчас Traceback IndexError, код 1). Тест в `tests/test_install_hooks.py` с временным `HOME`: вызов отдельным процессом — код 2, нет «Traceback», файла настроек в `HOME` не появилось. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/install_hooks.py --settings`.
- [ ] `scripts/install_hooks.py` с неизвестной опцией — «неизвестная опция: --remvoe; есть --settings, --remove» и код 2, настройки не тронуты (сейчас `--remvoe` — «Хуки Проводника подключены: …/.claude/settings.json, групп Проводника 4», код 0: опечатка в `--remove` ставит хуки вместо того, чтобы убрать). Тест в `tests/test_install_hooks.py` с временным `HOME`: `--remvoe` — код 2, файла настроек нет; `--remove` и запуск без опций — как раньше. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/install_hooks.py --remvoe; echo $?` → 0.
- [ ] `scripts/install_hooks.py --settings <папка>`: путь — папка, а не файл — «Не сделано: <путь> — папка, нужен файл настроек — настройки не тронуты» и код 1, как для битого JSON (сейчас Traceback IsADirectoryError). Тест в `tests/test_install_hooks.py`: `--settings <временная папка>` — код 1, нет «Traceback», «Не сделано» в выводе, папка пуста, как была. Воспроизвести: `python3 scripts/install_hooks.py --settings <пусто>`.

## scripts/etalon.py

- [ ] `scripts/etalon.py put`: поле `id` — не строка (`{"id": 5}`) — замечание «id — строка» и «Ничего не записано», код 1, без Traceback (сейчас Traceback TypeError «expected string or bytes-like object, got 'int'»; у `solve` та же строка даёт обычное замечание). Тест в `tests/test_etalon.py`: `put` со строкой `{"id": 5}` на копии данных во временной папке — код 1, нет «Traceback», файл эталона не изменился. Воспроизвести: `echo '{"id": 5}' | python3 scripts/etalon.py put`.
- [ ] `scripts/etalon.py solved` с неизвестной опцией (`solved --bad`) — «неизвестная опция: --bad» и код 2, как уже сделано у `list` (сейчас опция идёт как слово отбора: «Решений: 0 из 15.» и код 0 — опечатка выглядит как «такого не решали»). Тест в `tests/test_etalon.py`: `solved --bad` — код 2; `solved` и `solved слово` — как раньше. Воспроизвести: `python3 scripts/etalon.py solved --bad; echo $?` → 0.
- [ ] `scripts/etalon.py find <eco:пакет>` с пустым именем пакета (`find pypi:`) — «нужен пакет вида eco:имя» и код 1 (сейчас пустое имя совпадает с каждой строкой, где есть `pypi:`: 338 строк вывода, 48 строк эталона под «НЫНЕШНИЙ СТАНДАРТ», код 0). Тест в `tests/test_etalon.py`: `find pypi:` и `find npm:` — код 1, в выводе нет «НЫНЕШНИЙ СТАНДАРТ»; `find pypi:django` — как раньше. Воспроизвести: `python3 scripts/etalon.py find pypi: | wc -l` → 338.

## scripts/trace.py

- [ ] `scripts/trace.py tasks <файл>`: JSON без списка `tasks` или не объект — «Не сделано: <файл>: нужен объект со списком tasks» и код 1 (сейчас файл `{}` — Traceback KeyError 'tasks', файл `[1]` — Traceback AttributeError; битый JSON уже даёт «Не сделано»). Тест в `tests/test_trace.py` с временным `HOME` (ключей Langfuse нет, сеть не нужна): оба файла отдельным процессом — код 1, нет «Traceback», «Не сделано» в выводе. Воспроизвести: `echo '{}' > t.json; HOME=$(mktemp -d) python3 scripts/trace.py tasks t.json`.
- [ ] `scripts/trace.py digest --max`: ноль и отрицательное — «--max ждёт число больше нуля» и код 2 (сейчас `--max -5` на `tests/data/with_subagent.jsonl` печатает 931 байт — больше, чем вся выжимка без опции, 436 байт: хвост и начало выводятся дважды; `--max 0` — пустое начало, пометка «вырезано» и весь текст). Тест в `tests/test_trace.py`: `--max 0` и `--max -5` — код 2, stdout пуст; `--max 300` — как раньше. Воспроизвести: `python3 scripts/trace.py digest tests/data/with_subagent.jsonl --max -5 | wc -c` → 931.

## tools/page.py

- [ ] `tools/page.py --out <папка>`: путь — существующая папка — «--out ждёт файл, а <путь> — папка» и код 2, страница не собирается (сейчас Traceback IsADirectoryError после сборки, код 1). Тест в `tests/test_page.py` (согласовать с «Описанием»): `--out <временная папка>` — код 2, нет «Traceback»; `--out <папка>/p.html` — как раньше. Воспроизвести: `HOME=$(mktemp -d) python3 tools/page.py --out <пусто>`.
- [ ] `tools/page.py` с неизвестной опцией — «неизвестная опция: --jsno» и код 2 (сейчас `--jsno` печатает HTML-страницу в stdout, код 0 — программа, ждущая JSON, получает разметку; лишнее слово без «--» тоже молча пропускается). Тест в `tests/test_page.py` (согласовать с «Описанием»): `main(["--jsno"])` — код 2, stdout пуст; `--json` и `--public` — как раньше. Воспроизвести: `HOME=$(mktemp -d) python3 tools/page.py --jsno | head -1` → `<!DOCTYPE html>`.

## scripts/cost.py, scripts/steps.py, scripts/status.py, tools/measure_cost_memory.py

- [ ] `scripts/cost.py` с неизвестной опцией — «неизвестная опция: --jsno; есть --since, --json» и код 1 до чтения записей (сейчас `cost.py <папка> --jsno` молча работает как без опции: текст вместо JSON, код 0). Тест в `tests/test_cost.py` с подменённой папкой записей: `--jsno` — код 1, опция названа в выводе; `--json` и `--since 2026-12-01` — как раньше. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/cost.py <пусто> --jsno; echo $?` → 0.
- [ ] `scripts/steps.py list <проект>`: несуществующая папка или папка без ROUTE.md — «Не сделано: в <путь> нет ROUTE.md» и код 1, как у `pass` (сейчас `list /nope-xyz` — «В таблице шагов нет колонки «Проверка»… Переходы в порядке.» и код 0: опечатка в пути выглядит как проект без долгов). Тест в `tests/test_steps.py`: несуществующая папка и пустая временная — код 1, в выводе нет «в порядке»; проект с ROUTE.md — как раньше. Воспроизвести: `python3 scripts/steps.py list /nope-xyz; echo $?` → 0.
- [ ] `scripts/status.py`: аргумент, начинающийся с «--» (кроме `--help`), — «неизвестная опция: --bad» и код 2 (сейчас опция читается как папка: «В <текущая папка>/--bad нет ROUTE.md: Проводник здесь ещё не работал.», код 0). Тест в `tests/test_status.py` (новый файл): `status.py --bad` отдельным процессом — код 2, в выводе нет «ROUTE.md»; `--help` — код 0; папка без ROUTE.md — как раньше. Воспроизвести: `python3 scripts/status.py --bad; echo $?` → 0.
- [ ] `tools/measure_cost_memory.py` с неизвестной опцией — «неизвестная опция: --odl; есть --project, --old» и код 1 (сейчас `--odl` молча отбрасывается, и замер идёт новым способом: в выводе `"способ": "cost.turns_of"` вместо `trace.parse (до 215d8ab)` — сравнение «до / после» даёт два одинаковых замера). Тест в `tests/test_measure_cost_memory.py`: `<запись> --odl` на `tests/data/with_subagent.jsonl` — код 1, stdout пуст; `--old` и запуск без опций — как раньше. Воспроизвести: `python3 tools/measure_cost_memory.py tests/data/with_subagent.jsonl --odl`.

Двадцать строк: registry.py — 3, library.py — 3, install_hooks.py — 3, etalon.py — 3, trace.py — 2, page.py — 2,
cost.py, steps.py, status.py, measure_cost_memory.py — по 1. Проверены и оставлены без строк: `stack_library.py`,
`observe.py`, `factory.py`, `precheck.py`, `autonomy.py`, `holdout.py count`, `sign.py`, `decisions.py` — разбор
опций и ошибки входа там уже словами скрипта.
