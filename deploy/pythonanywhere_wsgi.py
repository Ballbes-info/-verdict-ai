"""Точка входа для PythonAnywhere. Скрипт pythonanywhere.sh сам копирует этот файл
в /var/www и подставляет путь к проекту вместо __PROJECT__."""
import os
import sys

PROJECT = '__PROJECT__'
os.chdir(PROJECT)   # сайт читает topics.json и другие файлы относительно своей папки
sys.path.insert(0, PROJECT)

from main import app  # noqa: E402


def application(environ, start_response):
    # В настройках включён Force HTTPS, поэтому снаружи сайт всегда на https.
    # Без этого вход через Google получил бы адрес возврата с http
    environ.setdefault('HTTP_X_FORWARDED_PROTO', 'https')
    return app(environ, start_response)
