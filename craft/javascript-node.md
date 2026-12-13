---
id: javascript-node
вид: основа
применяется: ext=.js,.mjs,.cjs; files=package.json,package-lock.json,.nvmrc,.node-version
покрывает:
проверено: 2026-12-12
статус: черновик; проверено в прогоне 2026-12-13 (веб-приложение TS/React/Tailwind) — «черновик» держит тест test_craft_languages
источники: https://nodejs.org/api/packages.html https://nodejs.org/api/test.html https://nodejs.org/en/about/previous-releases https://nodejs.org/api/typescript.html https://docs.npmjs.com/cli/v12/commands/npm-ci https://docs.npmjs.com/cli/v12/commands/npm-ls https://raw.githubusercontent.com/github/awesome-copilot/main/instructions/nodejs-javascript-vitest.instructions.md
проверки: test -f package-lock.json -o -f pnpm-lock.yaml -o -f yarn.lock -o -f bun.lock || npm ls --depth=0 || npm test
---
# Основа: JavaScript на Node.js

Сверено с документацией nodejs.org (v26) и исходниками документации npm. Запись — про Node и пакеты; для TypeScript поверх неё — запись `typescript`.

## Коротко

- Node — только LTS-ветка: для нового кода текущая (v26), не ниже v22. Версия — в `.nvmrc` и `"engines"` в `package.json`. Нечётные и alpha-ветки — не в работу.
- Менеджер пакетов — **npm** (если в проекте уже pnpm/yarn — он). `package.json` и файл блокировки — в гит, `node_modules/` — нет. В CI и на чистой машине — `npm ci`, не `npm install`. Новый пакет — только с карточкой решения.
- В `package.json` всегда `"type": "module"`: код — ES-модули, `import`/`export`, у относительных импортов расширение (`./calc.js`).
- Встроенное прежде пакетов: `node:test` и `node:assert` для тестов (код для браузера — Vitest с jsdom по записи `react`: нужен DOM), `fetch`, `node:fs/promises`, `node:util` (`parseArgs`, `styleText`), `--env-file` вместо dotenv. Встроенные — с префиксом `node:`.
- Асинхронность — `async`/`await`; колбэки — через `util.promisify`.
- Готово, когда: `npm ls --depth=0` без проблем, `npm test` зелёный (и тесты в нём правда есть), запуск — одной командой из README.

## Устройство

```
<проект>/
  package.json         # name, "type": "module", "engines", "exports" или "bin", scripts
  package-lock.json    # в гит
  .nvmrc               # версия Node
  src/
    index.js           # тонкий вход: аргументы, окружение → вызов логики
    <модуль>.js        # логика: функции без ввода-вывода
  test/
    <модуль>.test.js   # node --test находит **/*.test.js сам
```

- `scripts`: `"test": "node --test"`, `"start": "node src/index.js"`; если нужна сборка — `"build"`. В шаблоне Vite нет `test`, `engines` и `.nvmrc` — дописать.
- Пакет-библиотека описывает вход через `"exports"` (условие `"types"` первым, `"default"` последним); всё, что не перечислено, снаружи недоступно. Внутренние псевдонимы — `"imports"` с `#`.
- Настройки — `process.env`, читать в одном месте при старте и проверять; секреты — не в гит.
- Ошибки: `throw new Error("…", { cause })`; необработанный отказ промиса — ошибка программы, не шум.
- Длинные операции принимают `AbortSignal`; у сетевых запросов — тайм-аут (`AbortSignal.timeout(ms)`).

## Запрещено

- `npm install` в CI; проект без файла блокировки; правка файла блокировки руками.
- Смешивать CommonJS и ESM в одном пакете без причины; `require` в ESM-коде.
- `console.log` для диагностики в рабочем коде — журнал по карточке или `console.error` осознанно.
- Синхронный ввод-вывод (`readFileSync` и т. п.) в обработчиках запросов.
- `eval`, `new Function`, `child_process.exec` со строкой из ввода (если нужно — `execFile` с массивом аргументов).
- Пакет на то, что есть в Node: `node-fetch`, `uuid` (`crypto.randomUUID`), `dotenv`, `mkdirp`.

## Частые ошибки

- Нет `"type"` — `.js` читается как CommonJS; не полагаться на автоопределение синтаксиса.
- Импорт без расширения в ESM — ошибка «модуль не найден».
- `node --test` без найденных тестов выходит с кодом 0 — убедись, что тесты правда запускаются.
- Node выполняет `.ts` (снятие типов), но типы не проверяет и `tsconfig` не читает — проверка типов только через `tsc`.
- `npm ls` с лишними пакетами выходит с кодом 0 — лишнее видно только в выводе.

## Готово, когда

- файл блокировки в гит, `npm ci` проходит в чистой папке;
- `npm ls --depth=0` — код 0 (нет недостающих и несовместимых пакетов);
- `npm test` — зелёный, тесты есть на каждую функцию с логикой и падают, если её сломать;
- в README одна команда запуска (`npm start`), и она работает после `npm ci`.
