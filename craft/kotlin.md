---
id: kotlin
вид: основа
применяется: ext=.kt
покрывает: gradle-plugin:org.jlleitschuh.gradle.ktlint
проверено: 2026-12-13
статус: черновик — в прогоне не проверено
источники: https://kotlinlang.org/docs/gradle-configure-project.html https://kotlinlang.org/docs/coding-conventions.html https://kotlinlang.org/docs/jvm-test-using-junit.html https://kotlinlang.org/docs/releases.html https://kotlinlang.org/docs/whatsnew25.html https://raw.githubusercontent.com/pinterest/ktlint/master/documentation/snapshot/docs/install/integrations.md https://raw.githubusercontent.com/JLLeitschuh/ktlint-gradle/main/README.md https://github.com/affaan-m/ECC/tree/main/rules/kotlin
проверки: test -x ./gradlew || ./gradlew build || ! grep -rnE '!!|(^|[^[:alnum:]_])(lateinit|GlobalScope)([^[:alnum:]_]|$)' --include=*.kt --exclude-dir=test --exclude-dir=build .
---
# Основа: проект на Kotlin (JVM, Gradle)

Сверено с kotlinlang.org (Kotlin 2.5.0, декабрь 2026). Общее про Gradle-обёртку, toolchain и каталог версий — как в записи `java`; здесь — что отличается для Kotlin. Android-приложения — отдельная тема, эта запись про JVM.

## Коротко

- Сборка — Gradle с обёрткой и Kotlin DSL (`gradle init --type kotlin-application --dsl kotlin`), команды — через `./gradlew`. Обёртка — в гит.
- Плагин — `kotlin("jvm")` (или `alias(libs.plugins.kotlin.jvm)` из каталога `gradle/libs.versions.toml`), версия — литералом. Версия JDK — `kotlin { jvmToolchain(21) }` или новее; компилятор Kotlin 2.5 требует JDK 17+.
- Gradle — **9.8.1** в обёртке (`./gradlew wrapper --gradle-version=9.8.1`): это верхняя версия, с которой проверен Kotlin 2.5.0 (диапазон 8.14–9.8.1). Новее — только когда JetBrains расширит совместимость.
- Тесты — `testImplementation(kotlin("test"))` и `tasks.test { useJUnitPlatform() }`, запуск `./gradlew test`.
- Код: `val` по умолчанию, `data class` и `copy()` для данных, `sealed` иерархии с исчерпывающим `when` без `else`. Оператор `!!` — нельзя.
- Стиль — **ktlint** через плагин `id("org.jlleitschuh.gradle.ktlint")`: `ktlintCheck` входит в `check`, исправить — `./gradlew ktlintFormat`.
- Готово, когда: `./gradlew build` зелёный — в нём компиляция, тесты и ktlint.

## Устройство

```
<проект>/
  settings.gradle.kts
  gradle/libs.versions.toml
  gradle/wrapper/            # в гит
  gradlew, gradlew.bat
  app/build.gradle.kts       # плагины, jvmToolchain, зависимости
  app/src/main/kotlin/<пакет>/
    App.kt                   # fun main: аргументы → вызов логики
  app/src/test/kotlin/<пакет>/
    AppTest.kt
```

- Папки — по пакетам, общий корневой пакет в путь не включать (`com.example.orders` → `src/main/kotlin/orders/`).
- Имя файла — по главному объявлению (`OrderParser.kt`); файлов «`Util.kt`» не заводить.
- Отступ — 4 пробела, висячие запятые — да (официальные соглашения).
- В библиотеке — явная видимость и явный тип возврата у публичного.
- Корутины: структурная конкурентность (`coroutineScope`, `supervisorScope`), диспетчер передаётся параметром; тесты — `runTest` из kotlinx-coroutines-test (зависимость — по карточке).
- Ошибки: исключение — для ошибок программы; ожидаемый неуспех — `Result` или своя `sealed` иерархия. `CancellationException` всегда пробрасывать дальше.

## Запрещено

- `!!` и `lateinit` вместо продуманного `null` или конструктора.
- `GlobalScope`, `runBlocking` в рабочем коде (кроме `main` и тестов).
- `catch (e: Exception)` без повторного броска внутри корутины — глотает отмену.
- `var` в `data class`; изменяемые коллекции наружу (`MutableList` в публичном API).
- Второй форматтер рядом с ktlint (ktfmt, Spotless со своими правилами); detekt — только по карточке решения, как дополнение.
- Секреты в `gradle.properties` в гите.

## Частые ошибки

- `jvmTarget` Kotlin и `targetCompatibility` Java расходятся — в Gradle 8+ это ошибка сборки; лечится toolchain, а не правкой режима проверки.
- Забыт `useJUnitPlatform()`: с `kotlin("test")` плагин Kotlin молча берёт JUnit 4 (`kotlin-test-junit`) — тесты идут, но не на JUnit Platform; с зависимостью на Jupiter Gradle 9 падает «did not discover any tests» (Gradle 8 — молча ноль тестов).
- Ждать, что `./gradlew build` поймает `!!`, `lateinit`, `GlobalScope`, `var` в `data class`: ни компилятор, ни ktlint их не запрещают. Первые три ловит grep из заголовка (по коду вне `test/`), остальное из «Запрещено» — ревьюер.
- Kotlin 2.5 включил проверку неиспользуемого результата: предупреждение — повод исправить, а не подавить.
- Плагин detekt 2.0 сменил id (`dev.detekt`); копировать старые примеры с `io.gitlab.arturbosch.detekt` к 2.x нельзя.
- `object` с изменяемым состоянием — скрытая глобальная переменная.

## Готово, когда

- `./gradlew build` — зелёный (компиляция, тесты, проверки);
- `./gradlew ktlintCheck` — без замечаний (входит в `build`);
- в рабочем коде нет `!!`, `lateinit`, `GlobalScope` (последняя проверка заголовка);
- тесты есть на каждую функцию с логикой и падают, если её сломать;
- в README одна команда запуска (`./gradlew run`), и она работает в чистой папке.
