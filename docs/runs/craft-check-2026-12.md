# Прогон проверок книги крафта, 13.12.2026

Облачная сессия (в) из `docs/work-registry.md`. Её семь записей: `csharp-dotnet`, `php`, `go`, `java`, `kotlin`, `kubernetes`, `swift`. Каждую проверку из заголовка «проверки» запускали так же, как `craft.py check`: `shell=True`, рабочая папка — корень образца, предел 300 с. Образцы трёх видов: правильный, сломанный (каждый ломает одно), пустой. Сетевые шаги не урезали: NuGet, Packagist, прокси Go, Maven Central, портал плагинов Gradle, SwiftPM (swift-log), схемы kubeconform.

## Доказательства

- **Образцы** — `docs/runs/craft-check-2026-12/samples/<технология>/<образец>/`: `good*` — правильный, `bad-*` — сломанный, `empty-*` — пустой. Без того, что ставится или собирается заново: `vendor/`, `bin/`, `obj/`, `.build/`, `build/`, `.gradle/`, `target/`. Пустые папки держит `.gitkeep`. В `composer.lock` образцов PHP phpstan/phpstan записан как path-репозиторий из черновой папки: API GitHub закрыт, см. «Как ставили инструменты». В обычной среде `composer update phpstan/phpstan` вернёт ему dist с Packagist.
- **Журнал** — `docs/runs/craft-check-2026-12/logs/<запись>.log`: полный вывод каждой проверки на каждом образце и код выхода. Это второй прогон после всех правок, с чистыми сборками. PHP и Swift прогнаны ещё раз: в первом прогоне остановился демон Docker, из-за чего все команды падали с «Cannot connect to the Docker daemon». Этот журнал перезаписан. В шапке журнала — версии и машина. Путь черновой папки заменён на `$S`, строки `Picked up JAVA_TOOL_OPTIONS` (настройки прокси облака) убраны.
- **Где прогоняли.** Только Linux в облаке (Ubuntu 24.04, x86_64). macOS не проверено, это записано в статусе каждой записи.

## Итог

| Запись | Инструменты | Проверки врали | Что исправлено | Статус |
|---|---|---|---|---|
| csharp-dotnet | .NET SDK 10.0.116, xUnit 2.9 (VSTest 18) | 0 тестов → код 0; решение без тестового проекта → код 0 | `dotnet test --no-build -- RunConfiguration.TreatNoTestsAsError=true`; поиск тестового проекта в `.csproj` | проверено в прогоне |
| php | PHP 8.5.13, Composer 2.11.3, PHPUnit 13.5.2, PHPStan 2.4.0, Pint 1.32.3 | `composer validate --strict --no-check-publish` падает без `license` у приложения, хотя запись говорила обратное | Pint вместо PHP-CS-Fixer (решение владельца): `vendor/bin/pint --test`, `pint.json` с `"preset": "per"`; про `license` — в записи | проверено в прогоне |
| go | Go 1.27.5 | без `_test.go` → `[no test files]`, код 0 | проверка `go list -f '{{if or .TestGoFiles .XTestGoFiles}}…' ./... \| grep -q .` | проверено в прогоне |
| java | Gradle 9.9.4 и Maven 3.9.11 (обёртки), JDK 25, JUnit 6.0.1 | Maven: нет тестов или пустые классы → код 0; Gradle: без `src/test` → код 0 | `./mvnw -B verify -DfailIfNoTests=true`; поиск `src/test/java` | проверено в прогоне |
| kotlin | Kotlin 2.5.0, Gradle 9.8.1 (обёртка), JDK 21, detekt 1.23.8 | без `src/test` → код 0 | detekt вместо ktlint (решение владельца); поиск тестов в `src/test/` и `src/<цель>Test/` (Android, Multiplatform) | проверено в прогоне |
| kubernetes | kubeconform 0.8.0, kubectl 1.37.4 (kustomize 5.8.1), helm 4.3.3 | ошибок схемы не ловила ни одна проверка: kubeconform в записи не было | три случая kubeconform `-strict`: корни kustomize, чарты Helm (`helm lint --quiet` + `helm template`), голые манифесты | проверено в прогоне; `kubectl apply --dry-run=server` не прогнан: нет кластера |
| swift | Swift 6.4.3 (Linux, образ `swift:latest`) | предупреждения без `treatAllWarnings` → код 0; тестовая цель без `@Test` → код 0 | `swift build -Xswiftc -warnings-as-errors`; `test -n "$(swift test list)"` | проверено в прогоне (Linux) |

