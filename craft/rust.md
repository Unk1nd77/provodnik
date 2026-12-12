---
id: rust
вид: основа
применяется: ext=.rs; files=Cargo.toml,Cargo.lock,rust-toolchain.toml
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/rust-lang/cargo/master/doc/book/src/guide/project-layout.md https://raw.githubusercontent.com/rust-lang/cargo/master/doc/book/src/faq.md https://raw.githubusercontent.com/rust-lang/cargo/master/doc/book/src/reference/workspaces.md https://raw.githubusercontent.com/rust-lang/rust/main/RELEASES.md https://raw.githubusercontent.com/rust-lang/rust-clippy/master/README.md https://raw.githubusercontent.com/rust-lang/rustfmt/master/README.md https://github.com/affaan-m/ECC/tree/main/rules/rust
проверки: cargo fmt --check || cargo clippy --all-targets -- -D warnings || cargo test --locked
---
# Основа: проект на Rust

Сверено с исходниками книги Cargo, RELEASES.md (Rust 1.100, ноябрь 2026), README clippy и rustfmt. doc.rust-lang.org из облака не открывался — читаны его исходные страницы.

## Коротко

- Проект — `cargo new <имя>` (программа) или `cargo new --lib`. Пишет `edition = "2024"`; без строки `edition` Cargo молча берёт 2015 — строка обязательна.
- `Cargo.toml` и `Cargo.lock` — в гит (так делает `cargo new`), `target/` — нет. Зависимость — `cargo add <крейт>`, только с карточкой решения.
- Устройство: `src/main.rs` — тонкий вход, логика в `src/lib.rs` и модулях; модульные тесты — `#[cfg(test)] mod tests` в том же файле, интеграционные — `tests/`.
- Ошибки — `Result` и `?`. `unwrap()`/`expect()` — только в тестах и для доказанно невозможного (с причиной в тексте `expect`). Библиотека — свой тип ошибки, программа может собирать их в один.
- `unsafe` — только с комментарием `// SAFETY:` о том, почему это верно.
- Готово, когда: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`, `cargo test --locked` — чистые.

## Устройство

```
<проект>/
  Cargo.toml         # [package] name, version, edition = "2024", rust-version
  Cargo.lock         # в гит
  rust-toolchain.toml# по желанию: закрепить версию и компоненты (rustfmt, clippy)
  src/
    main.rs          # разбор аргументов → вызов lib, без логики
    lib.rs           # публичный интерфейс крейта
    <модуль>.rs
    bin/<имя>.rs     # если программ несколько
  tests/<тема>.rs    # интеграционные тесты: только публичный интерфейс
```

- Рабочее пространство (несколько крейтов): корневой `Cargo.toml` с `[workspace]`, общий `Cargo.lock` и `target/`; общие версии — `[workspace.dependencies]`, общие правила — `[workspace.lints]`. У виртуального рабочего пространства `resolver = "3"` писать явно.
- Видимость минимальная: `pub(crate)` по умолчанию, `pub` — только то, что обещано наружу.
- Параметры — заимствования (`&str`, `&[T]`), владение — когда функция правда хранит значение.
- Начиная с Cargo 1.97 предупреждения можно запретить без пересборки кэша: `CARGO_BUILD_WARNINGS=deny cargo clippy --all-targets`. Флаг `-- -D warnings` тоже работает.

## Запрещено

- `unwrap()` на данных снаружи (ввод, сеть, файлы, разбор).
- `unsafe` без `// SAFETY:` и без причины в карточке решения.
- `RUSTFLAGS="-D warnings"` для CI — сбрасывает кэш сборки; есть `-- -D warnings` у clippy или `build.warnings`.
- `clone()` ради того, чтобы «успокоить заёмщик», без понимания, кто владеет данными.
- Глобальное изменяемое состояние (`static mut`); блокирующий ввод-вывод внутри async-кода.
- Отключать предупреждение `#[allow(...)]` без комментария, почему.

## Частые ошибки

- Нет `--all-targets` у clippy — тесты и примеры не проверяются.
- `rustfmt` отдельно, а не `cargo fmt`: тогда не читается edition из `Cargo.toml`; если нужен `rustfmt.toml`, указать в нём `style_edition`.
- Ожидать doc-тесты у крейта без `lib.rs`: они идут только для библиотеки.
- `cargo test` останавливается на первом упавшем тестовом бинарнике — `--no-fail-fast`, чтобы увидеть все.
- Рабочее пространство: `cargo test` в корне виртуального пространства идёт по всем членам, в корне крейта-члена — только по нему; для всех — `--workspace`.

## Готово, когда

- `cargo fmt --check` — код выхода 0 (1 — нужно форматирование);
- `cargo clippy --all-targets -- -D warnings` — без замечаний;
- `cargo test --locked` — зелёный, и `Cargo.lock` не пришлось менять;
- в README одна команда запуска (`cargo run --release -- <аргументы>`), и она работает в чистой папке.
