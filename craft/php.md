---
id: php
вид: основа
применяется: ext=.php; files=composer.json,composer.lock,phpunit.xml,phpunit.xml.dist,phpstan.neon,phpstan.neon.dist
покрывает: composer:phpunit/phpunit, composer:phpstan/phpstan, composer:laravel/pint
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (PHP 8.5, Composer 2.11, PHPUnit 13.5, PHPStan 2.4, Pint 1.32) только на Linux в облаке, macOS не проверено — docs/runs/craft-check-2026-12.md
источники: https://getcomposer.org/doc/01-basic-usage.md https://getcomposer.org/doc/03-cli.md https://getcomposer.org/doc/04-schema.md https://www.php.net/supported-versions.php https://docs.phpunit.de/en/13.5/textui.html https://phpstan.org/user-guide/rule-levels https://www.php-fig.org/per/coding-style/ https://raw.githubusercontent.com/laravel/docs/13.x/pint.md https://github.com/affaan-m/ECC/tree/main/rules/php
проверки: composer validate --strict --no-check-publish || vendor/bin/pint --test || vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite || vendor/bin/phpstan analyse --no-progress || test -f composer.lock || ! grep -rnE '(^|[^[:alnum:]_>$:])(var_dump|dd|dump|die|exit|eval|extract)[[:space:]]*[(;]' --include=*.php src
---
# Основа: проект на PHP (Composer)

Сверено с документацией Composer (2.11), php.net (поддерживаемые ветки), PHPUnit 13.5, PHPStan 2, PER Coding Style и документацией Pint. Форматтер по умолчанию — Pint (слово владельца 13.12).

## Коротко

- PHP — поддерживаемая ветка с активными исправлениями: 8.4 и новее (8.6 вышла 2026-11-19; 8.3 — только безопасность). Версия — в `composer.json` (`"php": "^8.4"`).
- Зависимости — только **Composer**: `composer require <пакет>`, для разработки — `--dev`. `composer.json` и `composer.lock` — в гит (и у библиотек тоже), `vendor/` — нет. Новый пакет — только с карточкой решения.
- Автозагрузка — PSR-4: `"autoload": {"psr-4": {"App\\": "src/"}}`, тесты — `autoload-dev`. После правки — `composer dump-autoload`.
- В каждом файле — `declare(strict_types=1);`. Стиль — PER Coding Style (наследник PSR-12) через **Pint** (`composer require --dev laravel/pint`, `pint.json`: `{"preset": "per"}`).
- Тесты — PHPUnit (13.5 требует PHP 8.4+; на 8.3 — 12.5). Статический анализ — PHPStan с `phpstan.neon.dist` (`level` и `paths`).
- Готово, когда: `composer validate --strict` и `pint --test` чистые, PHPUnit зелёный, PHPStan без ошибок.

## Устройство

```
<проект>/
  composer.json          # php, license, require, require-dev, autoload, scripts
  composer.lock          # в гит
  phpunit.xml.dist       # набор тестов, строгие флаги
  phpstan.neon.dist      # parameters: level: 8, paths: [src, tests]
  pint.json              # {"preset": "per"}; без него Pint берёт набор laravel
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
- Смешивать PHPUnit и Pest в одном проекте; держать PHP-CS-Fixer рядом с Pint.
- Секреты в коде и в `composer.json` — только окружение.

## Частые ошибки

- `composer validate` не замечает отсутствия `composer.lock`, а форматтер и PHPUnit не видят `var_dump`, `die`, `eval`, `extract` (прогон 2 в облаке, 6aa347e) — их ловят `test -f composer.lock` и grep по `src/` из заголовка. `@` перед вызовом машиной не ловится — смотрит ревьюер.
- `composer validate --strict` без `"license"` падает и с `--no-check-publish` (Composer 2.11 — общее предупреждение): приложению — `"license": "proprietary"`. Флаг снимает только требования к публикации (`description`).
- Сводка PHPUnit «OK» не гарантирует код 0, а предупреждения, устаревания и пустой набор тестов по умолчанию код не портят — отсюда `--fail-on-warning --fail-on-empty-test-suite`.
- PHPStan с файлом настроек без `level` — анализ на уровне 0, почти ничего не проверяет.
- Сравнение `==` между строкой и числом; `in_array` без третьего аргумента `true`.
- Время без зоны: `new DateTimeImmutable('now', new DateTimeZone('UTC'))`, а не `date()`.

## Готово, когда

- `composer validate --strict --no-check-publish` — код 0, `composer.lock` соответствует `composer.json`;
- `vendor/bin/pint --test` — код 0 (1 — есть что исправить: `vendor/bin/pint`);
- `vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite` — зелёный;
- `vendor/bin/phpstan analyse` — без ошибок на уровне из `phpstan.neon.dist` (новый код — 8 и выше);
- в README одна команда запуска, и она работает в чистой папке после `composer install`.
