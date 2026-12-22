# Картинки зала

Все фоны сайта (`static/img`) сняты с одной 3D-сцены и обработаны под живопись.

1. `python design/scene/serve.py` и открыть http://localhost:5057/scene/render.html
2. В консоли браузера: `go(32)` снимет все кадры, `go(32, ['judge'])` только один. Они попадут в `design/scene/raw`.
3. `python design/scene/paint.py` сделает из них `static/img/*.webp`.

Ракурсы и свет описаны в `SHOTS` внутри `render.html`. Фактуры дерева и латуни рисует `design/scene/buttons.py`,
а медали, раму портрета и таблички кнопок — `design/scene/medals.py`.

`overview.html` показывает прототип всех страниц сразу, `site.html` открывает его целиком.
