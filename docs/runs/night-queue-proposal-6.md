# Предложение в очередь ночей, часть 6 (18.12.2026, «Dark factory»)

Двадцать строк класса «правка скрипта» в зоне `tools/night.py`, `tools/runner.py`, `tools/page.py`,
`tools/precheck.py` (дефектов не найдено), `scripts/trace.py`, `radar.py`, `etalon.py`, `fresh.py`, `defects.py`. В очередь не внесены:
вносит диспетчер по слову владельца.

Как отбирались. Каждая строка воспроизведена 18.12 на main b710bbb: скрипт запускался с временным `HOME`, без сети
и без ключей. Запуски — в строке «Воспроизвести». Правило размера то же, что в части 3: **один файл кода и его тест**,
без выноса кода между файлами, 5–15 минут строителя. В каждой строке названы тест, красный до правки и зелёный
после, и то, что не должно сломаться. Строки не повторяют очередь и сделанное: `--help` у всех скриптов, `radar --days abc`,
`decisions`/`steps` с несуществующей папкой, `night.py --tasks`, `fetch` с `GIT_TERMINAL_PROMPT`.

Строка про `tools/page.py` (18) задевает `tests/test_page.py` — тесты «Описания». Перед внесением — согласовать с ним.
Строки 1–5 правят `tools/night.py`, то есть судью ночи. Правка идёт на ветке и действует только после слияния, но
ревью по ним лучше днём.

## tools/night.py

- [ ] `tools/night.py run`: числовые опции `--cap` и `--stop-at` с не-числом или без значения — «--cap ждёт число» (или «--stop-at …») и код 2, без Traceback (сейчас `float(args[…])`: `--cap abc` — ValueError, `--stop-at` в конце — IndexError). Тест в `tests/test_night.py`: `main(["run", "--cap", "abc"])` и `main(["run", "--stop-at"])` — код 2, сообщение в stderr, `night()` не вызван. Воспроизвести: `python3 tools/night.py run --cap abc` → Traceback ValueError.
- [ ] `tools/night.py run`: `--task` и `--label` без значения — «--task ждёт слова задачи» / «--label ждёт метку» и код 2 (сейчас IndexError). Тест в `tests/test_night.py`: оба вызова — код 2, `night()` не вызван; `--task "слова" --label x` — как раньше. Воспроизвести: `python3 tools/night.py run --label` → Traceback IndexError.
- [ ] `tools/night.py merge-check --out` без имени файла — «--out ждёт файл» и код 2 до разбора веток (сейчас IndexError, причём после минут CI). Тест в `tests/test_night.py`: `main(["merge-check", "--out"])` — код 2, `merge_check` не вызван. Воспроизвести: `python3 tools/night.py merge-check --out` → Traceback IndexError.
- [ ] `tools/night.py queue --lint <файл>`: несуществующий файл — «файла нет: <путь>» и код 2 (сейчас «Строк: 0, не прошли проверку: 0» и код 0 — опечатка в пути выглядит как чистая очередь). Тест в `tests/test_night.py`: несуществующий путь — код 2 и путь в выводе; существующий пустой файл — как раньше, код 0. Воспроизвести: `python3 tools/night.py queue --lint /нет/такого.md` → код 0.
- [ ] `tools/night.py merge-check`: в начале убирает свои брошенные копии `~/night-work/merge-check-*` (они остаются, если процесс убили: 16.12 так осталась `merge-check-ed6f958`). Убирать только копии из `git worktree list` с этим префиксом в `WORK`, чужие пути не трогать. Тест в `tests/test_night.py`: заранее созданная копия `WORK/merge-check-<хеш>` после `merge_check` исчезает из `git worktree list`, копия с другим именем остаётся. Воспроизвести: убить `merge-check` посреди CI — `git worktree list` показывает `merge-check-…`.

## tools/runner.py — вычистка секретов из текста аудита (`scrub`)

