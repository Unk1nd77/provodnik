---
id: java
вид: основа
применяется: ext=.java; files=pom.xml,mvnw
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/gradle/gradle/master/platforms/documentation/docs/src/docs/userguide/reference/runtime-configuration/gradle_wrapper.adoc https://raw.githubusercontent.com/gradle/gradle/master/platforms/documentation/docs/src/docs/userguide/reference/platforms/jvm/toolchains.adoc https://raw.githubusercontent.com/gradle/gradle/master/platforms/documentation/docs/src/docs/userguide/reference/dependency-management/centralizing-dependencies/version_catalogs.adoc https://gradle.org/releases/ https://raw.githubusercontent.com/apache/maven-site/master/content/markdown/guides/introduction/introduction-to-the-standard-directory-layout.md https://github.com/junit-team/junit-framework/releases https://github.com/affaan-m/ECC/tree/main/rules/java
проверки: test -x ./gradlew -o -x ./mvnw || if [ -x ./gradlew ]; then ./gradlew build; else ./mvnw -B verify; fi
---
# Основа: проект на Java

Сверено с исходниками руководства Gradle (9.9, декабрь 2026), сайта Maven и релизами JUnit. docs.gradle.org, maven.apache.org и openjdk.org из облака не открывались — читаны исходные страницы на GitHub.

## Коротко

- Сборка — **Gradle с обёрткой** (`gradle init --type java-application --dsl kotlin`), команды — только через `./gradlew`. Уже есть Maven — остаёмся на нём, через `./mvnw`. Обёртка (`gradlew`, `gradlew.bat`, `gradle/wrapper/*`, в том числе `.jar`) — в гит.
- Версия Java — через **toolchain** (`java { toolchain { languageVersion = JavaLanguageVersion.of(25) } }`), а не `sourceCompatibility`. Для нового кода — текущая LTS (JDK 25), не ниже 21.
- Версии зависимостей — в каталоге `gradle/libs.versions.toml`, в сборке — `libs.<имя>`. Новая зависимость — только с карточкой решения.
- Устройство: `src/main/java`, `src/test/java`, ресурсы — `src/main/resources`. Тесты — JUnit (Jupiter) через `useJUnitPlatform()`.
- Данные — `record` и неизменяемые поля (`final`, `List.copyOf`). `Optional` — только как возвращаемое значение. `null` не возвращать из коллекций.
- Готово, когда: `./gradlew build` (или `./mvnw -B verify`) зелёный — он компилирует, гоняет тесты и проверки.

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
- Плагин автоустановки JDK (`org.gradle.toolchains.foojay-resolver-convention`) подключён в `build.gradle.kts`, а не в `settings.gradle.kts`.
- После смены toolchain демон помнит старое — `./gradlew --stop`.
- Сравнение строк и обёрток через `==`; `equals` без `hashCode`.
- Ресурсы без `try-with-resources` — файлы и соединения не закрываются.

## Готово, когда

- `./gradlew build` (или `./mvnw -B verify`) — зелёный, без новых предупреждений компилятора;
- тесты есть на каждый класс с логикой и падают, если её сломать;
- обёртка и `libs.versions.toml` в гите, версия JDK задана toolchain;
- в README одна команда запуска (`./gradlew run` или `java -jar …`), и она работает в чистой папке.
