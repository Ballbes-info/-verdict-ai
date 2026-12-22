"""Защита сайта: ограничение частоты, проверка источника форм, заголовки, страницы ошибок."""
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from urllib.parse import urlsplit

from flask import g, render_template, request
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

# адрес: (сколько запросов, за сколько секунд). Считается по игроку, а у гостя по IP
LIMITS = {
    # Целый класс может сидеть за одним IP, поэтому тут с запасом. Подбор одного пароля ловит login()
    'login': (60, 300),
    'register': (90, 600),
    'reset_password': (60, 600),
    'quick_game': (20, 60),
    'process_step': (60, 60),
    'speak': (20, 60),
    'intervene': (20, 60),
    'select_topic': (10, 60),
    'pages.save_scenario': (20, 60),
    'pages.appeal': (5, 600),
}

# Скрипты страниц лежат прямо в шаблонах, поэтому без unsafe-inline не обойтись.
# Остальное закрыто: чужие скрипты, рамки и отправка форм на сторону
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; "
       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self' data: blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'self'; "
       "form-action 'self' https://accounts.google.com")

ERRORS = {
    404: ('Такого зала нет', 'Страницу перенесли, или в адресе опечатка.'),
    413: ('Слишком большой файл', 'Фото должно быть не больше 5 МБ.'),
    429: ('Не так быстро', 'Слишком много попыток подряд. Подождите несколько минут.'),
    403: ('Запрос отклонён', 'Он пришёл с другого сайта. Откройте страницу заново.'),
    500: ('В суде погас свет', 'Ошибка на нашей стороне. Попробуйте ещё раз через минуту.'),
}

_hits = defaultdict(deque)
_lock = threading.Lock()


def too_often(key, limit, period):
    """Скользящее окно в памяти. Сайт работает одним процессом, поэтому общая база не нужна."""
    now = time.monotonic()
    with _lock:
        if len(_hits) > 10000:
            for old in [k for k, times in _hits.items() if not times or now - times[-1] > 86400]:
                del _hits[old]
        times = _hits[key]
        while times and now - times[0] > period:
            times.popleft()
        if len(times) >= limit:
            return True
        times.append(now)
        return False


_busy = set()


@contextmanager
def only_one(key):
    """Одно дело за раз. Отдаёт False, если такое же уже выполняется: иначе десяток
    одновременных запросов вызвал бы модель десять раз и съел общий лимит."""
    with _lock:
        free = key not in _busy
        if free:
            _busy.add(key)
    try:
        yield free
    finally:
        if free:
            with _lock:
                _busy.discard(key)


def wants_json():
    """Запросы из скриптов ждут JSON, переходы и формы — страницу."""
    return request.is_json or request.headers.get('Sec-Fetch-Mode') in ('cors', 'same-origin')


def refuse(code):
    title, text = ERRORS.get(code, ERRORS[500])
    if wants_json():
        return {'error': f'{title}. {text}'}, code
    return render_template('error.html', title=title, text=text), code


def protect():
    if request.method != 'POST':
        return None
    # Браузер сам пишет, с какого сайта отправлена форма, подделать это нельзя
    origin = request.headers.get('Origin')
    if origin and urlsplit(origin).netloc != request.host:
        return refuse(403)
    if request.endpoint in LIMITS:
        who = g.user.id if g.get('user') else request.remote_addr
        if too_often((request.endpoint, who), *LIMITS[request.endpoint]):
            return refuse(429)
    return None


def headers(response):
    response.headers.setdefault('Content-Security-Policy', CSP)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    if request.is_secure:
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000')
    # Личные страницы не должны оставаться в кэше общего компьютера
    if request.endpoint != 'static' and g.get('user'):
        response.headers.setdefault('Cache-Control', 'no-store')
    return response


def on_error(error):
    code = error.code if isinstance(error, HTTPException) else 500
    if code is not None and code < 400:
        return error
    return refuse(code)


def init(app):
    # За прокси хостинга настоящий адрес игрока и https приходят в заголовках
    if os.getenv('BEHIND_PROXY') == '1':
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
        app.config['SESSION_COOKIE_SECURE'] = True
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.before_request(protect)
    app.after_request(headers)
    app.register_error_handler(HTTPException, on_error)
    app.register_error_handler(500, on_error)
