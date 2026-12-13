---
id: java
вид: основа
применяется: ext=.java; files=pom.xml,mvnw
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (Gradle 9.9.4 и Maven 3.9.11 (обёртки), JDK 25) только на Linux в облаке, macOS не проверено — docs/runs/craft-check-2026-12.md
источники: https://docs.gradle.org/current/userguide/gradle_wrapper.html https://docs.gradle.org/current/userguide/toolchains.html https://docs.gradle.org/current/userguide/version_catalogs.html https://gradle.org/releases/ https://maven.apache.org/guides/introduction/introduction-to-the-standard-directory-layout.html https://github.com/junit-team/junit-framework/releases https://maven.apache.org/surefire/maven-surefire-plugin/test-mojo.html https://github.com/affaan-m/ECC/tree/main/rules/java
проверки: test -x ./gradlew -o -x ./mvnw || if [ -x ./gradlew ]; then ./gradlew build; else ./mvnw -B verify -DfailIfNoTests=true; fi || find . -path '*/src/test/java/*' -name '*.java' | grep -q . || ! grep -rnE "^[[:space:]]*(java\.)?(source|target)Compatibility" --include=*.gradle.kts --include=*.gradle . || ! grep -rlPz --include=*.java --exclude-dir=build --exclude-dir=target "catch\s*\([^)]*\)\s*\{\s*\}|\.printStackTrace\(\)" . || ! { grep -rqE --include=*.java "org\.junit\.jupiter" . && grep -rqE --include=*.java "import (static )?org\.junit\.(Assert|Test|Before|After|Rule|Ignore)\b" . ; } || if [ -x ./gradlew ] && git rev-parse --git-dir >/dev/null 2>&1; then git ls-files --error-unmatch gradle/wrapper/gradle-wrapper.jar >/dev/null; fi
---
# Основа: проект на Java

Сверено с руководством Gradle (docs.gradle.org, Gradle 9.9, декабрь 2026), сайтом Maven и релизами JUnit. Срок LTS у JDK 25 — по выдержке поиска: страница Oracle из облака не открылась.

## Коротко

- Сборка — **Gradle с обёрткой** (`gradle init --type java-application --dsl kotlin`), команды — только через `./gradlew`. Проверено в прогоне на Gradle **9.9.4** (`./gradlew wrapper --gradle-version=9.9.4`). Уже есть Maven — остаёмся на нём, через `./mvnw`. Обёртка (`gradlew`, `gradlew.bat`, `gradle/wrapper/*`, в том числе `.jar`) — в гит.
- Версия Java — через **toolchain** (`java { toolchain { languageVersion = JavaLanguageVersion.of(25) } }`), а не `sourceCompatibility`. Для нового кода — текущая LTS (JDK 25), не ниже 21.
- Версии зависимостей — в каталоге `gradle/libs.versions.toml`, в сборке — `libs.<имя>`. Новая зависимость — только с карточкой решения.
- Устройство: `src/main/java`, `src/test/java`, ресурсы — `src/main/resources`. Тесты — JUnit (Jupiter) через `useJUnitPlatform()`.
- Данные — `record` и неизменяемые поля (`final`, `List.copyOf`). `Optional` — только как возвращаемое значение. `null` не возвращать из коллекций.
- Готово, когда: `./gradlew build` (или `./mvnw -B verify -DfailIfNoTests=true`) зелёный — он компилирует, гоняет тесты и проверки.

## Устройство

```
<проект>/
  settings.gradle.kts        # имя, модули; плагин foojay — здесь, не в build
  gradle/libs.versions.toml  # [versions] [libraries] [plugins]
  gradle/wrapper/            # в гит
  gradlew, gradlew.bat
  app/build.gradle.kts       # плагины, toolchain, зависимости через libs
  app/src/main/java/<пакет>/
    App.java                 # тонкий вход: аргументы → вызов сервисов
  app/src/test/java/<пакет>/
    AppTest.java
```

- В Gradle `build` зависит от `check`, а `check` — от `test`: одна команда проверяет всё. В Maven то же делает фаза `verify`; `install` не нужен.
- Обновить Gradle: `./gradlew wrapper --gradle-version=<X.Y.Z>` дважды (первый раз меняет свойства, второй — jar и скрипты). С Gradle 9 версия — только полная, `9.9.0`, не `9.9`. Сумму `distributionSha256Sum` держать в `gradle-wrapper.properties`.
- Каталог версий *запрашивает* версии, а не навязывает: конфликт решает Gradle, смотри `./gradlew dependencies`.
- Пакеты — по смыслу (`orders`, `billing`), а не по слою (`controllers`, `services`).
- Журнал — SLF4J или `System.Logger`, не `System.out`.

## Запрещено

- Звать `gradle`/`mvn` из системы вместо обёртки; менять версию обёртки в несвязанной правке.
- `sourceCompatibility`/`targetCompatibility` вместо toolchain: тогда JDK выбирает IDE, а не сборка.
- Пустой `catch`, `catch (Exception e) { e.printStackTrace(); }`; проверяемое исключение, проглоченное без причины.
- Изменяемые статические поля; работа в статических инициализаторах.
- Смешивать JUnit 4 (`org.junit.Assert`) и JUnit Jupiter в одних тестах.
- Секреты в `gradle.properties`, `application.properties` в гите — только из окружения.

## Частые ошибки

- Не закоммичен `gradle-wrapper.jar` — у соседа обёртка не запускается.
- `sourceCompatibility`, пустой `catch`, `printStackTrace()`, смесь JUnit 4 и Jupiter сборку не роняют (прогон 2 в облаке, 6aa347e) — их ловит grep из заголовка. Предупреждения — ошибки: `-Xlint:all -Werror` в `JavaCompile`.
- Нет JDK — foojay качает его с `api.foojay.io`; без сети ставить JDK пакетом.
- Плагин автоустановки JDK (`org.gradle.toolchains.foojay-resolver-convention`) подключён в `build.gradle.kts`, а не в `settings.gradle.kts`.
- После смены toolchain демон помнит старое — `./gradlew --stop`.
- Сравнение строк и обёрток через `==`; `equals` без `hashCode`.
- Ресурсы без `try-with-resources` — файлы и соединения не закрываются.
- Пустой набор тестов: Gradle 9 роняет `test`, если тестовые классы есть, а тестов в них нет, но без `src/test` проходит; Maven без `-DfailIfNoTests=true` проходит в обоих случаях. Отсюда флаг и поиск `src/test/java` в проверках.
- Maven берёт JDK из `JAVA_HOME` (toolchain Gradle тут не поможет): `release 25` на JDK 21 — «release version 25 not supported».

## Готово, когда

- `./gradlew build` (или `./mvnw -B verify -DfailIfNoTests=true`) — зелёный, без новых предупреждений компилятора;
- тесты есть на каждый класс с логикой и падают, если её сломать;
- обёртка и `libs.versions.toml` в гите, версия JDK задана toolchain;
- в README одна команда запуска (`./gradlew run` или `java -jar …`), и она работает в чистой папке.
