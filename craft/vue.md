---
id: vue
вид: основа
применяется: ext=.vue; deps=npm:vue,npm:nuxt
покрывает: npm:vue, npm:vue-router, npm:pinia, npm:vite, npm:@vitejs/plugin-vue, npm:vue-tsc, npm:eslint-plugin-vue, npm:vitest, npm:@vue/test-utils
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/vuejs/docs/main/src/guide/quick-start.md https://raw.githubusercontent.com/vuejs/docs/main/src/guide/typescript/composition-api.md https://raw.githubusercontent.com/vuejs/docs/main/src/style-guide/rules-essential.md https://raw.githubusercontent.com/vuejs/docs/main/src/guide/best-practices/security.md https://raw.githubusercontent.com/vuejs/docs/main/src/guide/scaling-up/state-management.md https://raw.githubusercontent.com/vuejs/docs/main/src/guide/scaling-up/testing.md https://raw.githubusercontent.com/vuejs/pinia/v3/packages/docs/core-concepts/index.md https://raw.githubusercontent.com/vuejs/create-vue/main/template/config/typescript/package.json
проверки: ! grep -rInE "v-for=[^>]*v-if=|v-if=[^>]*v-for=" --include=*.vue --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . || ! grep -rInE "<script( setup)?>" --include=*.vue --exclude-dir=node_modules --exclude-dir=.git . || npm run --if-present type-check || npm run --if-present test:unit -- --run
---
# Основа: интерфейс на Vue 3

Язык — `typescript`, разметка — `html-css`, утилиты — `tailwind`.

## Коротко

- Старт — `npm create vue@latest` (create-vue, Vite): TypeScript, Router, Pinia, Vitest, ESLint — да. Нужен SSR — Nuxt, иначе чистый Vite.
- Каждый компонент — SFC с `<script setup lang="ts">` и Composition API. Options API и `<script>` без `lang="ts"` — нет.
- Входы и выходы типизированы: `defineProps<Props>()`, `defineEmits<{ change: [id: number] }>()`. Умолчания — деструктуризацией (`const { size = 'md' } = defineProps<Props>()`, Vue 3.5+).
- Состояние: `ref`/`reactive`; производное — `computed` (без побочных эффектов), а не `watch` с присваиванием. Общее для многих компонентов — стор Pinia.
- Шаблон: `v-for` всегда с `:key="item.id"`; `v-if` и `v-for` на одном элементе — никогда; `v-html` — только для доверенного содержимого.
- Готово, когда: `vue-tsc` и `eslint` (eslint-plugin-vue) без ошибок, тесты Vitest + Vue Test Utils зелёные, `npm run build` собирается.

## Устройство

```
src/
  main.ts                # createApp(App).use(createPinia()).use(router)
  App.vue
  router/index.ts
  stores/<сущность>.ts   # defineStore('cart', () => {...})
  composables/use<Что>.ts
  components/<ИмяИзДвухСлов>.vue
  views/<Страница>View.vue
  components/__tests__/<Имя>.spec.ts
```

- Имена компонентов — из двух и более слов, PascalCase (`TodoItem`, не `Item`).
- Компонент показывает, композабл (`useX`) считает и ходит в сеть. Сеть — не в шаблоне и не в `computed`.
- Данные вниз — пропсами, события вверх — `emit`. Пропсы не менять; двустороннее — `defineModel()`.
- Стили — `<style scoped>` или утилиты; глобальные — один файл в `main.ts`.
- Pinia: стор в стиле setup (`ref` — состояние, `computed` — геттеры, функции — действия). Vuex — только в старых проектах.
- Тест: `mount(Comp, { props })` из `@vue/test-utils`, проверять видимое (текст, `emitted()`), не внутренности.
- Типы — `vue-tsc` (скрипт `type-check`; `tsc` не видит `.vue`). В Nuxt — `npx nuxi typecheck`.
- Nuxt: страницы в `pages/`, данные — `useFetch`/`useAsyncData`, секреты — `runtimeConfig` (не `public`). Компоненты — по этой записи.

## Запрещено

- `v-if` вместе с `v-for` на одном элементе: фильтр — в `computed` (`activeUsers`), скрытие списка — на обёртке или `<template v-for>`.
- `v-for` без `:key` или с `:key="index"` у списка, который меняется.
- `v-html`, `innerHTML` и шаблоны из пользовательских данных (XSS). URL в `:href` и `:style` от пользователя — только проверенные сервером.
- Побочные эффекты в `computed` (запросы, изменение другого состояния, DOM); изменение значения `computed`.
- Менять пропсы в дочернем компоненте; `document.querySelector` вместо `useTemplateRef()`.
- Общее состояние в переменных модуля вместо Pinia; миксины.
- Секреты в коде клиента: всё из `import.meta.env.VITE_*` видно в браузере.

## Частые ошибки

- Деструктуризация `reactive()` или стора без `storeToRefs()` — значения перестают обновляться.
- `ref` в скрипте без `.value` (в шаблоне не нужен).
- Умолчание-массив/объект через `withDefaults` без функции — одна копия на все экземпляры.
- Нет состояний «загрузка / ошибка / пусто» у данных из сети.

## Готово, когда

- `npm run type-check` (vue-tsc) и `npx eslint .` — без ошибок;
- `npx vitest run` зелёный, на каждый компонент с логикой есть тест через Vue Test Utils;
- `npm run build` собирается, в консоли нет предупреждений Vue.