- [ ] `tools/runner.py scrub`: токен после «Bearer» вычищается целиком (сейчас `Authorization: Bearer <32 знака>` → `Authorization: [вычищено] <32 знака>`: вычищается слово Bearer, токен остаётся). Тест в `tests/test_runner.py`: строка заголовка с Bearer и токеном (токен в тесте собрать из частей) — токена в выводе нет, «Authorization» есть. Воспроизвести: `python3 -c "import sys; sys.path.insert(0,'tools'); import runner; print(runner.scrub('Authorization: Bearer ' + 'a'*32))"` → токен в выводе.
- [ ] `tools/runner.py scrub`: пароль в адресе `https://<имя>:<пароль>@<хост>/…` заменяется на `https://<имя>:[вычищено]@<хост>/…` (сейчас остаётся как есть; аудитор с `Bash(git:*)` видит адрес remote). Тест в `tests/test_runner.py`: адрес с паролем — пароля нет, хост и путь есть; адрес без пароля — без изменений. Воспроизвести: `scrub` на адресе вида `https://u:p4ss@github.com/x.git` → пароль в выводе.
- [ ] `tools/runner.py SECRET`: ещё два вида ключей — Google (`AIza` + 35 знаков) и GitLab (`glpat-` + 20 знаков) (сейчас оба проходят как есть). Тест в `tests/test_runner.py`: оба вида (собраны из частей) — вычищены; слово `AIza` без хвоста и `glpat-` без хвоста — не тронуты. Воспроизвести: `scrub('glpat-' + 'a'*20)` → без изменений.

## scripts/trace.py

- [ ] `scripts/trace.py digest --max abc` — «--max ждёт число» и код 2 (сейчас «Не сделано: invalid literal for int() with base 10: 'abc'», код 1 — текст Python вместо слов скрипта). Тест в `tests/test_trace.py`: `--max abc` — код 2, «--max ждёт число» в выводе; `--max 1000` — как раньше. Воспроизвести: `python3 scripts/trace.py digest x.jsonl --max abc`.
- [ ] `scripts/trace.py digest` на файле, где нет ни одного хода разговора, — «это не запись разговора Claude Code» и код 1, как у `counts` (сейчас `digest /dev/null` — пустой вывод и код 0, а `counts /dev/null` — сообщение и код 1). Тест в `tests/test_trace.py`: пустой файл и файл с одной строкой `{}` — у `digest` код 1 и та же фраза, что у `counts`. Воспроизвести: `python3 scripts/trace.py digest /dev/null; echo $?` → 0.

## scripts/radar.py

