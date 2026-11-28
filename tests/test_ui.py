"""Pruebas de la interfaz (Fase 7): bus de eventos, servidor SSE por HTTP real en localhost y ganchos del bucle.
Sin micrófono, GPU, modelos ni navegador.
"""
import http.client
import json
import queue
import threading
import time
import unittest

import numpy as np

from core.voice_loop import VoiceLoop
from stt.base import Transcript
from tts.base import Audio, TTSBackend
from tts.speaker import Speaker
from ui import EventBus, Throttle, envelope
from ui.server import Controller, make_server, serve_in_thread, shutdown


class FakeController(Controller):
    def __init__(self):
        self.said, self.mic, self.stops = [], [], 0

    def say(self, text): self.said.append(text)
    def set_mic(self, on): self.mic.append(on)
    def stop(self): self.stops += 1


class TestBus(unittest.TestCase):
    def test_publica_a_todos_y_los_fijos_llegan_tarde(self):
        bus = EventBus()
        a = bus.subscribe()
        bus.publish("state", state="listening")
        bus.publish("token", text="Hola")
        b = bus.subscribe()   # se conecta después: recibe el último estado, no los tokens viejos
        self.assertEqual([a.get_nowait()["type"], a.get_nowait()["type"]], ["state", "token"])
        self.assertEqual(b.get_nowait()["state"], "listening")
        self.assertTrue(b.empty())
        bus.unsubscribe(a)
        self.assertEqual(bus.listeners, 1)

    def test_pestana_lenta_no_frena_y_pierde_lo_viejo(self):
        bus = EventBus(maxsize=3)
        q = bus.subscribe()
        for i in range(10):
            bus.publish("mic", level=i)
        got = [q.get_nowait()["level"] for _ in range(q.qsize())]
        self.assertEqual(got[-1], 9)
        self.assertLessEqual(len(got), 3)

    def test_envolvente(self):
        x = np.concatenate([np.zeros(480, np.float32), np.full(480, 0.5, np.float32), np.ones(100, np.float32)])
        env = envelope(x, 24000, 20)   # 480 muestras por trama
        self.assertEqual(len(env), 3)
        self.assertEqual(env[0], 0.0)
        self.assertAlmostEqual(env[1], 0.5, places=3)
        self.assertGreater(env[2], 0.0)
        self.assertEqual(envelope(np.zeros(0), 24000), [])

    def test_throttle(self):
        t = Throttle(3)
        self.assertEqual([t() for _ in range(6)], [False, False, True, False, False, True])


