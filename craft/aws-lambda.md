---
id: aws-lambda
вид: основа
применяется: files=serverless.yml,serverless.yaml,samconfig.toml; deps=npm:@types/aws-lambda,pypi:aws-lambda-powertools,npm:@aws-lambda-powertools/logger,cargo:lambda_runtime; code=def lambda_handler\(|exports\.handler\s*=|export const handler\s*=
покрывает: npm:@types/aws-lambda, pypi:aws-lambda-powertools, npm:@aws-lambda-powertools/logger, cargo:lambda_runtime
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://github.com/aws-powertools/powertools-lambda-python/blob/develop/docs/utilities/batch.md https://github.com/aws-powertools/powertools-lambda-python/blob/develop/docs/utilities/idempotency.md https://github.com/aws-powertools/powertools-lambda-python/blob/develop/docs/utilities/parameters.md https://github.com/aws-powertools/powertools-lambda-typescript/blob/main/docs/features/batch.md
проверки: ! grep -rnE 'AKIA[0-9A-Z]{16}' --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.aws-sam --exclude-dir=cdk.out . || ! grep -rnE "[\"']?Action[\"']?\s*:\s*[\"']\*[\"']" --include=*.yml --include=*.yaml --include=*.json --exclude-dir=node_modules --exclude-dir=.aws-sam --exclude-dir=cdk.out .
---
# Основа: функция AWS Lambda

## Коротко

- Клиенты SDK, подключения к базе, конфиг — создаются один раз вне обработчика (на холодном старте) и переиспользуются. Обработчик тонкий: разобрать событие → вызвать логику → вернуть ответ.
- Любое событие может прийти повторно: обработка идемпотентна (ключ из события, Powertools Idempotency с DynamoDB).
- Очередь SQS/поток — частичные сбои пакета: `ReportBatchItemFailures` в источнике событий + ответ `batchItemFailures`; неудачи после повторов — в DLQ или on-failure назначение.
- Секреты — из Secrets Manager/Parameter Store с кэшем (Powertools Parameters), не открытым текстом в переменных окружения и не в коде.
- Роль — минимальные права на конкретные ресурсы, без `"Action": "*"`. Тайм-аут и память — по замеру, не по умолчанию.
- Инфраструктура — кодом (SAM, CDK, `terraform`), не руками в консоли. Логи — структурные (Powertools Logger).
- Готово, когда: нет ключей и `Action: *`, повтор события не дублирует действие, сбойная запись пакета не перезапускает весь пакет, деплой одной командой.

## Устройство

- `template.yaml`/`serverless.yml`/CDK — функция, роль, источник, DLQ, тайм-аут, память; `handler.py` — тонкий вход; `logic.py` — логика без знания о Lambda, тесты локально на событиях из `tests/events/*.json`.

```python
logger = Logger()  # вне обработчика
processor = BatchProcessor(event_type=EventType.SQS)
table = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])

def record_handler(record):  # исключение -> запись в batchItemFailures
    save_order(table, json.loads(record.body))  # идемпотентно: условная запись по id

@logger.inject_lambda_context
def lambda_handler(event, context):
    return process_partial_response(event=event, record_handler=record_handler,
        processor=processor, context=context)
```

- Язык — записи `python`, `typescript`, `rust`; инфраструктура — `terraform` или SAM/CDK. В TypeScript `processPartialResponse` асинхронный — `await`.
- Идемпотентность (Powertools): ключ — хэш выбранной части события, результат хранится; передай `context`, чтобы запись «в работе» истекала по тайм-ауту функции.
- Параметры Powertools кэширует (по умолчанию 5 минут); роли — `ssm:GetParameter`/`secretsmanager:GetSecretValue`, для шифрованных ещё `kms:Decrypt`.
- Тайм-аут видимости очереди — больше тайм-аута функции: иначе сообщение повторят, пока его ещё обрабатывают.
- Холодный старт: меньше зависимостей и тяжёлых импортов.

## Запрещено

- Ключи доступа (`AKIA…`) и секреты в коде, шаблоне, открытых переменных окружения.
- `Action: "*"` или `Resource: "*"` на запись; одна общая роль на все функции.
- Клиент SDK/подключение к базе внутри обработчика.
- Хранить состояние в `/tmp` или переменных модуля: экземпляр могут не переиспользовать. `/tmp` — только кэш.
- Падать на весь пакет SQS из-за одной записи; источник SQS без DLQ.

## Частые ошибки

- `ReportBatchItemFailures` не включён в источнике событий — весь пакет повторяется.
- Свои ключи глобального Logger переходят в следующий вызов — `clear_state=True`.
- Тайм-аут по умолчанию и сетевые вызовы без своих тайм-аутов — функция обрывается молча.

## Готово, когда

- нет ключей `AKIA…` и `Action: "*"` в шаблонах (проверки машиной);
- повтор того же события не создаёт второй записи/платежа/письма (тест);
- у функции с очередью — `ReportBatchItemFailures` и DLQ, тайм-аут видимости больше тайм-аута функции;
- деплой — одной командой из кода инфраструктуры.
