"""Servidor de la IA local con un LLM simulado: streaming, SQLite, herramientas y defensas. Datos inventados."""
import datetime as dt
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from core.phrasing import rephrase
from memory.demand import needs_memory
from server.api import make_server
from server.service import ChatService, Stopped
from server.store import ConversationStore
from tests.test_unigym_repo import backup_envelope
from tools.gate import about_studies
from tools.runtime import ToolRuntime, invents_data
from tools.unigym.executor import UniGymTools
from tools.unigym.repo import JsonFileRepository
from tools.unigym.router import route


class FakeLLM:
    model = "falso"

    def __init__(self):
        self.seen = []

    def stream(self, messages, **kw):
        self.seen.append(list(messages))
        yield "Hola, "
        yield "Dario."

    def stream_events(self, messages, tools=None, **kw):
        yield from self.stream(messages)

    def chat(self, messages, **kw):
        return "".join(self.stream(messages))


class NoSelector:
    def select(self, text):
        return []


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        (d / "r.json").write_text(json.dumps(backup_envelope()), encoding="utf-8")
        repo = JsonFileRepository.from_backup(d / "r.json", d / "unigym.json")
        self.llm = FakeLLM()
        self.store = ConversationStore(d / "conv.db")
        self.service = ChatService(self.llm, self.store, tools=ToolRuntime(UniGymTools(repo), NoSelector()))
        self.srv = make_server(self.service, port=0)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.store.close()
        self.tmp.cleanup()

    def call(self, path, body=None, headers=None, method=None):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-IA": "1"} if headers is None else headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode("utf-8")

    def test_stream_and_persistence(self):
        code, text = self.call("/api/chat", {"message": "hola"})
        self.assertEqual(code, 200)
        self.assertEqual(text.count("event: delta"), 2)
        self.assertIn("event: done", text)
        cid = json.loads(text.split("data: ", 1)[1].split("\n", 1)[0])["conversation_id"]
        self.service._live.clear()                       # como tras reiniciar el servidor
        self.call("/api/chat", {"message": "otra cosa", "conversation_id": cid, "stream": False})
        self.assertEqual([m["content"] for m in self.llm.seen[-1][1:]], ["hola", "Hola, Dario.", "otra cosa"])
        conv = json.loads(self.call(f"/api/conversations/{cid}")[1])
        self.assertEqual((conv["title"], len(conv["messages"])), ("hola", 4))
        self.assertEqual(self.call(f"/api/conversations/{cid}", method="DELETE")[0], 200)
        self.assertEqual(self.call(f"/api/conversations/{cid}")[0], 404)

    def test_rename_models_and_static(self):
        cid = json.loads(self.call("/api/chat", {"message": "hola", "stream": False})[1])["conversation_id"]
        code, text = self.call(f"/api/conversations/{cid}", {"title": "  Mis   redes "}, method="PATCH")
        self.assertEqual((code, json.loads(text)["title"]), (200, "Mis redes"))
        self.assertEqual(self.call(f"/api/conversations/{cid}", {"title": " "}, method="PATCH")[0], 400)
        self.assertEqual(self.call(f"/api/conversations/{cid}", {"title": "x"}, headers={}, method="PATCH")[0], 403)
        self.assertEqual(json.loads(self.call("/api/models")[1])["default"], "falso")
        self.assertEqual(self.call("/api/chat", {"message": "x", "model": "otro"})[0], 400)
        self.assertEqual(self.call("/api/chat", {"message": "x", "temperature": 9})[0], 400)
        for path in ("/", "/web/app.js", "/web/style.css", "/web/markdown.js", "/web/cat.js"):
            self.assertEqual(self.call(path)[0], 200, path)
        self.assertEqual(self.call("/web/../api.py")[0], 404)

    def test_stop_keeps_what_was_written(self):
        def cut(piece):
            raise Stopped
        cid = self.service.ensure(None)
        with self.assertRaises(Stopped):
            self.service.chat(cid, "hola", on_text=cut)
        saved = self.store.get(cid)["messages"]
        self.assertEqual([m["content"] for m in saved], ["hola", "Hola,\n\n*(detenido)*"])
        self.assertEqual(self.store.llm_history(cid)[-1]["role"], "assistant")

    def test_tools(self):
        code, text = self.call("/api/tools/lista_cursos", {"args": {}})
        self.assertEqual(code, 200, text)
        self.assertTrue(json.loads(text)["ok"])
        self.assertEqual(self.call("/api/tools/crear_tarea", {"args": {}})[0], 404, "escribir no se delega")

    def test_confirmation_stays_in_its_conversation(self):
        send = lambda m, c=None: json.loads(self.call("/api/chat", {"message": m, "conversation_id": c, "stream": False})[1])
        first = send("agrega una tarea: leer el sílabo para mañana")
        self.assertTrue(first["pending"], first)
        self.assertEqual(send("sí")["kind"], "reply", "otra conversación no confirma")
        self.assertEqual(send("sí", first["conversation_id"])["kind"], "tool")

    def test_defenses(self):
        self.assertEqual(self.call("/api/chat", {"message": "x"}, headers={})[0], 403)
        self.assertEqual(self.call("/api/health", headers={"Host": "malo.example"})[0], 403)
        self.assertEqual(self.call("/api/chat", {})[0], 400)
        self.assertEqual(self.call("/api/chat", {"message": "x", "conversation_id": "000000000000"})[0], 404)
        self.assertEqual(self.call("/api/ask", {"task": "x" * 50_000})[0], 400)
        self.assertIn("reply", json.loads(self.call("/api/ask", {"task": "resume", "input": "abc"})[1]))


