"""Servidor local de la interfaz (Fase 7): sirve la web y conecta el navegador con el bucle de voz.

    GET  /                -> ui/web (HTML, CSS, JS)
    GET  /api/events      -> flujo SSE (text/event-stream) con los eventos de ui.events
    GET  /api/status      -> último estado conocido
    POST /api/say   <- {"text": "..."}   escribir a JARVIS como si le hablaras
    POST /api/mic   <- {"on": true}      activar / silenciar el micrófono
    POST /api/stop  <- {}                callar a JARVIS
    GET  /api/media/<archivo>            audio/video de la carpeta video/ (rutina "iniciamos"), con Range
    GET  /api/settings                   ajustes actuales + límites (Fase 8)
    POST /api/settings <- {"changes": {"tts.speed": 1.2}} | {"reset": true}   cambiar ajustes en vivo

Solo stdlib (sin FastAPI ni websockets). Solo escucha en 127.0.0.1. Mismas defensas que UniGym: los POST
exigen la cabecera X-Jarvis, Content-Type application/json y un Host de localhost (CSRF / DNS rebinding).
"""
import json
import mimetypes
import queue
import re
import threading
from urllib.parse import unquote
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .events import EventBus

WEB_DIR = Path(__file__).resolve().parent / "web"
MAX_BODY = 16 * 1024
MAX_TEXT = 2000
PING_S = 15.0
_HOST_OK = re.compile(r"^(localhost|127\.0\.0\.1)(:\d+)?$", re.I)


class Controller:
    """Lo que la web puede pedir. El lanzador (jarvis_ui.py) lo implementa; aquí, la versión que no hace nada."""

    def say(self, text: str) -> None: ...
    def set_mic(self, on: bool) -> None: ...
    def stop(self) -> None: ...
    def media_path(self, name: str): return None      # Path de un archivo de media permitido, o None
    def get_settings(self) -> dict: return {}
    def change_settings(self, changes: dict) -> dict: return {}
    def reset_settings(self) -> dict: return {}


class Handler(SimpleHTTPRequestHandler):
    # Windows a veces registra .js como text/plain y el navegador (con nosniff) no lo ejecutaría.
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript", ".css": "text/css",
                      ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml", ".json": "application/json"}

    def __init__(self, *a, bus: EventBus = None, controller: Controller = None, closing=None, **kw):
        self.bus, self.controller, self.closing = bus, controller, closing
        super().__init__(*a, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _json(self, code: int, obj: dict):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _host_ok(self) -> bool:
        return bool(_HOST_OK.match(self.headers.get("Host", "")))

    # ---------------------------------- GET ----------------------------------
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/") and not self._host_ok():
            return self._json(403, {"error": "host no permitido"})
        if path == "/api/events":
            return self._events()
        if path == "/api/status":
            return self._json(200, self.bus.last("status") or {"type": "status"})
        if path == "/api/settings":
            return self._json(200, self.controller.get_settings())
        if path.startswith("/api/media/"):
            p = self.controller.media_path(unquote(path[len("/api/media/"):]))
            return self._media(p) if p else self._json(404, {"error": "no existe"})
        if path.startswith("/api/"):
            return self._json(404, {"error": "no existe"})
        return super().do_GET()

    def _media(self, p):
        """Sirve un archivo con soporte de Range (el navegador lo pide a trozos para reproducir y adelantar)."""
        try:
            size = p.stat().st_size
        except OSError:
            return self._json(404, {"error": "no existe"})
        start, end, code = 0, size - 1, 200
        m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", "").strip())
        if m and (m.group(1) or m.group(2)):
            if m.group(1):
                start = int(m.group(1))
                end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
            else:                                   # "bytes=-N": los últimos N bytes
                start = max(0, size - int(m.group(2)))
            if start > end or start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            code = 206
        length = max(0, end - start + 1)
        self.send_response(code)
        self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(p, "rb") as f:
                f.seek(start)
                left = length
                while left > 0:
                    chunk = f.read(min(65536, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass                                     # el navegador cortó (adelantó o cerró la pestaña)

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        q = self.bus.subscribe()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            while not (self.closing and self.closing.is_set()):
                try:
                    ev = q.get(timeout=PING_S)
                    data = "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
                except queue.Empty:
                    data = ": ping\n\n"
                self.wfile.write(data.encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass   # la pestaña se cerró
        finally:
            self.bus.unsubscribe(q)

    # ---------------------------------- POST ---------------------------------
    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/api/say", "/api/mic", "/api/stop", "/api/settings"):
            return self._json(404, {"error": "no existe"})
        if not self._host_ok() or self.headers.get("X-Jarvis") != "1":
            return self._json(403, {"error": "petición no permitida"})
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self._json(415, {"error": "se espera application/json"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 <= length <= MAX_BODY:
            return self._json(413, {"error": "cuerpo demasiado grande"})
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8") or "{}") if length else {}
            if not isinstance(payload, dict):
                raise ValueError("se espera un objeto")
        except (ValueError, UnicodeDecodeError) as e:
            return self._json(400, {"error": f"JSON inválido: {e}"})
        if path == "/api/say":
            text = payload.get("text")
            if not isinstance(text, str) or not text.strip():
                return self._json(400, {"error": "falta text"})
            if len(text) > MAX_TEXT:
                return self._json(413, {"error": f"máximo {MAX_TEXT} caracteres"})
            self.controller.say(text.strip())
        elif path == "/api/mic":
            on = payload.get("on")
            if not isinstance(on, bool):
                return self._json(400, {"error": "on debe ser true o false"})
            self.controller.set_mic(on)
        elif path == "/api/settings":
            try:
                if payload.get("reset") is True:
                    return self._json(200, {"ok": True, **self.controller.reset_settings()})
                return self._json(200, {"ok": True, **self.controller.change_settings(payload.get("changes"))})
            except ValueError as e:
                return self._json(400, {"error": str(e)})
        else:
            self.controller.stop()
        return self._json(200, {"ok": True})

    def do_PUT(self):
        self._json(405, {"error": "método no permitido"})

    do_DELETE = do_PATCH = do_PUT


def make_server(bus: EventBus, controller: Controller, port: int = 8090, host: str = "127.0.0.1",
                web_dir=WEB_DIR) -> ThreadingHTTPServer:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("La interfaz de JARVIS solo puede escuchar en localhost.")
    closing = threading.Event()
    handler = partial(Handler, bus=bus, controller=controller, closing=closing, directory=str(Path(web_dir).resolve()))
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    srv.closing = closing
    return srv


def serve_in_thread(srv: ThreadingHTTPServer) -> threading.Thread:
    t = threading.Thread(target=srv.serve_forever, daemon=True, name="jarvis-ui")
    t.start()
    return t


def shutdown(srv: ThreadingHTTPServer) -> None:
    srv.closing.set()   # corta los flujos SSE abiertos (en <= PING_S)
    srv.shutdown()
    srv.server_close()
