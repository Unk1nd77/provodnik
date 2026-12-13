---
id: typescript
вид: основа
применяется: ext=.ts,.tsx,.mts,.cts; files=tsconfig.json,tsconfig.*.json; deps=npm:typescript
покрывает: npm:typescript, npm:@types/node
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/microsoft/TypeScript-Website/v2/packages/documentation/copy/en/release-notes/TypeScript%206.0.md https://raw.githubusercontent.com/microsoft/TypeScript-Website/v2/packages/tsconfig-reference/copy/en/options/module.md https://raw.githubusercontent.com/microsoft/TypeScript-Website/v2/packages/tsconfig-reference/copy/en/options/verbatimModuleSyntax.md https://raw.githubusercontent.com/microsoft/TypeScript-Website/v2/packages/tsconfig-reference/copy/en/options/noUncheckedIndexedAccess.md https://github.com/microsoft/typescript-go https://nodejs.org/api/typescript.html https://github.com/affaan-m/ECC/tree/main/rules/typescript
проверки: test -f tsconfig.json || node_modules/.bin/tsc --noEmit || npm test
---
# Основа: проект на TypeScript

Сверено с исходниками сайта TypeScript (заметки 6.0, справочник tsconfig), README typescript-go (TypeScript 7.0 — компилятор на Go) и nodejs.org. typescriptlang.org из облака не открывался. Пакеты, `package.json`, тесты на Node — по записи `javascript-node`; здесь — что добавляет TypeScript.

## Коротко

- Компилятор — пакет `typescript` в `devDependencies` проекта (`npm i -D typescript @types/node`), команда — `tsc` из `node_modules/.bin`. Глобальный `tsc` и `npx tsc` без установленного пакета — нельзя: возьмут чужую версию.
- `tsconfig.json` — от `tsc --init` и строгий: `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `verbatimModuleSyntax`, `isolatedModules`. Для Node — `"module": "nodenext"`; для кода под сборщик — `"module": "esnext"`, `"moduleResolution": "bundler"`.
- С TypeScript 6 `types` по умолчанию пуст: для Node нужен `"types": ["node"]`.
- Типы не проверяются при запуске: ни Node (снятие типов), ни сборщики. Проверка — только `tsc --noEmit`, в `npm test` или отдельным шагом.
- Внешние данные — `unknown` и проверка (схема по карточке, например Zod), не `any` и не `as`.
- Готово, когда: `tsc --noEmit` чистый, тесты зелёные.

## Устройство

```
<проект>/
  package.json        # "type": "module", devDependencies: typescript, @types/node
  tsconfig.json       # strict + флаги ниже; rootDir: src, outDir: dist
  src/
    index.ts          # тонкий вход
    <модуль>.ts
  test/<модуль>.test.ts
```

- Запуск без сборки на Node 22.18+/24+: `node src/index.ts` — Node снимает типы сам. Тогда в tsconfig: `"noEmit": true`, `"erasableSyntaxOnly": true`, `"rewriteRelativeImportExtensions": true`, импорты с расширением `.ts`.
- Со сборкой: `tsc` в `dist/`, импорты с расширением `.js` (так требует `nodenext`), запуск `node dist/index.js`.
- Экспортируемые функции — с явными типами параметров и возврата; локальные — выводятся.
- Объединения литералов (`"draft" | "sent"`) вместо `enum`; `interface` — для расширяемых форм, `type` — для объединений.
- Пойманная ошибка — `unknown`: сузить (`err instanceof Error`) прежде чем читать `.message`.

## Запрещено

- `any` (явный и неявный), `@ts-ignore`; `@ts-expect-error` — только с причиной в комментарии.
- `as` для «успокоения» компилятора и `!` вместо проверки на `undefined`.
- `enum`, `namespace`, свойства-параметры конструктора, декораторы — если код запускается снятием типов (Node их не поддерживает); `erasableSyntaxOnly` это ловит.
- Ослаблять `strict` и флаги tsconfig ради сборки.
- `baseUrl` и `paths` без сборщика: устарели в TypeScript 6, Node их не читает — вместо них `"imports"` в `package.json`.
- `tsc файл.ts` при наличии `tsconfig.json` — в 6.0 это ошибка; только `tsc -p` или `tsc`.

## Частые ошибки

- Относительный импорт без расширения при `nodenext` — ошибка TS2835.
- Нет `"types": ["node"]` — не видны `process`, `node:test` (TS2591).
- `noUncheckedIndexedAccess`: `arr[0]` имеет тип `T | undefined` — это правда, проверяй, а не отключай флаг.
- Умолчание книги — TypeScript 7.x (компилятор на Go). Исключение: JS-проект, где типы идут из JSDoc, — 6.x, пока 7 отстаёт в языковом сервисе и выводе типов из JSDoc.
- Типы в рантайме не существуют: данные из сети и файлов проверять схемой.

## Готово, когда

- `node_modules/.bin/tsc --noEmit` — код 0;
- `npm test` — зелёный, тесты есть на каждую функцию с логикой;
- в tsconfig включён `strict` и флаги из «Коротко», ничего не ослаблено без строки в отступлениях;
- в README одна команда запуска, и она работает после `npm ci`.
