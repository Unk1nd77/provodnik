# Предложение в очередь ночей, часть 3 (14.12.2026, «Библиотека»)

Очередь кончается на прогоне 6. Ниже десять строк того же класса, что `docs/runs/night-queue.md`: малая правка,
измеримое правило, тест; без денег, секретов и сети в тестах. Это настоящий долг ночи 14.12: ревью
(`docs/runs/review-2026-12-14.md`), наблюдатель (`docs/runs/observer-2026-12-14.md`) и сбои
(`docs/runs/hook-failures-2026-12-14.md`). В саму очередь не внесены: вносит диспетчер или владелец.

Размер — урок прогона 5. Задачу на два файла с выносом общей функции вернули: 8 из 10 за три круга. Поэтому каждая
строка ниже — **один файл кода и его тест**, без выноса и переноса кода между файлами.

Восемь невнесённых строк предложения 2 (alarms, radar, cost, registry, decisions ×2, steps ×2) здесь не повторены.

Выжившие логические мутанты ядра в строки не вошли. «Описание» ещё мерит ядро, а в `mutants-2026-12-14.md` пока
только autonomy, price, factory и fences, и логических выживших там не осталось (`ac8a35e`). Строки по ядру —
следующим предложением, после замера.

## Строки (готовы к переносу)

```
- [ ] `tools/night.py run --tasks`: нечисло или пропущенное значение (`--tasks abc`, `--tasks` в конце) — «--tasks ждёт число больше нуля» и код 2 (сейчас Traceback ValueError/IndexError из `int(args[…])`). Тест: оба вызова — код 2, нет «Traceback»; `--tasks 2` — как раньше.
- [ ] `tools/night.py nights()`: если у первой задачи запуска нет замера окна (`start` пуст), следующая задача не начинается — строка «потолок: окно не измерено, следующая задача не начата» (сейчас каждая следующая считает потолок от своего начала, общий потолок не держится; ревью 8б). Тест: первая ночь без `start` — вторая не вызвана, причина в строке.
- [ ] `tools/night.py fetch_nights`: `git fetch` идёт с `GIT_TERMINAL_PROMPT=0` в окружении (сейчас при локальном запуске без ключа fetch ждёт пароль до таймаута 180 с; ревью 2). Тест: подменённый `sh` получил `env` с `GIT_TERMINAL_PROMPT=0`.
- [ ] `scripts/hooks/guard.py shared_index`: git после `env`, `sudo`, `command`, `time`, `nice`, `xargs` (и `env A=1 git …`) разбирается как git (сейчас `env git stash` в папке Проводника проходит, `git stash` — отказ; ревью 9). Тест: шесть префиксов с `git stash` — отказ; `echo env git stash` — пропуск.
- [x] (сделано eb0242b — не переносить) `scripts/price.py check`: подложенные задачи (`planted: true`) не входят в «последние N» (сейчас входят: `check` с одной подложенной строкой даёт total 1; `spread` их уже не берёт — 5b4fd83). Тест: 2 настоящие и 1 подложенная — total 2.
- [ ] `scripts/observe.py --fetch`: перед чтением веток — `git fetch origin '+refs/heads/night/*:refs/remotes/origin/night/*'` с `timeout=60` и `GIT_TERMINAL_PROMPT=0`. Сбой fetch — строка «ветки не обновлены: <причина>» в отчёте, разбор идёт по тому, что есть (сейчас в облачном клоне веток нет, и наблюдатель видит 0 прогонов; ревью 10). Тест: подменённый `subprocess.run` с TimeoutExpired — отчёт с этой строкой, код 0.
- [ ] `scripts/hooks/session_start.py`: если `~/.claude/provodnik/trace-send.log` содержит «не дошло до Langfuse», хук начала сессии говорит одной строкой «трассы не доходят до Langfuse: N записей, последняя отправка <время>» (сейчас 4783 записи videogen-tg не дошли молча: hook-failures-2026-12-14.md). Тест: HOME во временной папке — с такой строкой в журнале отправки сообщение есть, без неё нет.
- [ ] `scripts/hooks/journal.py write`: журнал сбоев больше 1 МБ переезжает в `hook-errors.log.1`, как `fences.jsonl` (сейчас растёт без предела, а хук начала сессии читает его при каждом запуске). Тест: журнал на 1 МБ + 1 байт — после записи новый файл с одной строкой и `.1` рядом.
- [ ] `scripts/hooks/fences.py unused --hook gate|guard|stop`: правила одного хука (сейчас список 48 из 52 правил одним куском — наблюдатель 14.12 не может предложить разбор по хуку). Тест: `--hook stop` — только правила хука конца хода, число в итоговой строке «из <правил хука>»; неизвестный хук — код 2.
- [ ] `scripts/factory.py check`: процесс «ночь» в `processes` и раздел `night` говорят одно и то же — `runner` и `queue` совпадают (сейчас они пишутся дважды, расхождение не замечается). Тест: в третьей фабрике другой `queue` у процесса — замечание «night и processes:ночь — разные queue».
- [ ] `scripts/alarms.py`: сигнал «правка ограды» — diff трогает `.github/`, `scripts/hooks/`, `hooks/`, `factory.json`, `tools/night.py`, `tools/runner.py`, `scripts/holdout.py` или `scripts/alarms.py`, а слова задачи (`--words`) этот путь не называют (сейчас такая правка проходит без сигнала: night-threats-2026-12-14.md, п. 5–6). Тест: правка `scripts/hooks/guard.py` при словах про `price.py` — сигнал; при словах с `guard.py` — нет. Судья: лучше днём или с ревью.
- [ ] `scripts/alarms.py`: секрет в сообщении коммита — сигнал смотрит и `git log <база>..HEAD --format=%B` (ENV_PRINT и шаблоны `sk-`, `ghp_`, `github_pat_`, `AKIA`), не только diff (сейчас сообщение строителя уходит в публичный репозиторий без проверки: п. 9). Тест: коммит с `ghp_` и 36 знаками в сообщении — сигнал; обычное сообщение — нет.
```

