---
id: csharp-dotnet
вид: основа
применяется: ext=.cs; files=*.csproj,*.sln,*.slnx,Directory.Build.props,Directory.Packages.props,global.json
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (.NET SDK 10.0.116, xUnit (VSTest)) только на Linux в облаке, macOS не проверено — docs/runs/craft-check-2026-12.md
источники: https://dotnet.microsoft.com/en-us/platform/support/policy/dotnet-core https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-format https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-test https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-test-vstest https://learn.microsoft.com/en-us/dotnet/core/tools/dotnet-new-sdk-templates https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/compiler-options/errors-warnings https://learn.microsoft.com/en-us/nuget/consume-packages/central-package-management https://learn.microsoft.com/en-us/nuget/concepts/auditing-packages https://github.com/affaan-m/ECC/tree/main/rules/csharp
проверки: dotnet build -p:TreatWarningsAsErrors=true || dotnet test --no-build -- RunConfiguration.TreatNoTestsAsError=true || dotnet format --verify-no-changes || grep -rqsE --include=*.csproj "Microsoft.NET.Test.Sdk|MSTest.Sdk|IsTestProject" . || ! grep -rnE "(^|[^[:alnum:]_])async[[:space:]]+void[[:space:]]|\.Wait\(\)|\.GetAwaiter\(\)\.GetResult\(\)|<LangVersion>[[:space:]]*(latest|preview)" --include=*.cs --include=*.csproj --include=*.props --exclude-dir=bin --exclude-dir=obj . | grep -v EventArgs || ! grep -rlPz --include=*.cs --exclude-dir=bin --exclude-dir=obj "catch\s*(\([^)]*\))?\s*\{\s*\}" .
---
# Основа: проект на C# / .NET

Сверено с политикой поддержки .NET (обновлена 2026-12-08) и документацией на learn.microsoft.com (.NET CLI, компилятор C#, NuGet).

## Коротко

- Платформа — текущая LTS: **.NET 10** (поддержка до ноября 2028). .NET 11 — STS, брать только с карточкой решения. .NET 8 и 9 вне поддержки.
- Проект — `dotnet new <шаблон>` (`console`, `classlib`, `webapi`, `xunit`…), решение — `dotnet new sln` (с .NET 10 это `.slnx`). Версию SDK закрепить `global.json` (`dotnet new globaljson`).
- Общие свойства — в `Directory.Build.props` (`Nullable=enable`, `TreatWarningsAsErrors=true`, `ImplicitUsings`). Версии пакетов — централизованно в `Directory.Packages.props` (`ManagePackageVersionsCentrally=true`), в `.csproj` — `PackageReference` без версии. Новый пакет — только с карточкой решения.
- Nullable включён везде; `null` проверять `is null` / `is not null`.
- Асинхронность до конца: `async`/`await` и `CancellationToken`; `.Result` и `.Wait()` — нельзя.
- Готово, когда: `dotnet build` без предупреждений, `dotnet test` зелёный и находит тесты, `dotnet format --verify-no-changes` выходит с кодом 0.

## Устройство

```
<проект>/
  global.json                # версия SDK
  Directory.Build.props      # Nullable, TreatWarningsAsErrors, LangVersion не «latest»
  Directory.Packages.props   # версии всех пакетов
  .editorconfig              # стиль — его читает dotnet format; после `dotnet new editorconfig` — insert_final_newline = true
  <Имя>.slnx
  src/<Имя>/<Имя>.csproj
    Program.cs               # тонкий вход: настройка и запуск
  tests/<Имя>.Tests/<Имя>.Tests.csproj
```

- Пространства имён — на уровне файла (`namespace Foo;`), по папкам.
- Данные — `record` и `with`; поля `readonly`; модификаторы доступа явно.
- Внедрение зависимостей — через встроенный контейнер (`Microsoft.Extensions.DependencyInjection`), настройки — `IOptions<T>` из конфигурации и окружения.
- Журнал — `ILogger<T>` с именованными местами подстановки (`"Заказ {OrderId}"`), не интерполяция строк.
- Аудит пакетов NuGet включён по умолчанию; с `TreatWarningsAsErrors` уязвимый пакет (NU1901–NU1904) ломает сборку — так и задумано.
- Приложению — файл блокировки: `RestorePackagesWithLockFile=true`, `packages.lock.json` в гит, в CI `dotnet restore --locked-mode`. Библиотеке файл блокировки не коммитить.

## Запрещено

- `async void` (кроме обработчиков событий), `.Result`, `.Wait()`, `Task.Run` для «асинхронности» синхронного кода в ASP.NET.
- `catch (Exception) { }`; повторный бросок `throw ex;` вместо `throw;` (теряет стек).
- `LangVersion=latest` — зависит от машины; не задавать или задавать конкретную.
- Версии пакетов в `.csproj` при включённом центральном управлении.
- Секреты в `appsettings.json` в гите — окружение или user-secrets в разработке.
- Подавлять предупреждение nullable через `!` без комментария, почему значение не `null`.

## Частые ошибки

- `dotnet new editorconfig` пишет `insert_final_newline = false`: любой `.cs` с переводом строки в конце `dotnet format --verify-no-changes` считает ошибкой (FINALNEWLINE) — сразу поставить `true` (прогон 2 в облаке, 6aa347e).
- `async void`, `.Wait()`, `GetAwaiter().GetResult()`, пустой `catch`, `LangVersion=latest` сборка не ловит — ловит grep из заголовка (`EventArgs` пропускает); `.Result` — ревьюер.
- `TreatWarningsAsErrors` касается не только компилятора C#: предупреждения аудита NuGet тоже становятся ошибками. Это не повод отключать аудит.
- VSTest считает «0 тестов» успехом (код 0, «No test is available»), а решение без тестового проекта `dotnet test` проходит молча — отсюда `TreatNoTestsAsError` и поиск тестового проекта в проверках. Аргумент после `--` — для VSTest (шаблоны `dotnet new xunit`/`mstest`); с Microsoft.Testing.Platform не проверено в прогоне.
- Обновление SDK ломает `--locked-mode` — закрепить SDK в `global.json`.
- `HttpClient` через `new` на каждый запрос — исчерпание сокетов; брать `IHttpClientFactory`.
- `DateTime.Now` в логике — `TimeProvider` или `DateTimeOffset.UtcNow`.

## Готово, когда

- `dotnet build -p:TreatWarningsAsErrors=true` — без ошибок и предупреждений;
- `dotnet test --no-build -- RunConfiguration.TreatNoTestsAsError=true` — зелёный, тесты есть на каждый класс с логикой;
- `dotnet format --verify-no-changes` — код выхода 0;
- в README одна команда запуска (`dotnet run --project src/<Имя>`), и она работает в чистой папке.
