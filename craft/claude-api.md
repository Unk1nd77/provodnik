---
id: claude-api
вид: основа
применяется: deps=pypi:anthropic,npm:@anthropic-ai/sdk; code=import anthropic|from anthropic|@anthropic-ai/sdk|api\.anthropic\.com
покрывает: pypi:anthropic, npm:@anthropic-ai/sdk
проверено: 2026-12-04
статус: черновик — в прогоне не проверено
источники: https://platform.claude.com/docs/en/about-claude/models/overview https://platform.claude.com/docs/en/build-with-claude/prompt-caching https://platform.claude.com/docs/en/build-with-claude/structured-outputs
проверки: ! grep -rInE "sk-ant-[A-Za-z0-9_-]{8}" --exclude-dir=.git --exclude-dir=.venv --exclude-dir=node_modules . || ! grep -rInE "budget_tokens|temperature *[=:]|claude-[a-z0-9-]+-20[0-9]{6}" --include=*.py --include=*.ts --include=*.js --exclude-dir=.venv --exclude-dir=node_modules .
---
# Основа: вызовы Claude из кода

Сверено со справочником Claude API в Claude Code (кэш 2026-11-03) — живые страницы в «источниках». Перед сборкой открой документацию заново, если запись старше 90 дней.

## Коротко

- Только официальный SDK: `anthropic` (Python), `@anthropic-ai/sdk` (TypeScript). Не `requests`/`fetch` к API, не обёртки «совместимые с OpenAI».
- Клиент без ключа в коде: `anthropic.Anthropic()` сам берёт `ANTHROPIC_API_KEY` или профиль. Ключ — в окружении, не в гите.
- Модель называет человек в смете. Без его слова — `claude-opus-5-5`. Id модели — точная строка из документации, без дат в конце.
- Всегда смотри `stop_reason` до чтения ответа: `refusal`, `max_tokens` — это не успех.
- Ошибки — цепочкой типов SDK (`RateLimitError`, `APIStatusError`, `APIConnectionError`), не по тексту сообщения. SDK сам повторяет 429/5xx дважды — свои повторы поверх не городи.
- Нужен JSON — структурированный вывод (`client.messages.parse(..., output_format=<модель pydantic>)`), а не «ответь в JSON» и разбор регуляркой.
- Повторяющийся длинный контекст — кэш (`cache_control={"type": "ephemeral"}`); массовая несрочная работа — пакеты (Batches, вдвое дешевле).
- Длинный ответ или большой `max_tokens` — потоком (`client.messages.stream(...)` → `get_final_message()`).

## Устройство

- Один модуль-обёртка (например, `src/<пакет>/llm.py`): создаёт клиент один раз, держит id модели и настройки, отдаёт функции по смыслу (`summarize(text) -> str`, `classify(item) -> Label`). Остальной код SDK не трогает.
- Промпты — константы или файлы рядом с обёрткой, не собираются по кускам в бизнес-логике. Изменчивое (дата, запрос) — в конце, чтобы не ломать кэш.
- Расход виден: пиши в журнал `response.usage` (входные, выходные, `cache_read_input_tokens`) на каждый вызов.
- Тесты: обёртку подменяют фейком; один ручной сценарий с настоящим вызовом — в README, не в `pytest` по умолчанию.

## Запрещено

- Ключ в коде, в `.env` под гитом, в логах.
- `thinking={"type": "enabled", "budget_tokens": N}` — на текущих моделях 400. Глубину задаёт `output_config={"effort": "low|medium|high|..."}`; у `claude-opus-5-5` по умолчанию `medium`.
- `temperature`/`top_p`/`top_k` — на текущих моделях отклоняются.
- Предзаполнение ответа ассистента (prefill) — 400; формат задают структурированным выводом.
- Принудительный `tool_choice` `any`/`tool` на `claude-opus-5-5` — 400; `auto` + `strict: true`.
- Обрезать вход «чтобы влезло» молча — сначала скажи человеку.

## Частые ошибки

- Читают `response.content[0].text`, не проверив тип блока: первым может прийти блок размышления.
- `max_tokens` слишком мал — ответ обрывается. Без потока — около 16000, с потоком — больше.
- Время в системном промпте (`datetime.now()`) — кэш не попадает ни разу; проверь `cache_read_input_tokens`.
- Своя модель данных вместо типов SDK (`MessageParam`, `Message`).

## Готово, когда

- в коде нет ключей, `budget_tokens`, `temperature`, дат в id модели (проверки машиной);
- все вызовы идут через одну обёртку, у каждого проверяется `stop_reason`;
- в журнале видно, сколько токенов ушло на вызов, и чему равна доля кэша.
