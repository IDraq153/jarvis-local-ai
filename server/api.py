"""API HTTP de la IA local (solo 127.0.0.1).

    GET    /                          el chat (server/web/)     GET /web/ARCHIVO  su CSS y JavaScript
    GET    /api/models                                          modelos y creatividad por defecto
    PATCH  /api/conversations/ID  {"title"}                     renombrar
    GET    /api/health
    GET    /api/conversations         lista          GET /api/conversations/ID   mensajes
    DELETE /api/conversations/ID
    POST   /api/chat       {"message", "conversation_id"?, "model"?, "temperature"?, "stream"?}   stream (por defecto): eventos SSE
    POST   /api/ask        {"task", "input"?}                           tarea suelta, sin guardar
    GET    /api/tools                                                   herramientas de lectura
    POST   /api/tools/NOMBRE {"args"?}                                  consulta Uni Tracker sin LLM

Como en tools/unigym/server.py: Host local obligatorio y, para escribir, cabecera X-IA: 1
(una web ajena no puede ponerla sin permiso CORS, que aquí nunca se concede).
"""
import json
import re
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from llm import LLMError

from .service import ChatService, NotFound, Stopped

MAX_BODY = 1024 * 1024
WEB = Path(__file__).with_name("web")
STATIC = {"/": ("index.html", "text/html"), "/web/style.css": ("style.css", "text/css"),
          "/web/app.js": ("app.js", "text/javascript"), "/web/markdown.js": ("markdown.js", "text/javascript"),
          "/web/cat.js": ("cat.js", "text/javascript")}     # lista cerrada: nada de rutas del cliente
_HOST_OK = re.compile(r"^(localhost|127\.0\.0\.1)(:\d+)?$", re.I)
_CONV = re.compile(r"^/api/conversations/([0-9a-f]{12})$")
_TOOL = re.compile(r"^/api/tools/([a-z_]+)$")


class ClientGone(Stopped):
    pass


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *a, service: ChatService = None, **kw):
        self.service = service
        super().__init__(*a, **kw)

    def log_message(self, fmt, *args):
        pass

    def _send(self, code: int, body: bytes, ctype: str):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _allowed(self, write: bool) -> bool:
        ok = bool(_HOST_OK.match(self.headers.get("Host", ""))) and (not write or self.headers.get("X-IA") == "1")
        if not ok:
            self._json(403, {"error": "petición no permitida"})
        return ok

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if not 0 < length <= MAX_BODY:
            raise ValueError("cuerpo vacío o demasiado grande")
        data = json.loads(self.rfile.read(length).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("se espera un objeto JSON")
        return data

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if not self._allowed(write=False):
            return
        if path in STATIC:
            name, ctype = STATIC[path]
            return self._send(200, (WEB / name).read_bytes(), f"{ctype}; charset=utf-8")
        if path == "/api/models":
            return self._json(200, self.service.model_list())
        if path == "/api/health":
            return self._json(200, self.service.health())
        if path == "/api/conversations":
            return self._json(200, self.service.store.recent())
        if path == "/api/tools":
            return self._json(200, self.service.tool_list())
        m = _CONV.match(path)
        conv = self.service.store.get(m.group(1)) if m else None
        return self._json(200, conv) if conv else self._json(404, {"error": "no existe"})

    def do_PATCH(self):
        if not self._allowed(write=True):
            return
        m = _CONV.match(self.path)
        if not m:
            return self._json(404, {"error": "no existe"})
        try:
            return self._json(200, {"title": self.service.rename(m.group(1), self._body().get("title"))})
        except NotFound as e:
            return self._json(404, {"error": str(e)})
        except ValueError as e:
            return self._json(400, {"error": str(e)})

    def do_DELETE(self):
        if not self._allowed(write=True):
            return
        m = _CONV.match(self.path)
        if m and self.service.delete(m.group(1)):
            return self._json(200, {"ok": True})
        return self._json(404, {"error": "no existe"})

    def do_POST(self):
        if not self._allowed(write=True):
            return
        try:
            data = self._body()
            if self.path == "/api/chat":
                return self._chat(data)
            if self.path == "/api/ask":
                task, material = data.get("task"), data.get("input", "")
                if not isinstance(task, str) or not task.strip() or not isinstance(material, str):
                    raise ValueError("falta 'task' (texto)")
                return self._json(200, {"reply": self.service.ask(task, material)})
            m = _TOOL.match(self.path)
            if m:
                args = data.get("args", {})
                if not isinstance(args, dict):
                    raise ValueError("'args' debe ser un objeto")
                return self._json(200, self.service.run_tool(m.group(1), args))
            return self._json(404, {"error": "no existe"})
        except NotFound as e:
            return self._json(404, {"error": str(e)})
        except ValueError as e:
            return self._json(400, {"error": str(e)})
        except LLMError as e:
            return self._json(502, {"error": str(e)})

    def _chat(self, data: dict):
        message = data.get("message")
        if not isinstance(message, str) or not message.strip():
            raise ValueError("falta 'message' (texto)")
        cid = data.get("conversation_id")
        if cid is not None and not isinstance(cid, str):
            raise ValueError("'conversation_id' debe ser texto")
        opts = {"model": data.get("model"), "temperature": data.get("temperature")}
        self.service.check_options(**opts)       # antes de crear la conversación o abrir el stream
        cid = self.service.ensure(cid)
        if data.get("stream", True) is False:
            result = self.service.chat(cid, message.strip(), **opts)
            return self._json(502 if result["kind"] == "error" else 200, result)

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        def event(name: str, obj: dict):
            try:
                self.wfile.write(f"event: {name}\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            except OSError as e:
                raise ClientGone from e

        try:
            event("start", {"conversation_id": cid})
            try:
                result = self.service.chat(cid, message.strip(), on_text=lambda t: event("delta", {"text": t}), **opts)
            except ClientGone:
                raise
            except Exception as e:       # la cabecera 200 ya salió: el error viaja como evento
                return event("error", {"error": str(e)})
            event("error" if result["kind"] == "error" else "done", result)
        except ClientGone:
            pass


def make_server(service: ChatService, port: int = 8765) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, service=service))
    srv.daemon_threads = True
    return srv