- [ ] `scripts/radar.py --days` ноль или отрицательное — «--days ждёт число больше нуля» и код 2 (сейчас `--days -1` принимается: `digest` удаляет старые `digest-*` и пишет пустой дайджест; `--days 0` работает как «без ограничения» — находка аудита ночи 14-12). Тест в `tests/test_radar.py` с временным `HOME`: `digest --days 0` и `--days -1` — код 2, файлы `digest-*` в папке Радара не тронуты. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/radar.py digest --days -1` → код 0.
- [ ] `scripts/radar.py topics --top abc`: опция разбирается до работы, при ошибке в stdout ничего нет (сейчас сначала печатается «Упоминаний: 0, разных тем: 0…», потом код 2 — находка аудита ночи 14-12). Тест в `tests/test_radar.py`: `topics --top abc` — код 2, stdout пуст, «--top ждёт число» в stderr. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/radar.py topics --top abc` → строка «Упоминаний» перед ошибкой.
- [ ] `scripts/radar.py pull <вид:имя>` с неизвестным видом — «вид nosuch неизвестен; известные: …» (перечислены виды из кода) и код 2 до сбора (сейчас «nosuch:src не читается: KeyError 'nosuch'» и код 0). Тест в `tests/test_radar.py` (сети нет: ошибка до сбора): `pull nosuch:src` — код 2, в выводе каждый известный вид. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/radar.py pull nosuch:src; echo $?` → 0.
- [ ] `scripts/radar.py match` без слов — строка справки про `match <слово>` и код 1 (сейчас «В запасе Радара по этим словам ничего нет» и код 0 — не отличить от пустого запаса). Тест в `tests/test_radar.py`: `match` без слов — код 1; `match слово` на пустом запасе — как раньше, код 0. Воспроизвести: `HOME=$(mktemp -d) python3 scripts/radar.py match; echo $?` → 0.

## scripts/etalon.py, scripts/fresh.py, scripts/defects.py

- [ ] `scripts/etalon.py versions <проект>`: несуществующая папка — «папки нет: <путь>» и код 1 (сейчас «Зависимостей: 0…» и код 0 — опечатка выглядит как проект без зависимостей). Тест в `tests/test_etalon.py`: несуществующая — код 1 и путь в выводе; пустая существующая — как раньше, код 0. Воспроизвести: `python3 scripts/etalon.py versions /нет/такой; echo $?` → 0.
- [ ] `scripts/fresh.py --project <папка>`: несуществующая папка — одна строка «папки нет: <путь>» и код 1 до обращений в сеть (сейчас печатается вся справка — непонятно, что не так). Тест в `tests/test_fresh.py`: подменённый сетевой вызов не вызван, вывод — одна строка с путём, код 1. Воспроизвести: `python3 scripts/fresh.py --project /нет/такой` → справка целиком.
- [ ] `scripts/defects.py <проект>`: битый `route/gates.json` — «Не сделано: route/gates.json не читается (…) — восстанови файл из гита» и код 1, без Traceback (сейчас текст тот же, но через необработанный ValueError с трассой). Тест в `tests/test_defects.py`: проект с ROUTE.md, одним коммитом и `route/gates.json` из `{bad` (файл писать из теста, не командой оболочки) — код 1, нет «Traceback», фраза есть; `--json` — так же. Воспроизвести: проект во временной папке с таким файлом, `python3 scripts/defects.py <папка>` → Traceback ValueError.

## tools/page.py, scripts/etalon.py

- [ ] `tools/page.py --out <путь>`: папки для файла нет — «папки нет: <папка>» и код 2, страница не собирается (сейчас Traceback FileNotFoundError после сборки). Тест в `tests/test_page.py` (согласовать с «Описанием»): `--out /нет/такой/p.html` — код 2, нет «Traceback». Воспроизвести: `python3 tools/page.py --out /нет/такой/p.html --project <папка с ROUTE.md>`.
- [ ] `scripts/etalon.py list` с неизвестной опцией (`list --bad`) — «неизвестная опция: --bad» и код 2 (сейчас опция идёт как слово отбора: «Строк: 0 из 58…» и код 0 — опечатка выглядит как «такой работы нет»). Тест в `tests/test_etalon.py`: `list --bad` — код 2; `list слово` и `list` — как раньше. Воспроизвести: `python3 scripts/etalon.py list --bad; echo $?` → 0.

## tools/night.py — разбор опций `runs`

- [ ] `tools/night.py runs` с неизвестной опцией — «неизвестная опция: <опция>; есть --jsonl» и код 2 (сейчас `runs --bad` молча печатает обычный отчёт, код 0 — опечатка в `--jsonl` даёт таблицу вместо JSON, и `price.py check` получает мусор). Тест в `tests/test_night.py`: `main(["runs", "--jsnol"])` — код 2; `runs` и `runs --jsonl` — как раньше. Воспроизвести: `python3 tools/night.py runs --jsnol; echo $?` → 0.

Двадцать строк: night.py — 6, runner.py — 3, trace.py — 2, radar.py — 4, etalon — 2, fresh, defects, page — по 1. `tools/precheck.py` проверен: разбор опций и ошибки уже в порядке, строк нет.
