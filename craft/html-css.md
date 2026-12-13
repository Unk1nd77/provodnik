---
id: html-css
вид: основа
применяется: ext=.html,.htm,.css
покрывает:
проверено: 2026-12-13
статус: проверено в прогоне 2026-12-13 (веб-приложение TS/React/Tailwind) — docs/runs/craft/2026-12-13-B.md
источники: https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Accessibility/HTML https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/img https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/meta/name/viewport https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/CSS_layout/Responsive_Design https://developer.mozilla.org/en-US/docs/Web/CSS/Guides/Cascade/Specificity https://developer.mozilla.org/en-US/docs/Learn_web_development/Core/Structuring_content/Debugging_HTML https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html https://www.w3.org/WAI/WCAG22/Understanding/focus-visible.html https://www.w3.org/WAI/WCAG22/Understanding/reflow.html
проверки: ! grep -rInE "!important" --include=*.css --exclude=*.min.css --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist --exclude-dir=build --exclude-dir=vendor . || ! grep -rIniE "user-scalable *= *(no|0)|maximum-scale *= *1(\.0+)?([^.0-9]|$)" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . || ! grep -rhoIE "<(img|html)(\s[^>]*)?>" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . | grep -vE "alt\]?=|lang=" || ! grep -rlI "<html" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . | xargs -r grep -LiE "<!doctype html>" | grep -q .
---
# Основа: вёрстка на HTML и CSS

Относится и к шаблонам `vue`, `react`, и к `tailwind`. Доступность — WCAG 2.2 AA.

## Коротко

- Страница начинается с `<!doctype html>`, `<html lang="ru">`, `<meta charset="utf-8">`, `<meta name="viewport" content="width=device-width, initial-scale=1">`, осмысленный `<title>`.
- Семантика вместо `div`: `header`, `nav`, `main` (один), `footer`; один `h1`, уровни заголовков без пропусков. Действие — `<button>`, переход — `<a href>`.
- У каждого `img` есть `alt` (декоративное — `alt=""`), `width`/`height`; ниже первого экрана — `loading="lazy"`. У каждого поля — `<label>`.
- Всё работает с клавиатуры, фокус виден (`:focus-visible`), контраст текста ≥ 4.5:1 (крупного ≥ 3:1), цели нажатия ≥ 24×24 CSS px (или с отступом до соседних).
- CSS: mobile-first (`min-width`-запросы), токены в custom properties, раскладка — flex/grid, без `!important` и inline-стилей. Уважай `prefers-reduced-motion` и `prefers-color-scheme`.
- Готово, когда: валидатор HTML без ошибок, страница проходит клавиатурой, читается на 320 px и при увеличении 200 %.

## Устройство

```html
<body>
  <a class="skip-link" href="#main">К содержимому</a>
  <header>…<nav aria-label="Основное">…</nav></header>
  <main id="main"><h1>Заказы</h1>…</main>
  <footer>…</footer>
</body>
```

- Стили — внешние файлы: токены (`:root { --color-text: … }`) → база → раскладка → компоненты; порядок — `@layer`, не вес селекторов. Селекторы — плоские, по классам.
- Сначала один столбец, шире — `@media (min-width: 48rem)`. Компонент, зависящий от ширины своего места, — `container-type: inline-size` + `@container`.
- Размеры — `rem`, плавный текст — `clamp()`, отступы — `margin-inline`, `padding-block`.
- Тёмная тема: `prefers-color-scheme: dark` меняет токены, не правила. Анимации — под `prefers-reduced-motion: no-preference`.
- Формы: `<label for>` к полю, `autocomplete` у личных данных, ошибка — текстом у поля через `aria-describedby`.
- ARIA — только если нет родного элемента (`button`, `details`, `dialog`).

## Запрещено

- `div`/`span` с обработчиком клика вместо `button`/`a`; `<a>` без `href` как кнопка.
- Убирать обводку (`outline: none`) без замены через `:focus-visible`; `tabindex` больше 0.
- Запрет масштабирования (`user-scalable=no`, `maximum-scale=1`).
- `!important` (кроме перекрытия чужих inline-стилей, с комментарием), атрибут `style`, стили по id.
- Цвет — единственный носитель смысла; placeholder вместо label; ширина раскладки в px.

## Частые ошибки

- Уровень заголовка по размеру шрифта; ссылки «здесь», «подробнее».
- `loading="lazy"` у главной картинки первого экрана: ленивая загрузка — только для того, что вне экрана.
- Нет `width`/`height` у картинки — страница прыгает.
- Иконка-кнопка без имени: нужен текст или `aria-label`.
- Шаблон (Vite и др.) даёт `lang="en"`, `<title>app</title>` и ссылку на свою иконку — поменять; проверки видят только наличие `lang`.
- Проверки машиной смотрят `.html` и `.css`; в JSX и шаблонах компонентов (`alt`, `style=`, `label`) те же правила сверяет ревьюер и тесты по роли. В SPA валидатору давать отрисованную страницу, а не пустой `index.html`.

## Готово, когда

- HTML проходит валидатор W3C (`validator.w3.org`) без ошибок;
- страница проходится Tab/Shift+Tab/Enter/Space, фокус виден, ловушек нет;
- на 320 px и при увеличении 200 % ничего не обрезано, нет горизонтальной прокрутки;
- контраст проверен (DevTools, axe), автопроверки доступности чистые.
