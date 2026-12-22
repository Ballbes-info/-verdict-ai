"""Файл запуска для PythonAnywhere открывает сайт."""
import runpy
from pathlib import Path

from werkzeug.test import Client

ROOT = Path(__file__).parent.parent


def test_pythonanywhere_entry_point(tmp_path):
    text = (ROOT / 'deploy/pythonanywhere_wsgi.py').read_text(encoding='utf-8')
    entry = tmp_path / 'wsgi.py'
    entry.write_text(text.replace('__PROJECT__', ROOT.as_posix()), encoding='utf-8')
    site = Client(runpy.run_path(str(entry))['application'])
    for page in ('/healthz', '/', '/demo', '/login'):
        assert site.get(page).status_code == 200
