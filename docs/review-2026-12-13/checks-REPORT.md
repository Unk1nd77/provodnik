# Проверки книги крафта: прогон на образцах (2026-12-13, macOS 27.2)

Записи взяты через `git show` (github-actions, terraform, nextjs, kubernetes — `origin/claude/great-einstein-wbstpu`;
swift — `origin/claude/brave-lamport-q5tzzp`). `craft.py check` из main эти записи не видит (в main их нет, плюс нужен
ROUTE.md и `take`), поэтому команды гонял `checks/run.py` — он делит поле `проверки:` по `||` и запускает каждую часть
через `shell=True` в папке образца, ровно как `cmd_check`. Образцы: `checks/<id>/good|bad|bad2`.

| Запись | Команда (часть поля) | Правильный | Сломанный | Вывод при ошибке | Что исправить в записи |
|---|---|---|---|---|---|
| github-actions | [1] каждый workflow с `permissions:` | 0 | 1 | (пусто) | — |
| github-actions | [2] сторонние `uses:` по 40-hex SHA или `actions.lock` | 0 | 1 | (пусто) | — |
| github-actions | [3] `${{ github.event.*.title… }}` прямо в `run:` | 0 | 1 / 1 (bad2: многострочный `run: \|`) | `ci.yml:10: - run: echo "${{ github.event.pull_request.title }}"` | — (`env:`, `if:`, `name:` верно пропускает) |
| github-actions | [4] `actionlint` | 0 | 1 / 1 | `property "nope" is not defined`; `"github.event.issue.title" is potentially untrusted` | Вне git-репозитория падает ложно с кодом 3 (`no project was found…`). В проекте с `.git` — норма; можно добавить условие `git rev-parse` или `actionlint .github/workflows/*.y*ml` |
| terraform | [1] `terraform fmt -check -recursive` | 0 | 3 | `main.tf` | — |
| terraform | [2] `.terraform.lock.hcl` есть | 0 | 1 | (пусто) | — |
| terraform | [3] `init -backend=false -lockfile=readonly` + `validate` (провайдер hashicorp/random ~> 3.6, скачан) | 0 | bad: 0 (нет lock — шаг молча пропущен), bad2: 1 | `An input variable with the name "nope" has not been declared` | Без lock-файла validate не запускается вовсе; ловит только [2]. Терпимо, но лучше: validate по папкам с `*.tf`, а не с lock. BSD `xargs -r` на macOS работает |
| terraform | [4] state/.terraform не в git | 0 | 1 | `terraform.tfstate` | — |
| nextjs | [1] `npx --no-install eslint .` (eslint 9.39, eslint-config-next 16.5.1, flat config) | 0 | 1 | `1 error, 1 warning` (no-unused-vars, prefer-const) | — |
| nextjs | [2] `npx --no-install next build` (Next 16.5.1) | 0 | 1 | `TS2322: Type 'string' is not assignable to type 'number'. Failed to type check.` | Побочный эффект: `next build` переписывает `tsconfig.json` (добавил `.next/dev/types/**/*.ts`) — проверка меняет файлы проекта. Сказать в записи: tsconfig от create-next-app, изменение коммитить |
| nextjs | [3] нет `next lint` в package.json | 0 | 1 | (пусто) | — |
| nextjs | [4] `NEXT_PUBLIC_*SECRET…` | 0 | 1 | `./.env:2:NEXT_PUBLIC_STRIPE_SECRET=sk_test_x` | Ложно упадёт на README/доках, где это имя приведено как плохой пример; можно ограничить `--include` кодом и `.env*` |
| kubernetes | [1] нет `image: …:latest` | 0 | 1 | `deployment.yaml:15: image: nginx:latest` | Образ без тега (`image: busybox`) не ловит, хотя «Коротко» это запрещает |
| kubernetes | [2] нет privileged/hostNetwork/… `: true` | 0 | 1 | `hostNetwork: true`, `privileged: true` | — |
| kubernetes | [3] нет `kind: Secret` в YAML | 0 | 1 | `./deploy/deployment.yaml` | — |
| kubernetes | (вне поля) `kubectl kustomize deploy` | 0 | 0 | — | Собирает, но схему не проверяет (`containerPort: "80"` прошло) |
| kubernetes | (вне поля) `kubectl create/apply --dry-run=client --validate=false` | не прогнать | не прогнать | `connection refused localhost:8080` | Без кластера kubectl не работает даже в client dry-run (нужен discovery API). Схемы манифестов в поле нет и прогнать нечем: kubeconform не установлен. Если добавлять — `command -v kubeconform && kubeconform -strict -summary …` с условием |
| swift | [1] `swift build` | 1 (ложно) | 1 | `Undefined symbols … PackageDescription.Package.__allocating_init … ld: symbol(s) not found` | Не прогнано: тулчейн машины сломан (CLT 26.0 / Swift 6.2 на macOS 27.2 — не линкуется манифест даже у `swift package init`). Запись не виновата |
| swift | [2] `swift test` | 1 (ложно) | 1 | то же | то же |
| swift | [3] `swift format lint --strict --recursive Sources Tests` | 0 | 1 | `[Indentation] unindent by 2 spaces` | Свежий `swift package init` падает (шаблон с 4 пробелами, swift-format по умолчанию — 2). Добавить в запись: после init один раз `swift format --in-place --recursive Sources Tests` или `.swift-format` с `indentation: 4`. Отсутствие `Tests/` — не ошибка (код 0) |

