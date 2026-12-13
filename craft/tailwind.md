---
id: tailwind
вид: основа
применяется: files=tailwind.config.js,tailwind.config.ts,tailwind.config.cjs,tailwind.config.mjs; deps=npm:tailwindcss,npm:@tailwindcss/vite,npm:@tailwindcss/postcss,npm:@tailwindcss/cli; code=@import ["']tailwindcss["']
покрывает: npm:tailwindcss, npm:@tailwindcss/vite, npm:@tailwindcss/postcss, npm:@tailwindcss/cli, npm:prettier-plugin-tailwindcss
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (веб-приложение TS/React/Tailwind) — docs/runs/craft/2026-12-13-B.md
источники: https://tailwindcss.com/docs/upgrade-guide https://tailwindcss.com/docs/detecting-classes-in-source-files https://tailwindcss.com/docs/theme https://tailwindcss.com/docs/styling-with-utility-classes https://tailwindcss.com/docs/dark-mode https://tailwindcss.com/docs/functions-and-directives https://tailwindcss.com/docs/compatibility https://raw.githubusercontent.com/tailwindlabs/prettier-plugin-tailwindcss/main/README.md
проверки: ! grep -rInE "^\s*@tailwind\s+(base|components|utilities)" --include=*.css --include=*.vue --include=*.svelte --exclude-dir=node_modules --exclude-dir=.git . || ! grep -rInE "[\"'\` ](bg|text|border|ring|fill|stroke|from|via|to|shadow|outline|decoration)-\\$\{" --include=*.js --include=*.jsx --include=*.ts --include=*.tsx --include=*.vue --include=*.svelte --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . || test -z "$(ls tailwind.config.* 2>/dev/null)" -o -n "$(grep -rlE '^\s*@config ' --include=*.css --exclude-dir=node_modules . 2>/dev/null)"
---
# Основа: стили на Tailwind CSS v4

Разметка и доступность — по `html-css`, Tailwind их не отменяет.

## Коротко

- Только v4 с настройкой в CSS: в главном файле стилей `@import "tailwindcss";`, токены — в `@theme { --color-brand-500: …; }`. `tailwind.config.js` не создавай (v4 его сам не читает; старый — только явно через `@config`).
- Подключение: в Vite — плагин `@tailwindcss/vite`; иначе — `@tailwindcss/postcss` или `@tailwindcss/cli`. `autoprefixer` и `postcss-import` не нужны.
- Имена классов — целиком в коде (`text-red-600`), никогда не собирай из кусков (`text-${color}-600`): сканер их не найдёт. Варианты — словарём `{ red: 'bg-red-600 hover:bg-red-500' }`.
- Повторяющийся набор классов — в компонент или частичный шаблон, а не в `@apply` везде. Порядок классов — `prettier-plugin-tailwindcss`.
- Адаптивность mobile-first: без префикса — узкий экран, `md:`/`lg:` — шире. Тёмная тема — `dark:` (по умолчанию следует системе).
- Готово, когда: сборка чистая, нет `@tailwind`-директив и классов из кусков, `prettier --check` проходит.

## Устройство

```css
/* src/styles.css — единственная точка входа */
@import "tailwindcss";
@theme {
  --color-brand-500: oklch(0.62 0.19 260);
  --font-sans: "Inter", system-ui, sans-serif;
}
@custom-variant dark (&:where(.dark, .dark *)); /* если нужен переключатель */
```

```ts
// vite.config.ts
import tailwindcss from '@tailwindcss/vite'
export default defineConfig({ plugins: [vue(), tailwindcss()] })
```

- `@theme` — токены, из которых рождаются утилиты (`--color-*` → `bg-brand-500`); переменные без утилит — в `:root`. В JS — `var(--color-brand-500)`, `resolveConfig` нет.
- Своя утилита — `@utility`, не `@layer utilities`; свой вариант — `@custom-variant`.
- `@apply` в `<style>` компонента Vue/Svelte или CSS-модуле — только после `@reference "../styles.css";`.
- Сканер пропускает `.gitignore` и `node_modules`; библиотека — `@source "../node_modules/<lib>"`, принудительно — `@source inline("…")`.
- Установка в Vite: `npm i -D tailwindcss @tailwindcss/vite prettier prettier-plugin-tailwindcss`.
- Prettier: `"plugins": ["prettier-plugin-tailwindcss"]` и `"tailwindStylesheet": "./src/styles.css"` (для v4 обязательно). В `.prettierignore` — `route/` (`craft.json` не в стиле Prettier, `--check .` на нём падает) и `dist/`.
- Вид компонента меняют пропсами (`variant`, `size`), не чужими классами снаружи.

## Запрещено

- `@tailwind base; @tailwind components; @tailwind utilities;` — это v3; в v4 одна строка `@import`.
- Новый `tailwind.config.js` и `content: [...]`; `safelist` (в v4 нет — `@source inline()`).
- Собирать имена классов из строк и пропсов; конфликтующие классы на одном элементе (`p-2 p-4`).
- Файлы `.btn`, `.card` на `@apply` вместо компонентов.
- `!`-модификатор против своих же классов; `[13px]` там, где есть токен.
- Убирать фокус (`outline-hidden`, `focus:outline-none`) без видимой замены `focus-visible:ring-…`.

## Частые ошибки

- Классы v3 в v4: `shadow-sm`→`shadow-xs`, `shadow`→`shadow-sm`, `rounded`→`rounded-sm`, `outline-none`→`outline-hidden`, `ring`→`ring-3` (кольцо по умолчанию теперь 1 px). Перенос — `npx @tailwindcss/upgrade`.
- Переменная в произвольном значении: в v4 `bg-(--brand-color)`, не `bg-[--brand-color]`.
- v4 требует Safari 16.4+, Chrome 111+, Firefox 128+; нужны старее — решение на карточку (v3.4).

## Готово, когда

- `npm run build` проходит, все использованные классы есть в CSS;
- `npx prettier --check .` чисто (классы отсортированы плагином);
- выполнено «Готово» из `html-css`: контраст, видимый фокус, тёмная тема, 320 px.
