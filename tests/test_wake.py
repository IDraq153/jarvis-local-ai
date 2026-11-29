"""Pruebas de la palabra de activación (Fase 8) y de los ajustes en vivo. Sin micrófono, GPU ni modelos."""
import http.client
import json
import tempfile
import unittest
from pathlib import Path

from core.settings import Settings, coerce, BY_KEY
from core.voice_loop import VoiceLoop
from core.wake import WakeGate, load_wake
from stt.base import Transcript
from ui import EventBus
from ui.server import Controller, make_server, serve_in_thread, shutdown
import numpy as np
import threading


class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t


def gate(**kw):
    c = Clock()
    return WakeGate(clock=c, **kw), c


class TestWakeGate(unittest.TestCase):
    def test_dormido_ignora_lo_que_no_lo_llama(self):
        g, _ = gate()
        self.assertEqual(g.check("¿qué hora es?").action, "ignore")
        self.assertFalse(g.awake)

    def test_con_el_nombre_quita_jarvis_y_pasa_la_orden(self):
        g, _ = gate()
        for heard, rest in [("Jarvis, ¿qué tengo hoy?", "¿qué tengo hoy?"), ("Oye Jarvis qué tengo hoy", "Oye qué tengo hoy"),
                            ("agrega una tarea, Jarvis.", "agrega una tarea")]:
            r = g.check(heard)
            self.assertEqual((r.action, r.text), ("accept", rest), heard)

    def test_errores_de_oido_parecidos(self):
        g, _ = gate()
        for heard in ["Yarvis, abre las notas", "Harvis abre las notas", "Jarvi abre las notas", "jarvis abre las notas"]:
            self.assertEqual(g.check(heard).action, "accept", heard)
        for heard in ["Martes abre las notas", "Javier abre las notas", "carro abre las notas"]:
            self.assertEqual(g.check(heard).action, "ignore", heard)

    def test_nombre_en_medio_de_una_frase_no_cuenta(self):
        g, _ = gate()
        self.assertEqual(g.check("ayer le dije a mi hermano que Jarvis es muy util en la casa").action, "ignore")

    def test_solo_jarvis_responde_y_despierta(self):
        g, _ = gate(acks=["Dime.", "¿Sí?"])
        r = g.check("Jarvis")
        self.assertEqual((r.action, r.ack), ("ack", "Dime."))
        self.assertTrue(g.awake)
        self.assertEqual(g.check("oye, jarvis!").ack, "¿Sí?")      # rota las respuestas

    def test_ventana_de_despierto(self):
        g, c = gate(window_s=30)
        g.touch()
        self.assertEqual(g.check("sí").text, "sí")                 # confirma sin repetir el nombre
        c.t += 29
        self.assertTrue(g.awake)
        c.t += 2
        self.assertFalse(g.awake)
        self.assertEqual(g.check("sí").action, "ignore")

    def test_despierto_tambien_quita_el_nombre(self):
        g, _ = gate()
        g.touch()
        self.assertEqual(g.check("Jarvis, salir").text, "salir")

    def test_desactivado_siempre_atiende(self):
        g, _ = gate(enabled=False)
        r = g.check("hola qué tal")
        self.assertEqual((r.action, r.text, g.awake), ("accept", "hola qué tal", True))

    def test_config(self):
        self.assertIsNone(load_wake(None))
        g = load_wake({"enabled": True, "words": ["jarvis"], "window_s": 12, "acks": ["Dime."]})
        self.assertEqual((g.window_s, g.enabled), (12.0, True))


class FakeLLM:
    def stream(self, messages, **kw):
        yield "Listo."


class FakeSpeaker:
    def __init__(self): self.said = []
    def feed(self, t): self.said.append(t)
    def finish(self): pass
    def wait(self): pass
    def stop(self): pass


def loop_with(texts, wake):
    it = iter(texts)
    sp = FakeSpeaker()
    heard = []
    loop = VoiceLoop(listen=lambda: np.ones(16000, dtype=np.float32),
                     transcribe=lambda a: Transcript(next(it), "es", 1.0, 0.5), llm=FakeLLM(), speaker=sp,
                     history=[{"role": "system", "content": "s"}], sleep=lambda s: None, wake=wake,
                     on_heard=heard.append)
    return loop, sp, heard


class TestWakeInLoop(unittest.TestCase):
    def test_dormido_no_responde_ni_muestra_ni_guarda(self):
        g, _ = gate()
        loop, sp, heard = loop_with(["cuéntame un chiste de programadores"], g)
        t = loop.run_turn()
        self.assertEqual(t.kind, "asleep")
        self.assertEqual((sp.said, heard, len(loop.history)), ([], [], 1))

    def test_nombre_y_orden_en_una_frase_y_luego_sigue_despierto(self):
        g, _ = gate()
        loop, sp, heard = loop_with(["Jarvis, cuéntame un chiste", "otro más por favor"], g)
        self.assertEqual(loop.run_turn().kind, "reply")
        self.assertEqual(heard, ["cuéntame un chiste"])           # el LLM no ve "Jarvis"
        self.assertEqual(loop.history[1]["content"], "cuéntame un chiste")
        self.assertEqual(loop.run_turn().kind, "reply")           # dentro de la ventana, sin nombre
        self.assertTrue(g.awake)

    def test_solo_el_nombre_responde_dime(self):
        g, _ = gate(acks=["Dime."])
        loop, sp, heard = loop_with(["Jarvis"], g)
        t = loop.run_turn()
        self.assertEqual((t.kind, t.reply, sp.said), ("wake", "Dime.", ["Dime."]))
        self.assertEqual(len(loop.history), 1)                    # no entra al historial del LLM

    def test_salir_necesita_el_nombre_si_esta_dormido(self):
        g, _ = gate()
        loop, _, _ = loop_with(["salir", "Jarvis, salir"], g)
        self.assertEqual(loop.run_turn().kind, "asleep")
        self.assertEqual(loop.run_turn().kind, "exit")

    def test_sin_wake_todo_igual_que_antes(self):
        loop, sp, _ = loop_with(["hola"], None)
        self.assertEqual(loop.run_turn().kind, "reply")