class TestServer(unittest.TestCase):
    def setUp(self):
        self.bus, self.ctl = EventBus(), FakeController()
        self.srv = make_server(self.bus, self.ctl, port=0)
        self.port = self.srv.server_address[1]
        serve_in_thread(self.srv)

    def tearDown(self):
        shutdown(self.srv)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, r.getheader("Content-Type", ""), data

    def post(self, path, obj, **extra):
        h = {"Content-Type": "application/json", "X-Jarvis": "1", **extra}
        return self.req("POST", path, json.dumps(obj), h)

    def test_sirve_la_web_con_tipos_correctos(self):
        st, ct, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"JARVIS", body)
        st, ct, _ = self.req("GET", "/app.js")
        self.assertEqual(st, 200)
        self.assertIn("javascript", ct)
        st, _, _ = self.req("GET", "/../config.yaml")
        self.assertNotEqual(st, 200)

    def test_post_escribe_microfono_y_callar(self):
        self.assertEqual(self.post("/api/say", {"text": "  ¿qué tengo hoy?  "})[0], 200)
        self.assertEqual(self.post("/api/mic", {"on": False})[0], 200)
        self.assertEqual(self.post("/api/stop", {})[0], 200)
        self.assertEqual(self.ctl.said, ["¿qué tengo hoy?"])
        self.assertEqual(self.ctl.mic, [False])
        self.assertEqual(self.ctl.stops, 1)

    def test_defensas(self):
        h = {"Content-Type": "application/json"}
        self.assertEqual(self.req("POST", "/api/say", json.dumps({"text": "x"}), h)[0], 403)          # sin X-Jarvis
        self.assertEqual(self.post("/api/say", {"text": "x"}, Host="evil.com")[0], 403)                # DNS rebinding
        self.assertEqual(self.req("POST", "/api/say", "text=x", {"X-Jarvis": "1", "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.post("/api/say", {"text": "   "})[0], 400)
        self.assertEqual(self.post("/api/say", {"text": "a" * 2001})[0], 413)
        self.assertEqual(self.post("/api/mic", {"on": "sí"})[0], 400)
        self.assertEqual(self.post("/api/borrar", {})[0], 404)
        self.assertEqual(self.req("GET", "/api/events", headers={"Host": "evil.com"})[0], 403)
        self.assertEqual(self.ctl.said, [])

    def test_sse_entrega_eventos(self):
        self.bus.publish("status", model="qwen3:8b")
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", "/api/events")
        r = c.getresponse()
        self.assertEqual(r.status, 200)
        self.assertIn("text/event-stream", r.getheader("Content-Type"))
        deadline = time.time() + 3
        while self.bus.listeners == 0 and time.time() < deadline:
            time.sleep(0.01)
        self.bus.publish("token", text="Hola, Dario.")
        events = []
        while len(events) < 2:
            line = r.fp.readline().decode("utf-8").strip()
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
        c.close()
        self.assertEqual(events[0]["type"], "status")      # el estado fijo llega al conectar
        self.assertEqual(events[1], {**events[1], "type": "token", "text": "Hola, Dario."})


class Eco(TTSBackend):
    def stream(self, text):
        yield Audio(np.full(480, 0.25, dtype=np.float32), 24000)


class TestGanchos(unittest.TestCase):
    def test_speaker_avisa_cada_trozo_antes_de_sonar(self):
        vistos, sonados = [], []
        sp = Speaker(Eco(), sink=lambda a: sonados.append(len(vistos)), on_audio=lambda a: vistos.append(a.sample_rate))
        sp.feed("Hola, Dario. ¿Qué tal el día de hoy?")
        sp.finish()
        sp.wait()
        self.assertTrue(vistos)
        self.assertEqual(sonados[0], 1)   # on_audio se llamó antes que el sink

    def test_speaker_sigue_si_la_interfaz_falla(self):
        sonados = []

        def roto(a):
            raise RuntimeError("web caída")
        sp = Speaker(Eco(), sink=sonados.append, on_audio=roto)
        sp.feed("Frase de prueba suficientemente larga.")
        sp.finish()
        sp.wait()
        self.assertEqual(len(sonados), 1)

    def test_turno_escrito_usa_el_mismo_camino(self):
        class LLM:
            def __init__(self): self.seen = []
            def stream(self, messages, **kw):
                self.seen.append(messages)
                yield "Hola, Dario."
        llm, heard = LLM(), []
        loop = VoiceLoop(listen=lambda: (_ for _ in ()).throw(AssertionError("no debe escuchar")),
                         transcribe=lambda a: Transcript("", "es", 0, 0), llm=llm, speaker=None,
                         history=[{"role": "system", "content": "s"}], on_heard=heard.append)
        t = loop.run_text("  ¿qué hora es?  ")
        self.assertEqual((t.kind, t.heard, t.reply), ("reply", "¿qué hora es?", "Hola, Dario."))
        self.assertEqual(heard, ["¿qué hora es?"])
        self.assertEqual(loop.history[-1]["content"], "Hola, Dario.")
        self.assertEqual(loop.run_text("salir").kind, "exit")
        self.assertEqual(loop.run_text("   ").kind, "silence")


class TestLanzador(unittest.TestCase):
    def test_callar_silencia_el_resto_de_la_respuesta(self):
        from jarvis_ui import App, QuietableSpeaker

        class Inner:
            def __init__(self): self.log = []
            def feed(self, t): self.log.append(t)
            def finish(self): self.log.append("fin")
            def stop(self): self.log.append("stop")
        bus = EventBus()
        q = bus.subscribe()
        app = App(bus, mic_on=True)
        app.speaker = QuietableSpeaker(Inner())
        app.speaker.feed("uno ")
        app.stop()
        app.speaker.feed("dos ")
        app.speaker.finish()
        self.assertEqual(app.speaker.inner.log, ["uno ", "stop"])
        app.new_turn()
        app.speaker.feed("tres")
        self.assertEqual(app.speaker.inner.log[-1], "tres")
        self.assertIn("silence", [q.get_nowait()["type"] for _ in range(q.qsize())])

    def test_worker_texto_y_salida(self):
        from core.voice_loop import Turn
        from jarvis_ui import App, voice_worker

        class Loop:
            def __init__(self): self.texts = []
            def run_text(self, text):
                self.texts.append(text)
                return Turn("exit" if text == "salir" else "reply", heard=text, reply="ok")
            def run_turn(self): raise AssertionError("el micro está apagado")
        bus = EventBus()
        q = bus.subscribe()
        app = App(bus, mic_on=False)
        loop = Loop()
        app.say("hola")
        app.say("salir")
        th = threading.Thread(target=voice_worker, args=(loop, app, bus), daemon=True)
        th.start()
        th.join(3)
        self.assertFalse(th.is_alive())
        self.assertTrue(app.closing.is_set())
        self.assertEqual(loop.texts, ["hola", "salir"])
        kinds = [e.get("kind") for e in (q.get_nowait() for _ in range(q.qsize())) if e["type"] == "turn"]
        self.assertEqual(kinds, ["reply", "exit"])

    def test_sin_micro_no_se_puede_activar(self):
        from jarvis_ui import App
        bus = EventBus()
        app = App(bus, mic_on=False)
        app.mic_ok = False
        app.set_mic(True)
        self.assertFalse(app.mic_on)
        self.assertFalse(bus.last("mic_on")["on"])


if __name__ == "__main__":
    unittest.main()