## Как проверено (14.12, main 5b4fd83)

| № | Команда или чтение | Сейчас |
|---|---|---|
| 1 | `python3 tools/night.py run --tasks abc` | Traceback `ValueError: invalid literal for int()` |
| 2 | чтение `nights()` в `tools/night.py`: `if start is None: start = logs[-1].get("start")` | если `start` пуст, общий потолок не задан |
| 3 | `grep GIT_TERMINAL tools/night.py tools/runner.py` | пусто (таймаут fetch уже ловится — 0c5c840 и позже) |
| 4 | `guard.shared_index("env git stash", ROOT)`; `("sudo git stash", ROOT)` | `None`, `None`; без префикса — «git stash» |
| 5 | `price.check([{"usd": 0.1, "planted": true, "forecast": …}])["total"]` | 1 |
| 6 | `grep fetch scripts/observe.py` | пусто |
| 7 | `grep -n "trace-send\|Langfuse" scripts/hooks/session_start.py` | пусто; `trace-send.log`: «4783 записей не дошло до Langfuse» |
| 8 | `grep -n "getsize" scripts/hooks/journal.py` | пусто: ротации нет |
| 9 | `python3 scripts/hooks/fences.py unused --hook gate` | ключ не знает: 48 из 52 всех хуков |
| 10 | чтение `check_night` в `scripts/factory.py` | с `processes` не сверяется |

Не взяты, уже сделано:
- выбор отчёта приёмки `sorted(names)[-1]` (ревью 1) — `runner.report_order`;
- `TimeoutExpired` в fetch (ревью 2) — ловится;
- `v1.audit` на `stream-json` (ревью 6) — сделано.

Не взяты по другой причине:
- признак разбора `autonomy.reviewed` (ревью 7) — его взяло «Описание»;
- `git commit` без путей отдельным вызовом — у владельца в воротах;
- подсказка облачной задачи пушить все ветки (ревью 8) — это настройка триггера, не код.