У всех семи записей `проверено: 2026-12-13`, а в `статус` — «проверено в прогоне 2026-12-13 (версии) только на Linux в облаке, macOS не проверено — docs/runs/craft-check-2026-12.md».

`tests/test_craft_languages.py`:
- принимает статус «черновик…» или «проверено в прогоне…»;
- новый тест `test_run_mark_points_to_a_real_report` проходит по всей книге. У записи с отметкой «проверено в прогоне» в статусе должна быть ссылка `docs/runs/…` на существующий файл. Что тест ловит отметку с несуществующей ссылкой, проверено подменой.

`craft/java.md` прогнан на Gradle 9.9.4, это теперь записано в «Коротко». Предел «до 9.8.1» по слову владельца (ревью PR #12) относится только к Kotlin, для Java предела нет.

## Прогоны по записям

В таблицах — коды выхода проверок в порядке заголовка, после правок. «П» — правильный образец, «С» — сломанный, «Е» — пустой.

### csharp-dotnet

Образец: `global.json`, `.slnx`, `Directory.Build.props` (Nullable, TreatWarningsAsErrors), `Directory.Packages.props`, `src/Shop.Core` и `tests/Shop.Core.Tests` (xUnit, шаблон `dotnet new xunit`).

| Образец | build | test | format | тестовый проект |
|---|---|---|---|---|
| П | 0 | 0 | 0 | 0 |
| С: неиспользуемая переменная (CS0219) | 1 | 1 | 0 | 0 |
| С: ошибка nullable (CS8602) | 1 | 1 | 0 | 0 |
| С: падающий тест | 0 | 1 | 0 | 0 |
| С: отступы | 0 | 0 | 2 | 0 |
| Е: пустая папка | 1 | 1 | 1 | 1 |
| Е: тестовый проект без тестов | 0 | **1** (было 0) | 0 | 0 |
| Е: решение без тестового проекта | 0 | 0 | 0 | **1** (раньше ловить было нечем) |

Не проверено: Microsoft.Testing.Platform (`"test": {"runner": …}` в `global.json`). Шаблон `mstest` в .NET 10 под этот режим без доработки не собирается, а аргумент после `--` для MTP другой. В записи это оговорено.

### php

Образец: `composer.json` (`php: ^8.4`, PSR-4, `license: proprietary`), `src/Price.php`, `tests/PriceTest.php`, `phpunit.xml.dist`, `phpstan.neon.dist` (level 8), `pint.json` (`per`).

| Образец | validate | pint | phpunit | phpstan |
|---|---|---|---|---|
| П | 0 | 0 | 0 | 0 |
| С: в `composer.json` пакет, которого нет в `composer.lock` | 2 | 0 | 0 | 0 |
| С: нет `license` | **1** | 0 | 0 | 0 |
| С: отступы | 0 | 1 | 0 | 0 |
| С: падающий тест | 0 | 0 | 1 | 0 |
| С: неверный тип возврата | 0 | 0 | 2 | 1 |
| Е: тестов нет | 0 | 0 | 1 | 0 |
| Е: пустая папка | 3 | 127 | 127 | 127 |

- Старую проверку `vendor/bin/php-cs-fixer check` (3.95.33, `@PER-CS`) прогнали на правильном образце: код 0. На первой версии образца с пустым телом конструктора она дала код 8 (`single_line_empty_body`).
- Pint без `pint.json` берёт набор `laravel` и роняет код в стиле PER (`php_unit_method_casing`, `single_line_empty_body`). Поэтому `pint.json` вписан в «Устройство».
- Composer 2.11 считает отсутствие `license` общим предупреждением, а не требованием публикации. Поэтому `--no-check-publish` его не снимает. `description` флаг снимает: образец без него валиден.

### go

| Образец | gofmt | vet | test | tidy -diff | есть тесты |
|---|---|---|---|---|---|
| П (модуль, `internal/price` с табличным тестом) | 0 | 0 | 0 | 0 | 0 |
| С: формат | 1 | 0 | 0 | 0 | 0 |
| С: `Printf("%d", "x")` | 0 | 1 | 1 | 0 | 0 |
| С: падающий тест | 0 | 0 | 1 | 0 | 0 |
| С: лишний `require` | 0 | 0 | 0 | 1 | 0 |
| Е: пустая папка | 0 | 1 | 1 | 1 | 1 |
| Е: только `go.mod` | 0 | 1 | 1 | 0 | 1 |
| Е: код без тестов | 0 | 0 | 0 | 0 | **1** |

Локальный Go 1.24.7 сам скачал тулчейн 1.27.5 через proxy.golang.org: `go.mod` говорит `go 1.27.5`, `GOTOOLCHAIN=auto`.

### java

Gradle-образец создан `gradle init --type java-application --dsl kotlin` из Gradle 9.9.4 (toolchain 25, foojay 1.0.0, JUnit 6.0.1). Maven-образец создан архетипом `maven-archetype-quickstart` 1.5 и обёрткой `mvn wrapper:wrapper`.

| Образец | обёртка есть | сборка | есть тесты |
|---|---|---|---|
| Gradle П | 0 | 0 | 0 |
| Gradle С: тест / компиляция | 0 | 1 / 1 | 0 |
| Gradle Е: нет `src/test` | 0 | 0 | **1** |
| Gradle Е: класс без тестов | 0 | 1 (Gradle 9: «did not discover any tests») | 0 |
| Maven П | 0 | 0 | 0 |
| Maven С: тест | 0 | 1 | 0 |
| Maven Е: нет `src/test` | 0 | **1** (было 0) | 1 |
| Maven Е: класс без тестов | 0 | **1** (было 0) | 0 |
| пустая папка | 1 | 127 | 1 |

Maven берёт JDK из `JAVA_HOME`. На JDK 21 с `release 25` падает «release version 25 not supported», и это вписано в запись. В облаке JDK 25 поставлен из apt: api.foojay.io закрыт, автоустановка toolchain не проверена.

### kotlin

Образец создан `gradle init --type kotlin-application` и обёрткой 9.8.1. В нём Kotlin 2.5.0, `jvmToolchain(21)`, `kotlin("test")` и detekt 1.23.8 с `buildUponDefaultConfig = true`.

| Образец | обёртка есть | `./gradlew build` | есть тесты |
|---|---|---|---|
| П | 0 | 0 | 0 |
| С: магическое число и сложное условие (detekt) | 0 | 1 (компиляция и тесты при этом зелёные) | 0 |
| С: падающий тест | 0 | 1 | 0 |
| С: ошибка типов | 0 | 1 | 0 |
| Е: нет `src/test` | 0 | 0 | **1** |
| Е: класс без тестов | 0 | 1 | 0 |
| пустая папка | 1 | 127 | 1 |

- detekt 1.23.8 работает с Kotlin 2.5.0 и Gradle 9.8.1. При этом он пишет «Deprecated Gradle features… incompatible with Gradle 10», но сборку не роняет.
- На первой версии образца detekt нашёл настоящие замечания: `MatchingDeclarationName`, `MagicNumber`.
- detekt 2.0 на 13.12 — только `2.0.0-alpha.8` (id `dev.detekt`). README detekt советует его, но называет pre-release, поэтому в записи 2.0 — только по карточке.

Поиск тестов (после ревью): `find . \( -path '*/src/test/*' -o -path '*/src/*Test/*' \) \( -name '*.kt' -o -name '*.java' \)`. Прогнан на раскладках без сборки: `layout-kmp` (`shared/src/commonTest/kotlin`) — 0, `layout-android` (`app/src/test/java/*.kt`) — 0, `layout-none` (пакет `…/main/kotlin/shop/test/`) — 1. Сборку Multiplatform и Android не прогоняли: нужны их плагины и Android SDK.

### kubernetes

Образцы:
- kustomize: `deploy/base` и `deploy/overlays/prod`, Deployment из записи, Service, PDB, configMapGenerator;
- голые манифесты в `k8s/`;
- чарт `helm create`;
- рядом лежат посторонние YAML: `.github/workflows/ci.yml`, `docker-compose.yml`.

| Образец | :latest | без тега | привилегии | Secret | kustomize/helm + kubeconform | голые + kubeconform |
|---|---|---|---|---|---|---|
| П (kustomize) | 0 | 0 | 0 | 0 | 0 | 0 |
| П с CRD (cert-manager Certificate) | 0 | 0 | 0 | 0 | 0 (CRD пропущен) | 0 |
| С: `replica:` | 0 | 0 | 0 | 0 | 1 | 0 |
| С: `replicas: "2"` | 0 | 0 | 0 | 0 | 1 | 0 |
| С: kustomize ссылается на несуществующий файл | 0 | 0 | 0 | 0 | 1 | 0 |
| С: `:latest` / без тега / `allowPrivilegeEscalation: true` / Secret | 1 / 0 / 0 / 0 | 0 / 1 / 0 / 0 | 0 / 0 / 1 / 0 | 0 / 0 / 0 / 1 | 0 | 0 |
| П голые | 0 | 0 | 0 | 0 | 0 | 0 |
| С голые: `containerPort: "8080"` | 0 | 0 | 0 | 0 | 0 | 123 |
| П Helm | 0 | 0 | 0 | 0 | 0 | 0 |
| С Helm: `replica:` в шаблоне | 0 | 1 (busybox) | 0 | 0 | 1 | 0 |
| С Helm: нет `version` в `Chart.yaml` | 0 | 0 | 0 | 0 | 1 (`helm lint`) | 0 |
| Е: пустая папка / только workflow и compose | 0 | 0 | 0 | 0 | 0 | 0 |

- **Чистый `helm create` не проходит.** Тест-под `templates/tests/test-connection.yaml` берёт `image: busybox` без тега. Проверка «без тега» ловит его по делу, это вписано в запись.
- Первая версия проверки звала `helm lint -q`, а Helm 4 такого флага не знает и падал на правильном чарте. Исправлено на `--quiet`.
- kubeconform читает файлы только с расширением `.yaml`/`.yml`/`.json`, поэтому вывод `kustomize` подаётся ему на stdin.
- Внутри проверки нельзя `||`: `craft.py` режет по нему команды. Поэтому в коде цепочки `&& continue`.
- Голые манифесты kubeconform смотрит только в папках без `kustomization.yaml` и `Chart.yaml`, а `templates/` пропускает. Патчи overlay не полные объекты и не прошли бы `-strict`.
- `-ignore-missing-schemas` нужен, чтобы проекты с CRD не падали. Цена: CRD уходят непроверенными.
- Схемы kubeconform качает с raw.githubusercontent.com на каждом прогоне.
- Запись упёрлась в предел 6 000 знаков: проверки kubeconform заняли около 750. Текст сжат без потери правил, сейчас ровно 6 000.

### swift

Образец: `Package.swift` с tools 6.4, цели `ShopCore` (библиотека), `Shop` (программа, swift-log 1.18.0) и `ShopCoreTests` (Swift Testing), `.treatAllWarnings(as: .error)`, `.swift-format` с отступом 4.

| Образец | build -warnings-as-errors | test | test list не пуст | format lint |
|---|---|---|---|---|
| П | 0 | 0 | 0 | 0 |
| шаблон `swift package init --type executable` | 0 | 0 | 0 | 1 (отступ 4 против 2 — как и сказано в записи) |
| С: предупреждение, `treatAllWarnings` в целях | 1 | 1 | 1 | 0 |
| С: предупреждение, `treatAllWarnings` нет | **1** (с простым `swift build` — 0) | 0 | 0 | 0 |
| С: падающий тест | 0 | 1 | 0 | 0 |
| С: отступы | 0 | 0 | 0 | 1 |
| Е: нет тестовой цели | 0 | 1 («no tests found») | 1 | 0 |
| Е: тестовая цель без `@Test` | 0 | 0 | **1** | 0 |
| Е: пустая папка | 1 | 1 | 1 | 0 |

- `-Xswiftc -warnings-as-errors` с удалённой зависимостью (swift-log) сборку не ломает.
- `swift format lint --recursive Sources Tests` при отсутствующих папках выходит с кодом 0. Это прикрыто проверкой `swift test list`.
- Шаблон 6.4 `--type executable` сам создаёт `Tests/` и `enableUpcomingFeature("ApproachableConcurrency")`.

## Как ставили инструменты (облако)

| Инструмент | Откуда | Почему так |
|---|---|---|
| .NET SDK 10.0.116 | apt Ubuntu 24.04 (`dotnet-sdk-10.0`) | builds.dotnet.microsoft.com закрыт прокси |
| Swift 6.4.3 | официальный образ Docker `swift:latest` | download.swift.org закрыт |
| PHP 8.5.13, Composer 2.11.3 | официальный образ `composer:latest` | PPA ondrej закрыт; в системе PHP 8.3, а PHPUnit 13.5 требует 8.4+ |
| пакеты Composer | `preferred-install: source` (git clone с github.com); PHPStan — неглубокий клон тега 2.4.0 как path-репозиторий | API GitHub (zipball) для чужих репозиториев закрыт; у phpstan/phpstan нет source в Packagist, а полный клон с фарами всех версий не уложился в 300 с |
| Go 1.27.5 | тулчейн через proxy.golang.org | — |
| kubeconform 0.8.0, helm 4.3.3 | `go install` через proxy.golang.org | релизы GitHub и get.helm.sh закрыты |
| kubectl 1.37.4 | dl.k8s.io | — |
| Gradle 9.9.4 / 9.8.1 | обёртки, services.gradle.org | — |
| JDK 25 | apt (`openjdk-25-jdk-headless`) | api.foojay.io закрыт |

Не проверено: macOS. Swift собирали только под Linux. У проверок kubernetes на BSD-утилитах (`xargs -0 -r`, `find … -exec … {} +`) прогона не было.

## Нужно вне моих записей (не правил)

- `craft/README.md`: дописать в правила записи «внутри одной проверки нельзя `||` — `craft.py` режет по нему; ветвление — `if`/`&& continue`». Я на этом споткнулся, следующий автор тоже споткнётся.
- `scripts/craft.py check` показывает три последние строки вывода. У Gradle и dotnet это хвост («BUILD FAILED in 3s», «Time Elapsed»), причины там нет. Стоит показывать строки с `error`/`What went wrong` или больше хвоста.
- `scripts/craft.py check`: предел 300 с на проверку. В облаке все проверки уложились (самая долгая из замеренных — первая `./gradlew build` Kotlin с detekt, 33 с), но первая сборка с загрузкой зависимостей на медленной сети может подойти к пределу.
- Рецепты, которые ссылаются на эти основы, пересмотреть на «нет тестов — код 0» не успел: это другие записи.
