# Хуки плагина и settings.json: кто работает на самом деле (18.12.2026, «Библиотека»)

Факты 18.12, 16:40.
- В `~/.claude/plugins/installed_plugins.json` у provodnik@provodnik `installPath` — кэш
  `~/.claude/plugins/cache/provodnik/provodnik/0.6.0`, `lastUpdated` 04.12. В кэше все пять хуков отличаются от
  репозитория: нет `fences.py`, у ворот matcher без `Agent|Task`.
- Но работает не кэш. В журнале оград `~/.claude/provodnik/fences.jsonl` его хуки писать не могут: у кэша нет
  `fences.py`. А каждое решение записано дважды: одно время, одна сессия, одна команда. В последних 20 000 строках
  дубли у 1920 из 1941 вызовов Bash, у 106 из 106 Write и у 29 из 29 Agent. Agent в кэше хук не ловит вовсе.
  Поле `root` у обеих копий — `/Users/dmitriy/Downloads/provodnik`.
- Значит, плагин из маркетплейса-папки (`extraKnownMarketplaces.provodnik.path` — эта папка) берёт `hooks.json`
  и скрипты прямо из репозитория. Пять записей хуков в `~/.claude/settings.json` с абсолютным путём — настоящие
  дубли: каждый хук идёт дважды, двойная цена по времени, и возврат хода приходит двумя одинаковыми сообщениями.
- Вывод «кэш старый — значит, записи в settings.json живые» неверен. Удалять надо записи в settings.json,
  а не плагин.

Как поправить (делает владелец; кэш и настройки я не трогала).
1. В `~/.claude/settings.json` убрать пять записей хуков с путём `/Users/dmitriy/Downloads/provodnik/scripts/hooks/…`:
   - SessionStart: `session_start.py`;
   - Stop: `stop_check.py` и `trace_hook.py`;
   - PreToolUse: `gate.py` (Write|Edit|MultiEdit|Bash|Agent|Task) и `guard.py`.
   Плагин и `extraKnownMarketplaces` оставить.
2. Чтобы запись в `installed_plugins.json` не отставала: в интерактивном `claude` открыть `/plugin`, обновить
   маркетплейс provodnik, затем плагин. Точные названия пунктов меню я не проверяла — смотреть по месту.
3. Перезапустить сессии: хуки читаются при старте.

Что проверить после.
- Новая сессия в этой папке, одна команда Bash. В `fences.jsonl` у неё ровно одна строка `gate` и одна `guard`:
  `tail -4 ~/.claude/provodnik/fences.jsonl`.
- Вызов Agent с ролью `scout` в проекте с ROUTE.md получает отказ «зовётся только через sign.py». Это проверяет,
  что matcher плагина с `Agent|Task`.
- Длинный итог хода возвращается одним сообщением, а не двумя.
- `SessionStart` печатает строку «Оболочка „Проводник“ установлена» один раз.
- Если после шага 1 отказов нет совсем, значит, плагин всё же берёт кэш. Тогда вернуть записи (копия
  settings.json — до правки) или обновить кэш шагом 2 и повторить проверку.
