---
id: react
вид: основа
применяется: ext=.jsx,.tsx; deps=npm:react,npm:react-dom; code=from ['"]react['"]
покрывает: npm:react, npm:react-dom, npm:eslint-plugin-react-hooks, npm:babel-plugin-react-compiler, npm:@testing-library/react, npm:@testing-library/user-event
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (веб-приложение TS/React/Tailwind) — docs/runs/craft/2026-12-13-B.md
источники: https://react.dev/learn/creating-a-react-app https://react.dev/learn/build-a-react-app-from-scratch https://react.dev/learn/you-might-not-need-an-effect https://react.dev/learn/rendering-lists https://react.dev/learn/react-compiler/introduction https://react.dev/learn/react-compiler/installation https://react.dev/reference/eslint-plugin-react-hooks https://react.dev/reference/react/useActionState https://react.dev/blog/2025/02/14/sunsetting-create-react-app
проверки: npx --no-install eslint . || grep -qE "eslint-plugin-react-hooks|eslint-config-next" package.json
---
# Основа: интерфейс на React

Сверено с react.dev (React 19.3). Язык — `typescript`, Next.js — `nextjs`.

## Коротко

- Новый проект — через фреймворк (react.dev: Next.js → `nextjs`, React Router v7, Expo). Без сервера и маршрутов — Vite: `npm create vite@latest app -- --template react-ts`. Не Create React App. Шаблон ставит oxlint — заменить на ESLint (ниже).
- Только функции и хуки. Хуки — на верхнем уровне, не в условиях и циклах. Рендер чистый: без побочных эффектов и мутаций.
- Производное не хранить в state — считать при рендере. Эффект — только синхронизация с внешней системой; реакция на действие — в обработчике.
- Ключ списка — устойчивый id из данных, не индекс (кроме неизменяемых списков) и не `Math.random()`.
- Мемоизацию делает React Compiler (стабилен); `useMemo`/`useCallback`/`memo` руками — только точечно.
- Формы — `<form action>` + `useActionState`; семантичный HTML, у поля — `<label>`.
- Готово, когда: `eslint` с `eslint-plugin-react-hooks` чисто, тесты Testing Library (по роли) зелёные.

## Устройство

```
src/main.tsx              # только createRoot(...).render(<App />)
src/components/           # переиспользуемое
src/features/<раздел>/    # компоненты, хуки, тесты раздела рядом
src/hooks/useX.ts         # свой хук: имя с use
eslint.config.js          # см. ниже
```

```js
// npm rm oxlint && rm .oxlintrc.json
// npm i -D eslint @eslint/js typescript-eslint eslint-plugin-react-hooks
export default defineConfig([globalIgnores(['dist']), js.configs.recommended,
  tseslint.configs.recommended, reactHooks.configs.flat.recommended])
```

- Не объявлять компонент внутри компонента.
- State — как можно ниже; поднимать, только когда он нужен двоим. Context — для редко меняющегося (тема, пользователь).
- Сбросить state при смене сущности — `key={userId}` на компоненте, не эффект.
- Данные: во фреймворке — его средствами; в Vite — библиотекой запросов или эффектом с отменой (`AbortController` или `ignore` в cleanup). «Загрузка» — начальное значение state, не `setState` в начале эффекта (`set-state-in-effect`).
- Компилятор: `babel-plugin-react-compiler`; Vite (`@vitejs/plugin-react` ≥6) — `reactCompilerPreset()` через `@rolldown/plugin-babel` (и `@babel/core`), Next — `reactCompiler: true`. Нарушения правил React компилятор пропускает — линт их покажет.
- ESLint: TSX без `typescript-eslint` не разбирается, а он требует TypeScript 6 (см. `typescript`). `eslint-plugin-react-hooks`, `configs.flat.recommended` — `rules-of-hooks`, `exhaustive-deps` и правила компилятора (`purity`, `refs`, `set-state-in-effect`, `static-components`, `immutability`).
- Формы: `const [state, formAction, isPending] = useActionState(fn, initial)`; кнопка блокируется по `isPending`; проверка ввода — ещё и на сервере.
- Тесты: Vitest + `jsdom` + `@testing-library/react` + `user-event`; в `vite.config.ts` — `/// <reference types="vitest/config" />` и `test: { environment: 'jsdom', setupFiles }`; без `globals: true` в setup-файле `afterEach(cleanup)`, иначе DOM копится между тестами. Запросы `getByRole(..., { name })`, `getByLabelText`; `getByTestId` — последнее средство.

## Запрещено

- Классовые компоненты в новом коде (кроме границы ошибок).
- Копия пропса в state + эффект синхронизации; цепочки эффектов, ставящих state друг другу.
- `setState` синхронно в эффекте или в рендере; `ref.current` в рендере.
- Мутация state/пропсов (`push`, `obj.x =`) — только новые объекты (`[...a, x]`).
- Глушить `exhaustive-deps` комментарием — переделать эффект.
- `dangerouslySetInnerHTML` с данными пользователя; `div` с `onClick` вместо `<button>`; картинка без `alt`.

## Частые ошибки

- Эффект «пересчитать при изменении» — это выражение в рендере.
- Запрос в эффекте без отмены — старый ответ перетирает новый.
- Объект или функция из рендера в зависимостях — эффект срабатывает каждый раз.
- `{count && <X/>}` при `0` выводит `0` — `count > 0 && …`.
- `<form action>` очищает поля после action, даже при ошибке проверки — верни введённое в state и отдай в `defaultValue`.

## Готово, когда

- `npx eslint .` чисто, `eslint-plugin-react-hooks` подключён (напрямую или через `eslint-config-next`) — проверки машиной;
- ключи списков — id из данных (ключ-индекс и `div` с `onClick` линт не ловит — смотрит ревьюер);
- у компонентов с логикой есть тесты Testing Library по роли и подписи;
- работа с клавиатуры, подписи у полей, `alt` у картинок.
