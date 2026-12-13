---
id: aws-lambda
вид: основа
применяется: files=serverless.yml,serverless.yaml,samconfig.toml; deps=npm:@types/aws-lambda,pypi:aws-lambda-powertools,npm:@aws-lambda-powertools/logger,cargo:lambda_runtime; code=def lambda_handler\(|exports\.handler\s*=|export const handler\s*=
покрывает: npm:@types/aws-lambda, pypi:aws-lambda-powertools, npm:@aws-lambda-powertools/logger, cargo:lambda_runtime
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://docs.aws.amazon.com/lambda/latest/dg/best-practices.html https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html https://docs.aws.amazon.com/lambda/latest/dg/configuration-timeout.html https://docs.aws.amazon.com/lambda/latest/dg/services-sqs-configure.html https://docs.aws.amazon.com/powertools/python/latest/utilities/batch/ https://docs.aws.amazon.com/powertools/python/latest/utilities/idempotency/ https://docs.aws.amazon.com/powertools/python/latest/utilities/parameters/ https://docs.aws.amazon.com/powertools/python/latest/core/logger/
проверки: ! grep -rnE 'AKIA[0-9A-Z]{16}' --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.aws-sam --exclude-dir=cdk.out . || ! grep -rnE "[\"']?Action[\"']?\s*:\s*[\"']\*[\"']" --include=*.yml --include=*.yaml --include=*.json --exclude-dir=node_modules --exclude-dir=.aws-sam --exclude-dir=cdk.out .
---
# Основа: функция AWS Lambda

## Коротко

- Клиенты SDK, подключения к базе, конфиг — один раз вне обработчика. Обработчик тонкий: событие → логика → ответ.
- Событие может прийти повторно: обработка идемпотентна (ключ из события, Powertools Idempotency с DynamoDB).
- Очередь SQS/поток — частичные сбои пакета: `ReportBatchItemFailures` в источнике событий + ответ `batchItemFailures`; неудачи после повторов — в DLQ.
- Секреты — из Secrets Manager/Parameter Store с кэшем (Powertools Parameters), не в коде и не открытым текстом в окружении.
- Роль — минимальные права на конкретные ресурсы, без `"Action": "*"`. Тайм-аут и память — по нагрузочному замеру.
- Инфраструктура — кодом (SAM, CDK, `terraform`), не в консоли. Логи — JSON (Powertools Logger).
- Готово, когда: нет ключей и `Action: *`, повтор события не дублирует действие, сбойная запись не перезапускает пакет, деплой одной командой.

## Устройство

- Шаблон (SAM/`serverless.yml`/CDK) — функция, роль, источник, DLQ; `handler.py` — вход; `logic.py` — логика без Lambda, тесты на `tests/events/*.json`.

```python
logger = Logger()  # вне обработчика
processor = BatchProcessor(event_type=EventType.SQS)

def record_handler(record):  # исключение -> запись в batchItemFailures
    save_order(json.loads(record.body))  # идемпотентно

@logger.inject_lambda_context
def lambda_handler(event, context):
    return process_partial_response(event=event, record_handler=record_handler,
        processor=processor, context=context)
```

- Язык — `python`, `typescript`, `rust`; IaC — `terraform`.
- Числа: тайм-аут по умолчанию 3 с, предел 1800 с (30 мин); память 128–10 240 МБ, CPU растёт с памятью; переменные окружения — 4 КБ на все.
- Идемпотентность (Powertools): ключ — хэш события или его части. Без `@idempotent` вызови `config.register_lambda_context(context)`, иначе после тайм-аута повтор ждёт истечения записи.
- Parameters кэширует 5 минут; права — `ssm:GetParameter`/`secretsmanager:GetSecretValue`, для `decrypt=True` ещё `kms:Decrypt`.
- SQS: тайм-аут видимости ≥ 6× тайм-аута функции; redrive в DLQ с `maxReceiveCount` ≥ 5.

## Запрещено

- Ключи (`AKIA…`) и секреты в коде, шаблоне, открытых переменных окружения.
- `Action: "*"` или `Resource: "*"` на запись; одна общая роль на все функции.
- Клиент SDK/подключение к базе внутри обработчика.
- Состояние и данные пользователей в `/tmp` или переменных модуля: среду могут не переиспользовать или отдать чужому вызову. `/tmp` — только кэш.
- Функция, вызывающая сама себя (прямо или через очередь/бакет).
- Падать на весь пакет SQS из-за одной записи; источник SQS без DLQ.

## Частые ошибки

- `ReportBatchItemFailures` не включён в источнике событий — весь пакет повторяется.
- Свои ключи глобального Logger переходят в следующий вызов — `clear_state=True`.
- Тайм-аут по умолчанию (3 с) и сетевые вызовы без тайм-аутов — функция обрывается.

## Готово, когда

- нет ключей `AKIA…` и `Action: "*"` в шаблонах (проверки машиной);
- повтор события не создаёт второй записи/платежа (тест);
- у функции с очередью — `ReportBatchItemFailures`, DLQ, видимость ≥ 6× тайм-аута;
- деплой — одной командой из кода инфраструктуры.
