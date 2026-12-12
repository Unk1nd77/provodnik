---
id: react
вид: основа
применяется: ext=.jsx,.tsx; deps=npm:react,npm:react-dom; code=from ['"]react['"]
покрывает: npm:react, npm:react-dom, npm:eslint-plugin-react-hooks, npm:babel-plugin-react-compiler, npm:@testing-library/react, npm:@testing-library/user-event
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://github.com/reactjs/react.dev/blob/main/src/content/learn/creating-a-react-app.md https://github.com/reactjs/react.dev/blob/main/src/content/learn/you-might-not-need-an-effect.md https://github.com/reactjs/react.dev/blob/main/src/content/learn/react-compiler/introduction.md https://github.com/reactjs/react.dev/blob/main/src/content/reference/eslint-plugin-react-hooks/index.md https://github.com/vercel-labs/agent-skills/blob/main/skills/react-best-practices/SKILL.md
проверки: npx --no-install eslint . || grep -qE "eslint-plugin-react-hooks|eslint-config-next" package.json || ! grep -rInE "key=\{(index|idx|i|Math\.random\(\))\}" --include=*.jsx --include=*.tsx --include=*.js --include=*.ts --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist --exclude-dir=.next .
---
# Основа: интерфейс на React

React 19.3, по исходникам react.dev. Язык — `typescript`, Next.js — `nextjs`.

## Коротко

- Новый проект — через фреймворк (react.dev: Next.js → `nextjs`, React Router v7, Expo). Без сервера и маршрутов — Vite: `npm create vite@latest app -- --template react-ts`. Не Create React App.
- Только функции и хуки. Хуки — на верхнем уровне, не в условиях и циклах. Рендер чистый: без побочных эффектов и мутаций.
- Производное не хранить в state — считать при рендере. Эффект — только синхронизация с внешней системой; реакция на действие — в обработчике.
- Ключ списка — стабильный id из данных, не индекс и не `Math.random()`.
- Мемоизацию делает React Compiler (стабилен); `useMemo`/`useCallback`/`memo` руками — только точечно.
- Формы — `<form action>` + `useActionState`; семантичный HTML, у поля — `<label>`.
- Готово, когда: `eslint` с `eslint-plugin-react-hooks` чисто, тесты Testing Library (по роли) зелёные.

## Устройство

```
src/main.tsx              # createRoot(...).render(<App />), больше ничего
src/components/           # переиспользуемое
src/features/<раздел>/    # компоненты, хуки, тесты раздела рядом
src/hooks/useX.ts         # свой хук: имя с use
eslint.config.js          # reactHooks.configs.flat.recommended
```

- Не объявлять компонент внутри компонента.
- State — как можно ниже; поднимать к общему родителю, только когда он нужен двоим. Context — для редко меняющегося (тема, пользователь), не вместо всех пропсов.
- Сбросить state при смене сущности — `key={userId}` на компоненте, не эффект.
- Данные: во фреймворке — его средствами; в Vite — библиотекой запросов (карточка решения) или эффектом с отменой (`ignore`/`AbortController` в cleanup).
- Компилятор: Vite — `babel-plugin-react-compiler`, Next — `reactCompiler: true`. Работает при соблюдении правил React.
- ESLint: `eslint-plugin-react-hooks`, `configs.flat.recommended` — хуки, `exhaustive-deps`, `purity`, `refs`, `set-state-in-effect`, `static-components`.
- Формы: `const [state, formAction, isPending] = useActionState(fn, initial)`; кнопка блокируется по `isPending`; проверка ввода — ещё и на сервере.
- Тесты: Vitest + `@testing-library/react` + `user-event`. Запросы: `getByRole('button', { name: 'Сохранить' })`, затем `getByLabelText`, `getByText`; `getByTestId` — последнее средство.

## Запрещено

- Классовые компоненты в новом коде (кроме границы ошибок).
- Копия пропса в state + эффект синхронизации; цепочки эффектов, ставящих state друг другу.
- `setState` синхронно в эффекте или в рендере; `ref.current` в рендере.
- Мутация state/пропсов (`push`, `obj.x =`) — только новые объекты (`[...a, x]`, `toSorted()`).
- Глушить `exhaustive-deps` комментарием — переделать эффект.
- `dangerouslySetInnerHTML` с данными пользователя; `div` с `onClick` вместо `<button>`; картинка без `alt`.

## Частые ошибки

- Эффект «пересчитать при изменении» — это выражение в рендере.
- Запрос в эффекте без отмены — старый ответ перетирает новый.
- Объект или функция из рендера в зависимостях эффекта — эффект срабатывает каждый раз.
- `{count && <X/>}` при `0` выводит `0` — `count > 0 && …`.

## Готово, когда

- `npx eslint .` чисто, `eslint-plugin-react-hooks` подключён (напрямую или через `eslint-config-next`);
- нет ключей-индексов и `Math.random()` в `key` (проверка машиной);
- у компонентов с логикой есть тесты Testing Library по роли и подписи;
- работа с клавиатуры, подписи у полей, `alt` у картинок.
