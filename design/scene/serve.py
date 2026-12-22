"""Локальный сервер для рендера: отдаёт design/ и сохраняет готовые кадры в scene/raw."""
import re
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'scene' / 'raw'


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_POST(self):
        match = re.fullmatch(r'/save/([a-z]+\.png)', self.path)
        if not match:
            self.send_error(404)
            return
        RAW.mkdir(exist_ok=True)
        (RAW / match[1]).write_bytes(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(204)
        self.end_headers()


ThreadingHTTPServer(('127.0.0.1', 5057), Handler).serve_forever()
