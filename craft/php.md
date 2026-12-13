---
id: php
вид: основа
применяется: ext=.php; files=composer.json,composer.lock,phpunit.xml,phpunit.xml.dist,phpstan.neon,phpstan.neon.dist
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/composer/composer/main/doc/01-basic-usage.md https://raw.githubusercontent.com/composer/composer/main/doc/03-cli.md https://raw.githubusercontent.com/composer/composer/main/doc/04-schema.md https://raw.githubusercontent.com/php/web-php/master/include/branches.inc https://raw.githubusercontent.com/sebastianbergmann/phpunit-documentation-english/13.5/src/textui.rst https://raw.githubusercontent.com/phpstan/phpstan/2.1.x/website/src/user-guide/rule-levels.md https://raw.githubusercontent.com/php-fig/per-coding-style/master/spec.md https://github.com/affaan-m/ECC/tree/main/rules/php
проверки: composer validate --strict --no-check-publish || vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite || vendor/bin/phpstan analyse --no-progress
---
# Основа: проект на PHP (Composer)

Сверено с исходниками документации Composer (2.11), данными php.net о ветках, документацией PHPUnit 13.5 и PHPStan 2. getcomposer.org, php.net и phpunit.de из облака не открывались — читаны исходные страницы на GitHub.

## Коротко

- PHP — поддерживаемая ветка с активными исправлениями: 8.4 и новее (8.6 вышла 2026-11-19; 8.3 — только безопасность). Версия — в `composer.json` (`"php": "^8.4"`).
- Зависимости — только **Composer**: `composer require <пакет>`, для разработки — `--dev`. `composer.json` и `composer.lock` — в гит (и у библиотек тоже), `vendor/` — нет. Новый пакет — только с карточкой решения.
- Автозагрузка — PSR-4: `"autoload": {"psr-4": {"App\\": "src/"}}`, тесты — `autoload-dev`. После правки — `composer dump-autoload`.
- В каждом файле — `declare(strict_types=1);`. Стиль — PER Coding Style 3.0 (наследник PSR-12) через форматтер: умолчание книги — Pint (`vendor/bin/pint --test`); PHP-CS-Fixer — если уже стоит; иное — по карточке.
- Тесты — PHPUnit (13.5 требует PHP 8.4+; на 8.3 — 12.5). Статический анализ — PHPStan с `phpstan.neon.dist` (`level` и `paths`).
- Готово, когда: `composer validate --strict` чистый, PHPUnit зелёный, PHPStan без ошибок.

## Устройство

```
<проект>/
  composer.json          # php, require, require-dev, autoload, scripts
  composer.lock          # в гит
  phpunit.xml.dist       # набор тестов, строгие флаги
  phpstan.neon.dist      # parameters: level: 8, paths: [src, tests]
  public/index.php       # для веба: единственная точка входа, без логики
  bin/<команда>          # для консоли: тонкий вход
  src/                   # пространство имён App\
  tests/                 # App\Tests\
```

- Классы `final` по умолчанию, свойства `readonly`, типы у всех параметров, свойств и возвратов.
- Данные — неизменяемые объекты (DTO с `readonly`), а не ассоциативные массивы «на всё».
- Команды проекта — в `"scripts"` `composer.json` (`test`, `analyse`, `cs`), чтобы локально и в CI шло одно и то же.
- Ошибки — исключения своих классов; наружу (HTTP, консоль) — переводить в ответ один раз, на границе.
- База данных — PDO с подготовленными запросами или ORM по карточке; строку SQL из ввода не склеивать.
- Уязвимости зависимостей — `composer audit` (код 1 — найдено); Composer 2.9+ сам не даёт обновиться до версии с известной уязвимостью.

## Запрещено

- Коммитить `vendor/`; держать проект без `composer.lock`.
- `var_dump`, `dd`, `die`, `exit` в рабочем коде; `@` для подавления ошибок.
- `eval`, `extract`, `$$переменные`; SQL и HTML, склеенные из пользовательского ввода (экранирование вывода — `htmlspecialchars` или шаблонизатор).
- Глобальные переменные и `global`; работа при подключении файла.
- Смешивать PHPUnit и Pest в одном проекте.
- Секреты в коде и в `composer.json` — только окружение.

## Частые ошибки

- `composer validate` без `--no-check-publish` у приложения: нет `description`/`license` — код 2, хотя проект в порядке.
- Сводка PHPUnit «OK» не гарантирует код 0, а предупреждения, устаревания и пустой набор тестов по умолчанию код не портят — отсюда `--fail-on-warning --fail-on-empty-test-suite`.
- PHPStan с файлом настроек без `level` — анализ на уровне 0, почти ничего не проверяет.
- Сравнение `==` между строкой и числом; `in_array` без третьего аргумента `true`.
- Время без зоны: `new DateTimeImmutable('now', new DateTimeZone('UTC'))`, а не `date()`.

## Готово, когда

- `composer validate --strict --no-check-publish` — код 0, `composer.lock` соответствует `composer.json`;
- `vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite` — зелёный;
- `vendor/bin/phpstan analyse` — без ошибок на уровне из `phpstan.neon.dist` (новый код — 8 и выше);
- в README одна команда запуска, и она работает в чистой папке после `composer install`.
