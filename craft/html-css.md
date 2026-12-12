---
id: html-css
вид: основа
применяется: ext=.html,.htm,.css
покрывает:
проверено: 2026-12-12
статус: черновик — в прогоне не проверено
источники: https://raw.githubusercontent.com/mdn/content/main/files/en-us/learn_web_development/core/accessibility/html/index.md https://raw.githubusercontent.com/mdn/content/main/files/en-us/web/html/reference/elements/img/index.md https://raw.githubusercontent.com/mdn/content/main/files/en-us/learn_web_development/core/css_layout/responsive_design/index.md https://raw.githubusercontent.com/mdn/content/main/files/en-us/web/css/guides/cascade/specificity/index.md https://raw.githubusercontent.com/w3c/wcag/main/understanding/20/contrast-minimum.html https://raw.githubusercontent.com/github/awesome-copilot/main/instructions/a11y.instructions.md
проверки: ! grep -rInE "!important" --include=*.css --exclude=*.min.css --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist --exclude-dir=build --exclude-dir=vendor . || ! grep -rIniE "user-scalable *= *(no|0)|maximum-scale *= *1(\.0+)?([^.0-9]|$)" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . || ! grep -rhoIE "<(img|html)(\s[^>]*)?>" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . | grep -vE "alt\]?=|lang=" || ! grep -rlI "<html" --include=*.html --include=*.htm --exclude-dir=node_modules --exclude-dir=.git --exclude-dir=dist . | xargs -r grep -LiE "<!doctype html>" | grep -q .
---
# Основа: вёрстка на HTML и CSS

Относится и к шаблонам `vue`, `react`, и к `tailwind`. Доступность — WCAG 2.2 AA.

## Коротко

- Страница начинается с `<!doctype html>`, `<html lang="ru">`, `<meta charset="utf-8">`, `<meta name="viewport" content="width=device-width, initial-scale=1">`, осмысленный `<title>`.
- Семантика вместо `div`: `header`, `nav`, `main` (один), `footer`; один `h1`, уровни заголовков без пропусков. Действие — `<button>`, переход — `<a href>`.
- У каждого `img` есть `alt` (декоративное — `alt=""`), `width`/`height`; ниже первого экрана — `loading="lazy"`. У каждого поля — `<label>`.
- Всё работает с клавиатуры, фокус виден (`:focus-visible`), контраст текста ≥ 4.5:1 (крупного ≥ 3:1), цели нажатия ≥ 24×24 px.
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

- Стили — внешние файлы: токены (`:root { --color-text: …; --space-2: … }`) → базовые элементы → раскладка → компоненты; порядок слоёв — `@layer`, не вес селекторов. Селекторы — плоские, по классам.
- Сначала узкий экран в один столбец, шире — `@media (min-width: 48rem)`. Компонент, зависящий от ширины своего места, — container queries (`container-type: inline-size` + `@container`).
- Размеры — `rem`, плавный текст — `clamp(1rem, 0.9rem + 0.5vw, 1.25rem)`, отступы — логические свойства (`margin-inline`, `padding-block`).
- Тёмная тема: `@media (prefers-color-scheme: dark)` меняет токены, не правила. Анимации — только под `@media (prefers-reduced-motion: no-preference)`.
- Формы: `<label for>` к каждому полю, `autocomplete` у личных данных, ошибки — текстом рядом с полем и связаны `aria-describedby`.
- ARIA — только когда нет родного элемента (`button`, `details`, `dialog`).

## Запрещено

- `div`/`span` с обработчиком клика вместо `button`/`a`; `<a>` без `href` как кнопка.
- Убирать обводку (`outline: none`) без замены через `:focus-visible`; `tabindex` больше 0.
- Запрет масштабирования (`user-scalable=no`, `maximum-scale=1`).
- `!important` (кроме перекрытия чужих inline-стилей — с комментарием), атрибут `style` в разметке, стили по id.
- Цвет как единственный носитель смысла; placeholder вместо label; фиксированная ширина раскладки в px.

## Частые ошибки

- Уровень заголовка выбран по размеру шрифта; ссылки «здесь», «подробнее» без смысла.
- `loading="lazy"` у главной картинки первого экрана — она грузится позже.
- Нет `width`/`height` у картинки — страница прыгает при загрузке.
- Иконка-кнопка без доступного имени: нужен текст или `aria-label`.

## Готово, когда

- HTML проходит валидатор (Nu HTML Checker, `validator.w3.org/nu`) без ошибок;
- вся страница проходится Tab/Shift+Tab/Enter/Space, фокус всегда виден, ловушек нет;
- на ширине 320 px и при увеличении 200 % ничего не обрезано и нет горизонтальной прокрутки;
- контраст проверен инструментом (DevTools, axe), автоматические проверки доступности без нарушений.