## Прогон 2 (облако, 2026-12-13)

> Примечание 30.12.2026. Раздел перенесён с ветки `claude/great-einstein-wbstpu` как отчёт о прогоне. Правки записей
> книги, названные ниже «Сделано», в `main` не переносились: там те же шесть записей проверены другим облачным
> прогоном с более новыми версиями (`docs/runs/craft-check-2026-12.md`). Разбор — `docs/runs/old-branches-salvage-2026-12-30.md`.

Linux-контейнер (Ubuntu 24.04). Инструменты: go 1.24.7, PHP 8.3.6 + Composer 2.8.12 (PHPUnit 12.5, PHP-CS-Fixer 3.95),
Gradle 9.9.0 (java) и 9.8.1 (kotlin, Kotlin 2.5.0, ktlint-gradle 15.0.1) в обёртке, OpenJDK 21 и 25 (25 — пакет
`openjdk-25-jdk-headless`: foojay не смог скачать JDK, `api.foojay.io` закрыт), .NET SDK 10.0.116 (пакет
`dotnet-sdk-10.0` из Ubuntu: `builds.dotnet.microsoft.com` — откуда `dotnet-install.sh` берёт SDK — закрыт, а репозиторий
`packages.microsoft.com` для 24.04 SDK не даёт), kubeconform 0.7.0 (бинарь с релизов GitHub, схемы — с
`raw.githubusercontent.com`). Swift — не поставлен (см. «Не прогнано»).

Каждая часть поля — отдельно, `shell=True`, в папке образца (как `cmd_check`). Образцы — в скретчпаде агента
`tc/<id>/good|bad|bad-*`. good собран стандартной командой (`go mod init`, `composer init`, `gradle init --type
java-application|kotlin-application --dsl kotlin`, `dotnet new console|classlib|xunit|sln|globaljson|editorconfig`) и
доведён по «Устройству». Номера частей — по полю после правки.

