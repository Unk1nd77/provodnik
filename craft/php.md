---
id: php
вид: основа
применяется: ext=.php; files=composer.json,composer.lock,phpunit.xml,phpunit.xml.dist,phpstan.neon,phpstan.neon.dist
покрывает: composer:phpunit/phpunit, composer:phpstan/phpstan, composer:friendsofphp/php-cs-fixer
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://getcomposer.org/doc/01-basic-usage.md https://getcomposer.org/doc/03-cli.md https://getcomposer.org/doc/04-schema.md https://www.php.net/supported-versions.php https://docs.phpunit.de/en/13.5/textui.html https://phpstan.org/user-guide/rule-levels https://www.php-fig.org/per/coding-style/ https://raw.githubusercontent.com/PHP-CS-Fixer/PHP-CS-Fixer/master/doc/usage.rst https://github.com/affaan-m/ECC/tree/main/rules/php
проверки: composer validate --strict --no-check-publish || test -f composer.lock || vendor/bin/php-cs-fixer check || vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite || vendor/bin/phpstan analyse --no-progress || ! grep -rnE '(^|[^[:alnum:]_>$:])(var_dump|dd|dump|die|exit|eval|extract)[[:space:]]*[(;]' --include=*.php src
---
# Основа: проект на PHP (Composer)

Сверено с документацией Composer (2.11), php.net (поддерживаемые ветки), PHPUnit 13.5, PHPStan 2, PER Coding Style и документацией PHP-CS-Fixer.

## Коротко

- PHP — поддерживаемая ветка с активными исправлениями: 8.4 и новее (8.6 вышла 2026-11-19; 8.3 — только безопасность). Версия — в `composer.json` (`"php": "^8.4"`).
- Зависимости — только **Composer**: `composer require <пакет>`, для разработки — `--dev`. `composer.json` и `composer.lock` — в гит (и у библиотек тоже), `vendor/` — нет. Новый пакет — только с карточкой решения.
- Автозагрузка — PSR-4: `"autoload": {"psr-4": {"App\\": "src/"}}`, тесты — `autoload-dev`. После правки — `composer dump-autoload`.
- В каждом файле — `declare(strict_types=1);`. Стиль — PER Coding Style 3.0 (наследник PSR-12) через **PHP-CS-Fixer** (`composer require --dev friendsofphp/php-cs-fixer`, набор `@PER-CS` и правило `declare_strict_types` в `.php-cs-fixer.dist.php`): тогда `check` ловит и файл без `strict_types`.
- Тесты — PHPUnit (13.5 требует PHP 8.4+; на 8.3 — 12.5). Статический анализ — PHPStan с `phpstan.neon.dist` (`level` и `paths`).
- Готово, когда: `composer validate --strict` и `php-cs-fixer check` чистые, PHPUnit зелёный, PHPStan без ошибок.

## Устройство

```
<проект>/
  composer.json          # license (у закрытого — "proprietary"), php, require, require-dev, autoload, scripts
  composer.lock          # в гит
  phpunit.xml.dist       # набор тестов, строгие флаги
  phpstan.neon.dist      # parameters: level: 8, paths: [src, tests]
  .php-cs-fixer.dist.php # setRiskyAllowed(true), setRules(['@PER-CS' => true, 'declare_strict_types' => true]), setFinder: src, tests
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
- Смешивать PHPUnit и Pest в одном проекте; держать Pint рядом с PHP-CS-Fixer.
- Секреты в коде и в `composer.json` — только окружение.

## Частые ошибки

- `composer validate` без `--no-check-publish` у приложения: нет `description` — код 2, хотя проект в порядке. Но и с этим флагом `--strict` падает (код 1) на предупреждении «No license specified» — у приложения пишут `"license": "proprietary"`.
- `composer validate` не замечает отсутствия `composer.lock`, а `php-cs-fixer` и PHPUnit не видят `var_dump`, `die`, `eval`, `extract` — их ловят `test -f composer.lock` и grep по `src/` из заголовка. `@` перед вызовом машиной не ловится — смотрит ревьюер.
- `@PER-CS` в новых версиях пишет пустое тело как `{}` (`__construct(...) {}`, `class X extends Y {}`): код в стиле PSR-12 даёт код 8 — один раз `vendor/bin/php-cs-fixer fix`. Файл `.php-cs-fixer.cache` — в `.gitignore`.
- Сводка PHPUnit «OK» не гарантирует код 0, а предупреждения, устаревания и пустой набор тестов по умолчанию код не портят — отсюда `--fail-on-warning --fail-on-empty-test-suite`.
- PHPStan с файлом настроек без `level` — анализ на уровне 0, почти ничего не проверяет.
- Сравнение `==` между строкой и числом; `in_array` без третьего аргумента `true`.
- Время без зоны: `new DateTimeImmutable('now', new DateTimeZone('UTC'))`, а не `date()`.

## Готово, когда

- `composer validate --strict --no-check-publish` — код 0, `composer.lock` есть и соответствует `composer.json`;
- в `src/` нет `var_dump`, `dd`, `dump`, `die`, `exit`, `eval`, `extract` (последняя проверка заголовка);
- `vendor/bin/php-cs-fixer check` — код 0 (8 — есть что исправить: `vendor/bin/php-cs-fixer fix`);
- `vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite` — зелёный;
- `vendor/bin/phpstan analyse` — без ошибок на уровне из `phpstan.neon.dist` (новый код — 8 и выше);
- в README одна команда запуска, и она работает в чистой папке после `composer install`.
