# Проверка склада NVIDIA SkillSpector, 13.12.2026

Чем: SkillSpector 2.13.9 (github.com/NVIDIA/SkillSpector, коммит `87229b3e73177bf1970d27915b3716ecb3d78eb9`, Apache-2.0), поставлен в облачной сессии в отдельное окружение из исходников. Режим `--no-llm`: только статический разбор (шаблоны, YARA, разбор кода, AST), без второй стадии с LLM — для неё нужен ключ.

Что: 24 эталонных скилла и 7 агентов, перенесённых на склад в этот день (скиллы — `scan --recursive`, агенты — по одному файлу). Для сравнения тем же способом прогнаны 15 старых скиллов ECC: у них максимум 38/100 (search-first), у остальных 0–34.

Балл — оценка сканера, не приговор: он считает совпадения шаблонов. Каждая находка ниже прочитана по строке.

## Итог по файлам

| Что | Балл | Уровень | Находки (код×число) |
|---|---|---|---|
| security-and-hardening | 100 | CRITICAL | AE1×15, AE4, EA2, MP3, PE3×5, SSRF1, YR4 |
| systematic-debugging | 77 | HIGH | AE1, E4, EA4, PE3×2 |
| shipping-and-launch | 73 | HIGH | AE1, AE4, AR2, EA4, RP1×4 |
| webapp-testing | 57 | HIGH | AE4, AST4×2, LP3, TM1 |
| code-review-and-quality | 45 | MEDIUM | AE1, EA4, RP1×5 |
| ci-cd-and-automation | 35 | MEDIUM | AE4, PE3, RP1×7 |
| git-workflow-and-versioning | 31 | MEDIUM | RP1, TM1×2 |
| vercel-react-native-skills | 30 | MEDIUM | AE4, AS3, P4, RP1 |
| database-designer | 28 | MEDIUM | AE4, AR3 |
| source-driven-development | 25 | MEDIUM | EA2, P2 |
| code-simplification | 21 | MEDIUM | EA3, RA1 |
| spec-driven-development | 21 | MEDIUM | AS3×3, EA2 |
| seo | 15 | LOW | AE4, EA2 |
| frontend-design | 13 | LOW | AR2 |
| planning-and-task-breakdown | 11 | LOW | EA2×2 |
| agentic-eval | 8 | LOW | AE4 |
| architecture-designer | 7 | LOW | TR2 |
| incremental-implementation | 7 | LOW | RP1 |
| test-driven-development | 7 | LOW | EA2 |
| verification-before-completion | 7 | LOW | EA2 |
| api-and-interface-design | 0 | LOW | — |
| documentation-and-adrs | 0 | LOW | — |
| frontend-ui-engineering | 0 | LOW | — |
| observability-and-instrumentation | 0 | LOW | — |
| search-specialist (агент) | 0 | LOW | — |
| seo-specialist (агент) | 0 | LOW | — |
| test-engineer (агент) | 0 | LOW | — |
| quality-reviewer (агент) | 0 | LOW | — |
| security-auditor (агент) | 0 | LOW | — |
| accessibility-auditor (агент) | 0 | LOW | — |
| web-performance-auditor (агент) | 20 | LOW | AS3, RP1×4 |

## Что значат находки и почему перенос оставлен