| Запись | Команда (часть поля) | Правильный | Сломанный | Вывод при ошибке | Что исправить в записи |
|---|---|---|---|---|---|
| go | [1] `test -z "$(gofmt -l .)"` | 0 | 1 (bad-vet: отступ пробелами) | (пусто) | — |
| go | [2] `go vet ./...` | 0 | 1 (bad-vet) | `fmt.Printf format %d has arg "x" of wrong type string` | — |
| go | [3] `go test ./...` | 0 | 1 (bad-test) | `Hello("Go") = "Hi, Go", <nil>` | — |
| go | [4] `go mod tidy -diff` | 0 | 1 (bad-tidy: лишний require) | `-require golang.org/x/text v0.20.0` | — |
| go | [5] новая: нет `http.Get/Post/…`, `http.DefaultClient` вне тестов | 0 | 1 (bad) | `fetch.go:18: resp, err := http.Get(url)` | Сделано: HTTP без тайм-аута проходил [1]–[4] |
| go | [6] новая: `go.work` не в гите (`git ls-files`) | 0 | 1 (bad) | (пусто) | Сделано: закоммиченный `go.work` проходил [1]–[4]. `init()`, глобальное состояние, `_ = f()` машиной не ловятся — в «Частые ошибки» сказано, что их смотрит ревьюер |
| php | [1] `composer validate --strict --no-check-publish` | 1 (ложно) → 0 | 2 (bad-lock: lock отстал) | `No license specified` | Сделано: `--no-check-publish` снимает только `description`, без `license` `--strict` даёт 1. В «Устройство»: `"license": "proprietary"`; «Частые ошибки» поправлены |
| php | [2] новая: `test -f composer.lock` | 0 | 1 (bad: lock удалён) | (пусто) | Сделано: validate без lock — код 0 |
| php | [3] `vendor/bin/php-cs-fixer check` | 8 → 0 после `fix` | 8 (bad: нет `declare(strict_types=1)`) | `+declare(strict_types=1);` | Сделано: `@PER-CS` пишет `{}` у пустых тел — код в стиле PSR-12 даёт 8 (в «Частые ошибки»). `@PER-CS` не требует `strict_types` — в «Устройство» правило `declare_strict_types` + `setRiskyAllowed(true)` |
| php | [4] `vendor/bin/phpunit --fail-on-warning --fail-on-empty-test-suite` | 0 | 1 (bad-test) | `Failed asserting that two strings are identical.` | — |
| php | [5] `vendor/bin/phpstan analyse --no-progress` | не прогнать (127) | не прогнать | `vendor/bin/phpstan: not found` | PHPStan не скачался (см. «Не прогнано») |
| php | [6] новая: grep `var_dump/dd/dump/die/exit/eval/extract` в `src/` | 0 | 1 (bad) | `src/Debug.php:9: var_dump($input);` | Сделано: проходили все прочие части. `@` машиной не ловится |
| java | [1] `test -x ./gradlew -o -x ./mvnw` | 0 | 1 (без обёртки) | (пусто) | — |
| java | [2] `./gradlew build` (Gradle 9.9.0, toolchain 25) | 0 | 1 (bad-test); bad — 0 | `AppTest > appHasAGreeting() FAILED` | Без JDK 25 на машине сборка падает: foojay идёт на `api.foojay.io` — в «Частые ошибки». В «Устройство» `-Xlint:all -Werror`, иначе «без предупреждений» не проверяется |
| java | [3] новая: нет `sourceCompatibility/targetCompatibility` | 0 | 1 (bad) | (имя файла) | Сделано: build с ними зелёный |
| java | [4] новая: пустой `catch`, `printStackTrace()` (`grep -Pz`) | 0 | 1 (bad) | `Store.java` | Сделано |
| java | [5] новая: JUnit 4 рядом с Jupiter | 0 | 1 (bad) | (пусто) | Сделано: смесь собирается и проходит |
| java | [6] новая: `gradle-wrapper.jar` в гите | 0 | 1 (bad-jar) | `pathspec … did not match` | Сделано: «Частые ошибки» это называли, поле не проверяло |
| kotlin | [1] `test -x ./gradlew` | 0 | — | — | — |
| kotlin | [2] `./gradlew build` (Gradle 9.8.1, Kotlin 2.5.0, ktlint) | 0 | 1 (bad-fmt, bad-test, bad-jup); bad — 0 | `Bad.kt:2:4 Single space expected after the fun keyword`; `did not discover any tests` | Сделано: «забыт `useJUnitPlatform()` — тесты молча не идут» неверно для Gradle 9: с `kotlin("test")` идут на JUnit 4, с Jupiter — сборка падает |
| kotlin | [3] новая: нет `!!`, `lateinit`, `GlobalScope` вне `test/` | 0 | 1 (bad) | `Store.kt:11: … orders!!.first().id` | Сделано: build с ними зелёный. `var` в `data class`, `MutableList` наружу — ревьюер |
| csharp-dotnet | [1] `dotnet build -p:TreatWarningsAsErrors=true` | 0 | 1 (bad: `throw ex;` CA2200; bad-warn: CS0219; bad-ver: NU1008) | `error CA2200: Re-throwing caught exception changes stack information` | — |
| csharp-dotnet | [2] `dotnet test --no-build -- RunConfiguration.TreatNoTestsAsError=true` | 0 | 1 (bad-test, bad-notests) | `No test is available in …Demo.Tests.dll` | Сделано: без флага пустой тестовый проект давал 0 |
| csharp-dotnet | [3] `dotnet format --verify-no-changes` | 2 (ложно) → 0 | 2 (bad-fmt) | `error FINALNEWLINE: Fix final newline. Delete 1 characters.` | Сделано: `dotnet new editorconfig` пишет `insert_final_newline = false` — в «Устройство» и «Частые ошибки»: ставить `true` |
| csharp-dotnet | [4] новая: `async void` (кроме `EventArgs`), `.Wait()`, `GetAwaiter().GetResult()`, `LangVersion` latest/preview | 0 | 1 (bad) | `Worker.cs:5: public async void Fire()` | Сделано: сборка ловила из «Запрещено» только `throw ex;` и версии в `.csproj` |
| csharp-dotnet | [5] новая: пустой `catch` (`grep -Pz`) | 0 | 1 (bad) | `Worker.cs` | Сделано. `.Result` и `!` — ревьюер (у grep ложные срабатывания) |
| kubernetes | [1] нет `image: …:latest` | 0 | 1 (bad) | `deployment.yaml:20: image: ghcr.io/acme/api:latest` | — |
| kubernetes | [2] нет образа без тега | 0 | 1 (bad-notag: `image: busybox`) | `deployment.yaml:20: image: busybox` | — (замечание прогона 1 уже учтено) |
| kubernetes | [3] нет privileged/hostNetwork/… `: true` | 0 | 1 (bad) | `privileged: true` | — |
| kubernetes | [4] нет `kind: Secret` | 0 | 1 (bad) | `./deploy/base/secret.yaml` | — |
| kubernetes | [5] новая: `if command -v kubeconform …; then … kubeconform -strict -ignore-missing-schemas -skip Kustomization,Component; fi` (вне `overlays/`, `templates/`) | 0 (с Helm-чартом и workflow в репо) | 123 (bad-schema) | `containerPort: got string, want integer`; `additional properties 'terminationGracePeriodSecond' not allowed` | Сделано. Патчи оверлеев отдельно схему не проходят (`missing property 'selector'`) — поэтому `overlays/` обходит; без сети к `raw.githubusercontent.com` падает «failed downloading schema» — в «Частые ошибки» |
| swift | все части | не прогнать | не прогнать | — | Тулчейн не поставить (см. «Не прогнано») |

## Не прогнано
- swift (все три части) — тулчейна нет и поставить нельзя: `download.swift.org` закрыт прокси (403), в apt Ubuntu 24.04 пакета нет. Нужен хост `download.swift.org` (или образ с Swift). Локально на macOS тулчейн сломан (прогон 1).
- php: часть `vendor/bin/phpstan analyse` — PHPStan не скачался: пакет `phpstan/phpstan` отдаётся только zip-архивом через `api.github.com` (403 «GitHub access to this repository is not enabled for this session»), исходников у него нет; загрузку phar с релизов GitHub отклонил автоматический классификатор разрешений. Нужен доступ к `api.github.com/repos/phpstan/phpstan` или разрешение скачать phar.
- php: PHP в контейнере 8.3 — образец на PHPUnit 12.5 вместо 13.5 из записи (запись это допускает для 8.3).
- kubernetes: рендер оверлеев `kubectl kustomize … | kubeconform` — kubectl не ставил; проверка поля смотрит манифесты вне `overlays/` и `templates/`. `kubectl apply --dry-run=server` — нужен кластер.
- grep с `-P` (java, csharp-dotnet: пустой `catch`) на macOS (BSD grep без `-P`) молча проходит — на Linux проверено.