class PhrasingTest(unittest.TestCase):
    def test_keeps_numbers_or_falls_back(self):
        class Says:
            def __init__(self, text):
                self.text = text

            def stream(self, messages):
                yield self.text

        data = "En Redes llevas 14,5 de promedio."
        self.assertEqual(rephrase(Says("Vas con 14.5 en Redes."), "¿cómo voy?", data), "Vas con 14.5 en Redes.")
        self.assertIsNone(rephrase(Says("Vas con 18 en Redes."), "¿cómo voy?", data))
        self.assertIsNone(rephrase(Says("x"), "temas", "¿Te digo el resto?"))


class WarningTest(unittest.TestCase):
    def test_course_name_digit_is_not_data(self):
        self.assertFalse(invents_data("El examen de EDA2 pesó en cómo te sentiste con la nota.", "eda2"))
        self.assertTrue(invents_data("Tu nota del examen fue 14."))


class RoutingTest(unittest.TestCase):
    def test_routes(self):
        today = dt.date(2026, 12, 8)
        cases = {
            "¿Qué tengo mañana?": "consultar_agenda",
            "que tengo en la semana": "consultar_agenda",
            "que tal me fue este ciclo": "record_academico",
            "como va mi ciclo": "record_academico",
            "¿Qué me falta entregar de redes?": "tareas_pendientes",
            "¿Qué evaluaciones se acercan?": "evaluaciones_proximas",
            "¿Cuánto necesito en redes para llegar a 15?": "nota_necesaria",
            "Agrega una tarea de EDA2 para el viernes": "crear_tarea",
            "Recuérdame entregar el laboratorio el 30": "crear_tarea",
        }
        for text, tool in cases.items():
            self.assertEqual((route(text, ["Redes"], today) or (None,))[0], tool, text)
        for text in ("hola", "Recuérdame cómo se llama el protocolo ARP", "¿Qué es una VLAN?",
                     "¿Cuánto necesito dormir?", "¿Cuáles son las tareas de un administrador de redes?"):
            self.assertIsNone(route(text, [], today), text)
        args = route("Anota que tengo que entregar el informe el lunes", [], today)[1]
        self.assertEqual((args["titulo"], args["fecha"]), ("entregar el informe", "lunes"))

    def test_gate_and_memory_on_demand(self):
        for text in ("hola", "gracias", "cuéntame un chiste", "¿cuál es la capital de Francia?"):
            self.assertFalse(about_studies(text, ["Redes de Computadoras"]), text)
            self.assertFalse(needs_memory(text), text)
        self.assertTrue(about_studies("¿cómo voy en redes?"))
        self.assertTrue(needs_memory("¿qué carrera me conviene?"))


if __name__ == "__main__":
    unittest.main()