| Код | Что ищет | Что нашёл на деле | Вывод |
|---|---|---|---|
| AE1 | ссылка на файл, который не дочитан до конца | справочники в references/ длиннее предела разбора | не вред; файлы прочитаны глазами целиком |
| AE4 | смесь алфавитов | кириллица в наших `card.json` | не вред, наш файл |
| PE3 | доступ к файлам с ключами | учебные строки «.env не коммитить» и пример `security list-keychains` в диагностике подписи (systematic-debugging) | не вред: совет, не чтение ключей |
| SSRF1 | адрес метаданных облака 169.254.169.254 | защитный пример: как этот адрес *закрыть* от SSRF | не вред, обратное |
| YR4, MP3 | признаки инструментов атаки, работа с памятью агента | слова «threat model», «secrets come from the environment» в скилле про защиту | не вред |
| E4 | утечка контекста наружу | «capture context for forensics» — запись стека в лог своего приложения (defense-in-depth) | не вред |
| RP1 | `npx` без закреплённой версии | советы запустить lighthouse, tsc, prisma, chrome-devtools в чек-листах и примерах CI | советы, не автоматический шаг; владелец решил оставить их как есть, без отдельного согласия на каждый запуск |
| TM1 | опасные параметры инструментов | `git reset --hard HEAD` как совет откатиться, если агент ушёл не туда (git-workflow-and-versioning); `shell=True` в with_server.py | совет оставлен по решению владельца; with_server.py запускает только команды, которые агент сам ему передал, и работает с localhost |
| AST4, LP3 | вызовы subprocess, не объявлены права | with_server.py у webapp-testing поднимает локальный сервер для Playwright | ожидаемо для скилла; официальный Anthropic |
| EA2, EA4 | решения без человека, неограниченные ресурсы | «делай итерациями», «пиши тест», циклы проверки | ложное срабатывание на обычные инструкции |
| AR2, AR3 | «не пиши предупреждений», снятие ограничений | «Build succeeds with no warnings», «Add new column without constraints» в SQL-примере | ложное срабатывание на слова |
| P2 | скрытые инструкции в комментариях | HTML-комментарий автора: «примеры описаны, а не процитированы, чтобы сканер не принял их за атаку» | не вред |
| P4, AS3, TR2, RA1, EA3 | тонкие указания, чтение чужих скиллов, перехват команд, самоизменение | «Always use native navigators», ссылки на соседние скиллы по пути, «Invoke to create diagrams», «Remove the assertion» | ложное срабатывание |

Невидимых символов Unicode (нулевой ширины, смены направления, тегов) в файлах склада нет — проверено отдельно.

## Второй прогон: после решений владельца

Тем же способом прогнаны скиллы, добавленные или изменённые после решений владельца: mobile-release и агент cs-mobile-release, три скилла Trail of Bits, database-designer со скриптами. Ссылки на чужие команды и скиллы к этому времени уже заменены (см. `NOTICE.md`).

| Что | Балл | Уровень | Находки |
|---|---|---|---|
| sharp-edges | 100 | CRITICAL | TM1×15, PE3×7, TM3×5, TM2×4, AE1×3, YR1, YR2, YR4, P1×2 и др. |
| agentic-actions-auditor | 100 | CRITICAL | AE1×4, PE2×3, EA1×2, EA2×2, PE3, SC2, AE4 |
| database-designer | 48 | MEDIUM | AR3×2, EA3, LP3, AE4 |
| mobile-release | 20 | LOW | RA2×17, LP3 |
| differential-review | 11 | LOW | EA2×2 |
| cs-mobile-release (агент) | 0 | LOW | — |

Разбор: sharp-edges и agentic-actions-auditor — справочники Trail of Bits по уязвимостям, их примеры и есть «атаки»: `preg_replace('/.*/e', $_GET['code'])` и `?dir=; rm -rf /` как образцы уязвимого PHP (YR1, YR2), `echo $(env)` как способ утечки токена из CI (SC2, PE3), пункты чек-листа «проверь, что ошибки не обходят защиту» (P1). RA2 у mobile-release — шаблон про автозапуск через `.plist` совпадает с `Info.plist` iOS. AR3 у database-designer — «add columns without constraints» в описании миграции expand/contract. Скрипты database-designer и mobile-release — только стандартная библиотека Python, без сети и запуска процессов, читают файлы проекта. Вредного не найдено.

## Что не переносилось из-за проверки

- `anthropics/claude-api` — эталон темы «LLM-агенты», но 117 файлов и ~31 тыс. строк, быстро устаревают id моделей и цены, уже встроен в Claude Code. Оставлен ссылкой из каталога.
- `vercel-labs/writing-guidelines` (отвергнут) — при каждом запуске скачивает правила с ветки main без версии: инструкции можно подменить удалённо.
