---
id: ruby
вид: основа
применяется: ext=.rb,.rake; files=Gemfile,Gemfile.lock,*.gemspec,Rakefile,.ruby-version
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://www.ruby-lang.org/en/downloads/ https://www.ruby-lang.org/en/news/2025/12/25/ruby-4-0-0-released/ https://raw.githubusercontent.com/ruby/rubygems/master/lib/bundler/man/bundle-install.1.ronn https://raw.githubusercontent.com/ruby/rubygems/master/lib/bundler/man/bundle-config.1.ronn https://raw.githubusercontent.com/rubocop/rubocop/master/docs/modules/ROOT/pages/configuration.adoc https://raw.githubusercontent.com/rubocop/rubocop/master/docs/modules/ROOT/pages/usage/autocorrect.adoc https://raw.githubusercontent.com/minitest/minitest/master/README.rdoc https://github.com/affaan-m/ECC/tree/main/rules/ruby
проверки: BUNDLE_FROZEN=true bundle check || bundle exec rubocop || bundle exec rake test
---
# Основа: проект на Ruby (Bundler)

Сверено с ruby-lang.org (Ruby 4.0.10, декабрь 2026), исходниками man-страниц Bundler, документации RuboCop и README minitest. bundler.io и docs.rubocop.org из облака не открывались — читаны исходные страницы.

## Коротко

- Ruby — поддерживаемая ветка: 4.0 для нового кода, 3.4 допустима; 3.3 — только исправления безопасности до весны 2027. Версия — в `.ruby-version`.
- Зависимости — только **Bundler**: `Gemfile` и `Gemfile.lock` — в гит; команды — через `bundle exec` (или бинстабы `bin/…`). Новый гем — только с карточкой решения.
- С Ruby 4.0 часть стандартной библиотеки (logger, ostruct, csv, base64 и др.) — подключаемые гемы: если используешь — впиши в `Gemfile`.
- В начале каждого файла — `# frozen_string_literal: true` (умолчание в 4.0 не поменялось).
- Тесты — minitest (`rake test`); RSpec — если он уже в проекте. Два фреймворка не смешивать. Стиль — RuboCop с конфигурацией в гите.
- Готово, когда: `bundle exec rubocop` чистый, `bundle exec rake test` зелёный, `Gemfile.lock` не меняется при проверке.

## Устройство

```
<проект>/
  .ruby-version
  Gemfile               # source, гемы; rubocop — require: false
  Gemfile.lock          # в гит
  Rakefile              # require "minitest/test_task"; Minitest::TestTask.create; task default: :test
  .rubocop.yml          # AllCops: NewCops: enable
  exe/<команда>         # тонкий вход для консоли (или bin/ для приложения)
  lib/<имя>.rb          # модуль-пространство имён, require остальных
  lib/<имя>/<часть>.rb
  test/test_<часть>.rb
```

- Код — в модуле с именем проекта; файлы `lib/<имя>/…` повторяют вложенность модулей.
- Маленькие методы и объекты-значения (`Data.define`) вместо хэшей «на всё».
- Ошибки — свои классы от `StandardError`; ловить конкретные, `rescue => e` без повторного `raise` — нет.
- Журнал — `Logger` (с Ruby 4.0 — гем `logger` в `Gemfile`), не `puts`.
- Rails: `bin/rails test`, `bin/rubocop` и соглашения Rails — отдельный рецепт; эта запись — про сам язык.
- CI: `BUNDLE_FROZEN=true`, чтобы `bundle install` и `bundle check` не переписывали `Gemfile.lock`.

## Запрещено

- Запускать инструменты без `bundle exec` — берутся системные версии гемов.
- `eval`, `send` с именем из ввода, `Kernel#open` с пользовательской строкой; SQL, склеенный из ввода.
- Манкипатчинг стандартных классов в своём коде.
- `binding.irb`, `binding.pry`, `puts` для отладки в рабочем коде.
- Устаревшие флаги Bundler (`--deployment`, `--path`, `--without`) — их убрали в Bundler 4; теперь `bundle config set …`.
- `rubocop -A` (небезопасные исправления) без просмотра изменений; безопасные — `-a`.

## Частые ошибки

- Голая команда `bundle` — в Bundler 4 её смысл меняется; писать `bundle install` явно.
- minitest 6: нет пространства `MiniTest`, `minitest/mock` вынесен в отдельный гем, `assert_equal nil, x` запрещён — `assert_nil x`.
- `Rakefile` без задачи `test` — `rake test` падает; задача создаётся `Minitest::TestTask.create`.
- Изменяемые константы: `FOO = []` без `.freeze`.
- Время без зоны: `Time.now.utc` или явная зона.

## Готово, когда

- `BUNDLE_FROZEN=true bundle check` — код 0: все гемы на месте, `Gemfile.lock` не трогали;
- `bundle exec rubocop` — без замечаний (код 0);
- `bundle exec rake test` — зелёный, тесты есть на каждый метод с логикой;
- в README одна команда запуска, и она работает в чистой папке после `bundle install`.