class TestSettings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "data" / "settings.json"
        self.cfg = {"tts": {"speed": 1.3, "expressive": True}, "wake": {"enabled": True, "window_s": 30},
                    "stt": {"silence_ms": 800}, "voice": {"tail_ms": 500, "max_turns": 8},
                    "llm": {"options": {}}, "ui": {}}

    def tearDown(self):
        self.dir.cleanup()

    def test_valores_de_config_son_los_de_fabrica(self):
        s = Settings(self.cfg, self.path)
        self.assertEqual(s.values["tts.speed"], 1.3)
        self.assertEqual(s.values["wake.window_s"], 30)

    def test_cambio_valida_ajusta_rango_guarda_y_aplica(self):
        s = Settings(self.cfg, self.path)
        seen = []
        s.on_change("tts.speed", seen.append)
        snap = s.update({"tts.speed": 9, "wake.enabled": False})
        self.assertEqual(snap["values"]["tts.speed"], 1.8)        # recortado al máximo
        self.assertEqual(seen, [1.8])
        self.assertEqual(self.cfg["tts"]["speed"], 1.8)
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved, {"tts.speed": 1.8, "wake.enabled": False})   # solo lo que cambió

    def test_se_aplica_al_arrancar_encima_de_config(self):
        Settings(self.cfg, self.path).update({"tts.speed": 1.1})
        cfg2 = {"tts": {"speed": 1.3}, "wake": {}, "stt": {}, "voice": {}, "llm": {}, "ui": {}}
        s2 = Settings(cfg2, self.path)
        self.assertEqual(cfg2["tts"]["speed"], 1.1)
        self.assertEqual(s2.defaults["tts.speed"], 1.3)

    def test_restablecer(self):
        s = Settings(self.cfg, self.path)
        s.update({"tts.speed": 1.0})
        seen = []
        s.on_change("tts.speed", seen.append)
        s.reset()
        self.assertEqual((s.values["tts.speed"], self.cfg["tts"]["speed"], seen), (1.3, 1.3, [1.3]))
        self.assertFalse(self.path.exists())

    def test_rechaza_lo_invalido(self):
        s = Settings(self.cfg, self.path)
        for bad in [{"no.existe": 1}, {"tts.speed": "rápido"}, {"wake.enabled": 1}, {"tts.speed": True},
                    {"tts.speed": float("nan")}, {}]:
            with self.assertRaises(ValueError, msg=str(bad)):
                s.update(bad)

    def test_archivo_roto_no_impide_arrancar(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{no es json", encoding="utf-8")
        s = Settings(self.cfg, self.path)
        self.assertTrue(s.load_error)
        self.assertEqual(s.values["tts.speed"], 1.3)

    def test_un_aplicador_que_falla_no_tumba_nada(self):
        s = Settings(self.cfg, self.path)
        s.on_change("tts.speed", lambda v: 1 / 0)
        self.assertEqual(s.update({"tts.speed": 1.2})["values"]["tts.speed"], 1.2)

    def test_redondeo_de_pasos(self):
        self.assertEqual(coerce(BY_KEY["tts.speed"], 1.234), 1.25)
        self.assertEqual(coerce(BY_KEY["stt.silence_ms"], 777.4), 777)


class SettingsController(Controller):
    def __init__(self, s): self.s = s
    def get_settings(self): return self.s.snapshot()
    def change_settings(self, c): return self.s.update(c)
    def reset_settings(self): return self.s.reset()


class TestSettingsHttp(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        cfg = {"tts": {"speed": 1.3}, "wake": {}, "stt": {}, "voice": {}, "llm": {}, "ui": {}}
        self.s = Settings(cfg, Path(self.dir.name) / "s.json")
        self.srv = make_server(EventBus(), SettingsController(self.s), port=0)
        serve_in_thread(self.srv)
        self.port = self.srv.server_address[1]

    def tearDown(self):
        shutdown(self.srv)
        self.dir.cleanup()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Content-Type": "application/json", "X-Jarvis": "1", **(headers or {})}
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        data = json.loads(r.read().decode() or "{}")
        c.close()
        return r.status, data

    def test_leer_cambiar_y_restablecer(self):
        st, d = self.req("GET", "/api/settings")
        self.assertEqual(st, 200)
        self.assertEqual(d["values"]["tts.speed"], 1.3)
        self.assertIn("specs", d)
        st, d = self.req("POST", "/api/settings", {"changes": {"tts.speed": 1.5}})
        self.assertEqual((st, d["values"]["tts.speed"]), (200, 1.5))
        st, d = self.req("POST", "/api/settings", {"reset": True})
        self.assertEqual((st, d["values"]["tts.speed"]), (200, 1.3))

    def test_errores_y_defensas(self):
        self.assertEqual(self.req("POST", "/api/settings", {"changes": {"tts.speed": "x"}})[0], 400)
        self.assertEqual(self.req("POST", "/api/settings", {"changes": {"nope": 1}})[0], 400)
        self.assertEqual(self.req("POST", "/api/settings", {"changes": {"tts.speed": 1}}, {"X-Jarvis": "0"})[0], 403)
        self.assertEqual(self.req("POST", "/api/settings", {"changes": {"tts.speed": 1}}, {"Host": "evil.com"})[0], 403)


if __name__ == "__main__":
    unittest.main()
