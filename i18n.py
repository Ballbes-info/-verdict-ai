"""Английский интерфейс.

Шаблоны написаны по-русски, а готовая страница переводится по словарю translations_en.json.
Ключ — русская строка целиком; `#` заменяет любое число, `{}` — любой текст (имя, причина).
Чего в словаре нет, остаётся как есть, поэтому тексты игроков и моделей не меняются.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from flask import g

CYRILLIC = re.compile('[а-яё]', re.I)
# Строки из static/js/app.js: сам файл отдаётся без перевода
JS_KEYS = ('Готово', 'Не получилось', 'Новое достижение', 'Ещё раз через', 'Прислать ещё раз',
           'Отправляем…', 'Код отправлен ещё раз', 'Нет связи с сервером')

_SCRIPT = re.compile(r'(<script\b[^>]*>)(.*?)(</script>)', re.S)
_TEXT = re.compile(r'(?<=>)[^<>]+(?=<)')
_ATTR = re.compile(r'(?<=\s)(placeholder|title|aria-label|alt)="([^"]*)"')
_LITERAL = re.compile(r"'([^'\\\n]*)'")


@lru_cache(maxsize=None)
def _dictionary():
    data = json.loads((Path(__file__).parent / 'translations_en.json').read_text(encoding='utf-8'))
    exact = {k: v for k, v in data.items() if '{}' not in k}
    patterns = [(re.compile(re.escape(k).replace(r'\{\}', '(.+)') + r'\Z', re.S), v)
                for k, v in data.items() if '{}' in k]
    return exact, patterns


def translate(text):
    """Переводит одну строку, сохраняя пробелы по краям."""
    if not CYRILLIC.search(text):
        return text
    exact, patterns = _dictionary()
    core = ' '.join(text.split())
    numbers = re.findall(r'\d+', core)
    result = exact.get(core)
    if result is None:
        result = exact.get(re.sub(r'\d+', '#', core))
        if result is not None:
            for number in numbers:
                result = result.replace('#', number, 1)
    if result is None:
        for pattern, target in patterns:
            match = pattern.match(core)
            if match:
                result = target.replace('{}', translate(match[1]))
                break
    if result is None:
        return text
    start, end = re.match(r'\s*', text)[0], re.search(r'\s*\Z', text)[0]
    return start + result + end


def _html(html):
    html = _TEXT.sub(lambda m: translate(m[0]), html)
    return _ATTR.sub(lambda m: f'{m[1]}="{translate(m[2])}"', html)


def translate_page(page):
    parts, last = [], 0
    for m in _SCRIPT.finditer(page):
        parts += [_html(page[last:m.start()]), m[1],
                  # Апостроф внутри перевода не должен закрыть строку в JS
                  _LITERAL.sub(lambda s: "'" + translate(s[1]).replace("'", "\\'") + "'"
                               if CYRILLIC.search(s[1]) else s[0], m[2]), m[3]]
        last = m.end()
    return ''.join(parts) + _html(page[last:])


def js_text():
    return {key: translate(key) for key in JS_KEYS}


def translate_response(response):
    if g.get('lang') != 'en' or response.direct_passthrough:
        return response
    if response.mimetype == 'text/html':
        response.set_data(translate_page(response.get_data(as_text=True)))
    elif response.is_json:
        data = response.get_json()
        if isinstance(data, dict) and (data.get('error') or data.get('achievements')):
            if data.get('error'):
                data['error'] = translate(data['error'])
            if data.get('achievements'):
                data['achievements'] = [translate(name) for name in data['achievements']]
            response.set_data(json.dumps(data))
    return response
