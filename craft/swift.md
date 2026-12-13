---
id: swift
вид: основа
применяется: ext=.swift; files=Package.swift,Package.resolved
покрывает: swiftpm:apple/swift-log
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 — Swift 6.4.3 (Linux, образ swift:latest); образцы правильный, сломанный, пустой (docs/runs/craft-check-2026-12.md)
источники: https://www.swift.org/getting-started/cli-swiftpm/ https://www.swift.org/install/ https://www.swift.org/blog/swift-6.4-released/ https://docs.swift.org/latest/documentation/packagemanagerdocs/creatingswiftpackage https://docs.swift.org/latest/documentation/packagemanagerdocs/resolvingpackageversions https://raw.githubusercontent.com/swiftlang/swift-migration-guide/main/Guide.docc/EnableDataRaceSafety.md https://github.com/swiftlang/swift-format https://github.com/swiftlang/swift-testing https://raw.githubusercontent.com/apple/swift-log/main/README.md https://github.com/affaan-m/ECC/tree/main/rules/swift
проверки: swift build -Xswiftc -warnings-as-errors || swift test || test -n "$(swift test list)" || swift format lint --strict --recursive Sources Tests
---
# Основа: проект на Swift (SwiftPM)

Сверено со swift.org и документацией SwiftPM на docs.swift.org (Swift 6.4.3, декабрь 2026). Запись про пакеты SwiftPM: серверы, утилиты, библиотеки. Приложение для iOS/macOS собирается в Xcode (`xcodebuild`) — правила кода те же, сборка своя.

## Коротко

- Проект — пакет SwiftPM: `swift package init --type executable` (программа), `--type library` (по умолчанию), `--type tool` (утилита с разбором аргументов). Сборка `swift build`, запуск `swift run`, тесты `swift test`. Шаблон `package init` пишет отступ 4 пробела, а swift-format по умолчанию ждёт 2: сразу после init — `.swift-format` с `"indentation": {"spaces": 4}` или `swift format --in-place --recursive Sources Tests`, иначе проверка упадёт на чистом проекте.
- Первая строка `Package.swift` — `// swift-tools-version: 6.x`: от 6.0 включён режим языка Swift 6 со строгой проверкой гонок данных. Оставить 5.x — значит молча отключить её.
- `Package.resolved` приложения и сервиса — в гит; в CI — `--force-resolved-versions`. `.build/` — не в гит. Новая зависимость — только с карточкой решения.
- Тесты — **Swift Testing** (`import Testing`, `@Test`, `#expect`): входит в тулчейн Swift 6, зависимость не нужна.
- Код: `let` и `struct` по умолчанию; общее изменяемое состояние — в `actor`; типы, которые ходят между задачами, — `Sendable`.
- Готово, когда: `swift build` без предупреждений, `swift test` зелёный, `swift format lint --strict` чистый.

## Устройство

```
<проект>/
  Package.swift              # swift-tools-version, цели, зависимости
  Package.resolved           # в гит для программ и сервисов
  .swift-format              # настройки форматтера (JSON): отступ под шаблон проекта
  Sources/
    <Имя>/main.swift         # или @main: тонкий вход
    <Имя>Core/…              # логика — отдельной целью-библиотекой
  Tests/
    <Имя>CoreTests/…
```

- Логика — в библиотечной цели, программа — тонкая обёртка над ней: тестовая цель зависит от библиотеки.
- Предупреждения как ошибки (Swift 6.2+): в цели `swiftSettings: [.treatAllWarnings(as: .error)]`.
- Переход старого кода: по целям `.swiftLanguageMode(.v5)` и постепенно включать проверки, а не наоборот.
- Конкурентность — структурная: `async let`, `TaskGroup`; `Task { }` без хранения и отмены — нет.
- Журнал — не `print`: на сервере и в утилитах — **swift-log** (`.package(url: "https://github.com/apple/swift-log", from: "1.6.0")`, `Logger(label: "<обратный-домен>.<модуль>")`); в приложениях Apple — `os.Logger`.
- Форматтер — `swift format` из тулчейна (swift-format от swiftlang). Настройки по умолчанию: `swift format dump-configuration`.

## Запрещено

- `try!`, `as!` и `!` для распаковки на данных снаружи.
- `@unchecked Sendable` и `nonisolated(unsafe)` без комментария, почему это безопасно.
- `DispatchQueue` и блокировки в новом коде там, где хватает `actor` и `async`.
- Секреты в коде и `UserDefaults`; на устройствах Apple — Keychain.
- Два форматтера сразу (swift-format и SwiftFormat) — выбрать один, по умолчанию тот, что в тулчейне.

## Частые ошибки

- `swift format lint` без `--strict` выходит с кодом 0 даже с замечаниями стиля.
- `swift build` без `treatAllWarnings` в цели выходит с кодом 0 при предупреждениях — проверка собирает с `-Xswiftc -warnings-as-errors` (удалённые зависимости вроде swift-log это не ломает).
- Тестовая цель без единого `@Test` — `swift test` зелёный («0 tests»); отсюда `swift test list` в проверках.
- Ждать, что `Package.resolved` закрепит версии у тех, кто подключил твою библиотеку: он действует только для корневого пакета.
- Флаг покрытия `--enable-code-coverage` устарел — теперь `--enable-coverage`.
- Сильные ссылки в замыканиях, которые хранит объект, — цикл удержания; `[weak self]` там, где замыкание живёт дольше вызова.
- Ловить ошибку и терять её тип: в Swift 6 есть типизированные `throws(MyError)` для своих ошибок.

## Готово, когда

- `swift build -Xswiftc -warnings-as-errors` — без ошибок;
- `swift test` — зелёный, `swift test list` не пуст, тесты есть на каждую функцию с логикой;
- `swift format lint --strict --recursive Sources Tests` — код выхода 0;
- в README одна команда запуска (`swift run <имя>`), и она работает в чистой папке.
