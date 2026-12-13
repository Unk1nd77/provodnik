---
id: cpp
вид: основа
применяется: ext=.cpp,.cc,.cxx,.hpp,.hh,.hxx; files=CMakeLists.txt,CMakePresets.json,vcpkg.json,conanfile.txt,conanfile.py
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/Kitware/CMake/master/Help/manual/cmake-presets.7.rst https://raw.githubusercontent.com/Kitware/CMake/master/Help/manual/ctest.1.rst https://raw.githubusercontent.com/Kitware/CMake/master/Help/command/target_compile_features.rst https://raw.githubusercontent.com/Kitware/CMake/master/Help/command/cmake_minimum_required.rst https://raw.githubusercontent.com/isocpp/CppCoreGuidelines/master/CppCoreGuidelines.md https://github.com/google/sanitizers/wiki/AddressSanitizer https://github.com/affaan-m/ECC/tree/main/rules/cpp
проверки: cmake -S . -B build || cmake --build build || ctest --test-dir build --output-on-failure --no-tests=error
---
# Основа: проект на C++ (CMake)

Сверено с исходниками документации CMake (4.5, ноябрь 2026), C++ Core Guidelines и вики AddressSanitizer. cmake.org и cppreference из облака не открывались — читаны исходные страницы.

## Коротко

- Сборка — **CMake**, правила — на цели, не глобально: `target_compile_features(<цель> PUBLIC cxx_std_20)`, `target_compile_options`, `target_link_libraries`. `CMAKE_CXX_FLAGS` руками не трогать.
- Сборка вне исходников: `cmake -S . -B build`, `cmake --build build`, тесты — `ctest --test-dir build`. `build/` — не в гит. Общие настройки — `CMakePresets.json` (в гит), личные — `CMakeUserPresets.json` (не в гит).
- Память — RAII: владение через `std::unique_ptr` / `std::make_unique`, контейнеры и `std::string`; явных `new`/`delete` нет. Сырой указатель — только «смотрю, не владею».
- Каждый объект инициализирован при объявлении; по умолчанию `const`.
- Зависимости — через менеджер (vcpkg в режиме манифеста `vcpkg.json` или Conan), не копией исходников в репозиторий. Новая — только с карточкой решения.
- Готово, когда: сборка без предупреждений (`-Wall -Wextra -Wpedantic` как ошибки на своих целях), `ctest` зелёный и тесты в нём правда есть, прогон с санитайзерами чистый.

## Устройство

```
<проект>/
  CMakeLists.txt     # cmake_minimum_required(VERSION 3.25...4.5), project(), цели
  CMakePresets.json  # в гит: конфигурации debug / release / asan
  vcpkg.json         # если есть зависимости
  src/
    <модуль>.hpp     # заголовок самодостаточен, с защитой от повторного включения
    <модуль>.cpp
    main.cpp         # тонкий вход: аргументы → вызов библиотеки
  tests/
    <модуль>_test.cpp
```

- Логика — в библиотечной цели (`add_library(core …)`), программа и тесты линкуются с ней. Так тесты проверяют тот же код, что и программа.
- Тесты: `enable_testing()` (или `include(CTest)`) и `add_test(...)` на каждый тестовый бинарник; фреймворк — умолчание книги GoogleTest (через `FetchContent` с закреплённым тегом); Catch2 — если уже в проекте; иное — по карточке.
- Стандарт — C++20 по умолчанию; C++23 — если компиляторы проекта его держат (проверь таблицу поддержки, Clang поддерживает не всё).
- Санитайзеры — отдельная конфигурация: `-fsanitize=address,undefined -fno-omit-frame-pointer -g` и в компиляции, и в линковке. ASan и TSan вместе не включать.
- `set(CMAKE_EXPORT_COMPILE_COMMANDS ON)` — чтобы clang-tidy и редакторы видели флаги.

## Запрещено

- `new`/`delete`, `malloc`/`free` в своём коде; владение через сырой указатель.
- `strcpy`, `sprintf`, `gets` и арифметика указателей вместо `std::string`, `std::format`, `std::span`.
- `using namespace` в заголовке на уровне файла; заголовок, который не собирается сам по себе.
- `cmake_minimum_required` ниже 3.5 — в CMake 4 это ошибка; ниже 3.10 — предупреждение. Писать диапазоном `3.25...4.5`.
- Глобальные флаги (`CMAKE_CXX_FLAGS`, `add_compile_options` на весь проект) вместо свойств цели.
- Неопределённое поведение «работает же»: чтение неинициализированного, выход за границы, гонки.

## Частые ошибки

- Нет `enable_testing()`/`add_test` — `ctest` находит 0 тестов и выходит с кодом 0. Поэтому в проверке `--no-tests=error` (CMake 3.26+).
- Многоконфигурационный генератор (Visual Studio, Ninja Multi-Config): без `--config`/`-C <конфиг>` собирается и тестируется не то.
- `CMAKE_TOOLCHAIN_FILE` для vcpkg задан после `project()` — не работает; задавать в пресете или до `project()`.
- Санитайзер только при компиляции, без линковки — ошибка сборки или тихо без проверок.
- Правило пяти: написал деструктор — продумай копирование и перемещение; лучше правило нуля.

## Готово, когда

- `cmake -S . -B build`, `cmake --build build` — без ошибок и предупреждений;
- `ctest --test-dir build --output-on-failure --no-tests=error` — зелёный;
- сборка в конфигурации с ASan+UBSan и прогон тестов в ней — без отчётов санитайзера;
- в README команды сборки и запуска, и они работают в чистой папке.
