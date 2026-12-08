"""HTTP 处理器：只做解析、分派、序列化与状态码映射。"""
from __future__ import annotations

import json
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler

from alds.config import MAX_UPLOAD_BYTES
from alds.infra import paths
from alds.interface.http import errors
from alds.interface.http.routes import dispatch_get, dispatch_post
from alds.application.catalog import template_bytes
from alds.application.export_service import export_workbook

_STATIC_TYPES = {
    "/app.js": ("app", "application/javascript; charset=utf-8"),
    "/styles.css": ("styles", "text/css; charset=utf-8"),
}


class Handler(BaseHTTPRequestHandler):
    server_version = "BoxWorkbench/6.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))

    def _bytes(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _fail(self, exc, code=400):
        payload, code = errors.fail_payload(exc, code)
        self._json(payload, code)

    def _xlsx(self, name, blob):
        self._bytes(
            200, blob,
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            {"Content-Disposition":
             f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"})

    def _static(self, key, ctype):
        path = paths.APP_JS if key == "app" else paths.STYLES_CSS
        if not path.exists():
            raise FileNotFoundError(path.name)
        self._bytes(200, path.read_bytes(), ctype)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                self._bytes(200, paths.HTML.read_bytes(), "text/html; charset=utf-8")
            elif u.path in _STATIC_TYPES:
                key, ctype = _STATIC_TYPES[u.path]
                self._static(key, ctype)
            elif u.path == "/api/template":
                name, blob = template_bytes(q.get("kind", [""])[0])
                self._xlsx(name, blob)
            else:
                self._json({"ok": True, "data": dispatch_get(u.path, q)})
        except Exception as exc:
            self._fail(exc)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length > MAX_UPLOAD_BYTES * 4:
                raise ValueError("请求体过大")
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            if u.path == "/api/export":
                name, blob = export_workbook(body)
                self._xlsx(name, blob)
                return
            self._json({"ok": True, "data": dispatch_post(u.path, body)})
        except Exception as exc:
            self._fail(exc)


__all__ = ["Handler"]
