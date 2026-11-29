"""Rutina "Jarvis, iniciamos" (Fase 8): reproduce un archivo de la carpeta video/."""
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np

from core.voice_loop import VoiceLoop
from core.wake import WakeGate
from stt.base import Transcript
from tools.routines import RoutineRunner, RoutineSet, StartRoutine, is_start_phrase
from tools.runtime import load_routines


class TestStart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "video").mkdir()
        (self.root / "video" / "cancion.mp3").write_bytes(b"x")
        (self.root / "video" / "notas.txt").write_text("no es media")
        (self.root / "video" / "script.exe").write_bytes(b"x")
        self.opened = []

    def tearDown(self):
        self.dir.cleanup()

    def make(self, **cfg):
        return StartRoutine(cfg, root=self.root, opener=lambda p: self.opened.append(p) or "predeterminado",
                            rng=random.Random(1))

    def test_frases(self):
        for t in ["iniciamos", "Jarvis, iniciamos", "ya iniciamos", "Iniciemos."]:
            self.assertTrue(is_start_phrase(t), t)
        for t in ["¿iniciamos?", "iniciamos sesión en el banco", "inicia el servidor", "estoy en casa"]:
            self.assertFalse(is_start_phrase(t), t)

    def test_reproduce_solo_audio_o_video_de_la_carpeta(self):
        r = self.make()
        self.assertEqual([p.name for p in r.files()], ["cancion.mp3"])      # ni .txt ni .exe
        res = r.match("Jarvis, iniciamos")
        self.assertEqual(res.tool, "iniciamos")
        self.assertIn(res.speech, r.speech)
        res.after()
        self.assertEqual(Path(self.opened[0]).name, "cancion.mp3")
        self.assertEqual(r.last_opened, "cancion.mp3")

    def test_otra_frase_no_hace_nada(self):
        self.assertIsNone(self.make().match("qué hora es"))
        self.assertEqual(self.opened, [])

    def test_carpeta_vacia_avisa(self):
        for p in (self.root / "video").iterdir():
            p.unlink()
        res = self.make().match("iniciamos")
        self.assertIn("carpeta video", res.speech)
        res.after()
        self.assertEqual(self.opened, [])

    def test_un_enlace_fuera_de_la_carpeta_no_cuenta(self):
        out = self.root / "secreto.mp3"
        out.write_bytes(b"x")
        try:
            (self.root / "video" / "enlace.mp3").symlink_to(out)
        except OSError:
            self.skipTest("sin permiso para crear enlaces")
        self.assertEqual([p.name for p in self.make().files()], ["cancion.mp3"])

    def test_si_el_reproductor_falla_no_tumba_nada(self):
        def boom(p): raise OSError("sin reproductor")
        r = StartRoutine({}, root=self.root, opener=boom)
        self.assertEqual(r.match("iniciamos").after(), "error")   # no lanza

    def test_desactivada(self):
        self.assertIsNone(self.make(enabled=False).match("iniciamos"))

    def test_set_y_config(self):
        rs = RoutineSet([RoutineRunner({"url": "https://youtube.com/x"}, opener=lambda u: "firefox"), self.make()])
        self.assertEqual(rs.match("estoy en casa").tool, "estoy_en_casa")
        self.assertEqual(rs.match("iniciamos").tool, "iniciamos")
        self.assertIsNone(rs.match("hola"))
        cfg = {"routines": {"casa": {"enabled": False}, "iniciamos": {"folder": "video"}}}
        rs2 = load_routines(cfg, self.root)
        self.assertEqual([type(r).__name__ for r in rs2.runners], ["StartRoutine"])
        self.assertIsNone(load_routines({"routines": {"casa": {"enabled": False}}}, self.root))


class FakeLLM:
    def stream(self, messages, **kw):
        yield "ok"


class FakeSpeaker:
    def feed(self, t): pass
    def finish(self): pass
    def wait(self): pass
    def stop(self): pass


class TestInLoop(unittest.TestCase):
    def test_tras_iniciamos_vuelve_a_dormir(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "video").mkdir()
            (Path(d) / "video" / "a.mp3").write_bytes(b"x")
            opened = []
            routine = StartRoutine({}, root=d, opener=lambda p: opened.append(p) or "x")
            now = [0.0]
            wake = WakeGate(clock=lambda: now[0])
            texts = iter(["Jarvis, iniciamos", "letra de la canción que suena de fondo"])
            loop = VoiceLoop(listen=lambda: np.ones(16000, dtype=np.float32),
                             transcribe=lambda a: Transcript(next(texts), "es", 1.0, 0.5), llm=FakeLLM(),
                             speaker=FakeSpeaker(), history=[{"role": "system", "content": "s"}],
                             sleep=lambda s: None, routines=routine, wake=wake)
            t = loop.run_turn()
            self.assertEqual((t.kind, t.tool, len(opened)), ("tool", "iniciamos", 1))
            self.assertFalse(wake.awake)                       # la música no se interpreta como órdenes
            self.assertEqual(loop.run_turn().kind, "asleep")


if __name__ == "__main__":
    unittest.main()


class TestWebMedia(unittest.TestCase):
    """La web reproduce el archivo: endpoint con Range, defensas y eventos."""

    def setUp(self):
        import http.client
        from ui import EventBus
        from ui.server import make_server, serve_in_thread
        import jarvis_ui
        self.http = http.client
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "video").mkdir()
        self.data = bytes(range(256)) * 40
        (self.root / "video" / "Mi canción.mp3").write_bytes(self.data)
        (self.root / "video" / "x.txt").write_text("no")
        (self.root / "secreto.mp3").write_bytes(b"s")
        self.bus = EventBus()
        self.app = jarvis_ui.App(self.bus, mic_on=False)
        self.app.media_dir = self.root / "video"
        self.srv = make_server(self.bus, self.app, port=0)
        serve_in_thread(self.srv)
        self.port = self.srv.server_address[1]

    def tearDown(self):
        from ui.server import shutdown
        shutdown(self.srv)
        self.dir.cleanup()

    def get(self, path, headers=None):
        c = self.http.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request("GET", path, headers=headers or {})
        r = c.getresponse()
        body = r.read()
        c.close()
        return r, body

    def test_sirve_completo_y_por_rangos(self):
        r, body = self.get("/api/media/Mi%20canci%C3%B3n.mp3")
        self.assertEqual((r.status, body, r.getheader("Content-Type")), (200, self.data, "audio/mpeg"))
        r, body = self.get("/api/media/Mi%20canci%C3%B3n.mp3", {"Range": "bytes=10-19"})
        self.assertEqual((r.status, body, r.getheader("Content-Range")), (206, self.data[10:20], f"bytes 10-19/{len(self.data)}"))
        r, body = self.get("/api/media/Mi%20canci%C3%B3n.mp3", {"Range": "bytes=-5"})
        self.assertEqual((r.status, body), (206, self.data[-5:]))
        r, _ = self.get("/api/media/Mi%20canci%C3%B3n.mp3", {"Range": "bytes=999999-"})
        self.assertEqual(r.status, 416)

    def test_defensas(self):
        for bad in ["/api/media/x.txt", "/api/media/..%2Fsecreto.mp3", "/api/media/../secreto.mp3",
                    "/api/media/no-existe.mp3", "/api/media/"]:
            self.assertEqual(self.get(bad)[0].status, 404, bad)
        r, _ = self.get("/api/media/Mi%20canci%C3%B3n.mp3", {"Host": "evil.com"})
        self.assertEqual(r.status, 403)

    def test_play_y_stop_publican_eventos(self):
        q = self.bus.subscribe()
        self.assertEqual(self.app.play_media(str(self.root / "video" / "Mi canción.mp3")), "web")
        ev = q.get_nowait()
        self.assertEqual((ev["type"], ev["action"], ev["name"], ev["video"]), ("media", "play", "Mi canción", False))
        self.assertEqual(ev["url"], "/api/media/Mi%20canci%C3%B3n.mp3")
        self.app.stop_media()
        self.assertEqual(q.get_nowait()["action"], "stop")

    def test_sin_web_abierta_usa_el_reproductor_del_sistema(self):
        import jarvis_ui
        called = []
        orig = jarvis_ui.open_media
        jarvis_ui.open_media = lambda p: called.append(p) or "predeterminado"
        try:
            self.assertEqual(self.app.play_media(str(self.root / "video" / "Mi canción.mp3")), "predeterminado")
        finally:
            jarvis_ui.open_media = orig
        self.assertEqual(len(called), 1)

    def test_para_la_musica_por_voz(self):
        stops = []
        r = StartRoutine({}, root=self.root, opener=lambda p: "web", stopper=lambda: stops.append(1))
        res = r.match("Jarvis, para la música")
        self.assertEqual(res.speech, "Listo.")
        res.after()
        self.assertEqual(stops, [1])
        self.assertIsNone(StartRoutine({}, root=self.root).match("para la música"))   # sin web no hay a qué parar


class TestInterrupt(unittest.TestCase):
    def test_escribir_calla_a_jarvis_mientras_habla(self):
        import jarvis_ui
        from ui import EventBus

        class Sp:
            def __init__(self): self.stopped = 0; self.muted = False
            def stop(self): self.stopped += 1

        bus = EventBus()
        app = jarvis_ui.App(bus, mic_on=False)
        app.speaker = Sp()
        q = bus.subscribe()
        app.say("hola")                       # no habla: no interrumpe nada
        self.assertEqual((app.speaker.stopped, app.inbox.qsize()), (0, 1))
        app.speaking = True
        app.say("espera")
        self.assertEqual((app.speaker.stopped, app.speaker.muted, app.inbox.qsize()), (1, True, 2))
        self.assertEqual(q.get_nowait()["type"], "silence")


class TestSites(unittest.TestCase):
    CFG = {"name": "estudios", "phrases": ["abre estudios", "modo estudio"], "speech": "Abriendo tus estudios.",
           "urls": ["https://ulima.blackboard.com/ultra/stream", "https://drive.google.com/drive/u/2/home",
                    "http://inseguro.com/x", "javascript:alert(1)"]}

    def make(self, **kw):
        from tools.routines import SitesRoutine
        self.opened, self.slept = [], []
        return SitesRoutine(dict(self.CFG, **kw), opener=lambda u: self.opened.append(u), sleep=self.slept.append)

    def test_abre_las_dos_paginas_https(self):
        r = self.make()
        res = r.match("Jarvis, abre estudios")
        self.assertEqual((res.speech, res.tool), ("Abriendo tus estudios.", "abrir_estudios"))
        res.after()
        self.assertEqual(self.opened, ["https://ulima.blackboard.com/ultra/stream", "https://drive.google.com/drive/u/2/home"])
        self.assertEqual(len(self.slept), 1)                    # pausa entre ventanas

    def test_otras_frases_no(self):
        r = self.make()
        for t in ["abre estudios de mercado", "¿abre estudios?", "abre youtube", "hola"]:
            self.assertIsNone(r.match(t), t)
        self.assertIsNotNone(r.match("modo estudio"))
        self.assertEqual(self.opened, [])

    def test_una_pagina_que_falla_no_impide_las_demas(self):
        from tools.routines import SitesRoutine
        got = []

        def opener(u):
            if "blackboard" in u:
                raise OSError("sin navegador")
            got.append(u)
        r = SitesRoutine(self.CFG, opener=opener, sleep=lambda s: None)
        self.assertEqual(r.match("abre estudios").after(), ["https://drive.google.com/drive/u/2/home"])
        self.assertEqual(len(got), 1)

    def test_desde_config_y_junto_a_las_otras(self):
        rs = load_routines({"routines": {"casa": {"enabled": False}, "abrir": [self.CFG]}}, ".")
        self.assertEqual(rs.match("abre estudios").tool, "abrir_estudios")
        self.assertIsNone(rs.match("iniciamos"))


class TestMonitors(unittest.TestCase):
    MONS = [(0, 0, 1920, 1040), (1920, 0, 3840, 1040)]

    def run_place(self, monitor, windows, monitors=None):
        from tools.winplace import open_on_monitor
        moved, opened = [], []
        seq = iter(windows)
        ok = open_on_monitor("https://x.com", monitor, lambda u: opened.append(u),
                             get_monitors=lambda: self.MONS if monitors is None else monitors,
                             list_windows=lambda: next(seq), mover=lambda h, r: moved.append((h, r)),
                             sleep=lambda s: None, timeout=1.0)
        return ok, moved, opened

    def test_mueve_la_ventana_nueva_al_monitor(self):
        ok, moved, opened = self.run_place(2, [{10}, {10}, {10, 77}])      # antes, 1.ª espera sin cambio, luego aparece 77
        self.assertEqual((ok, moved, opened), (True, [(77, self.MONS[1])], ["https://x.com"]))

    def test_monitor_inexistente_o_sin_ventana_nueva_abre_igual(self):
        ok, moved, opened = self.run_place(3, [])                          # solo hay 2 monitores
        self.assertEqual((ok, moved, opened), (False, [], ["https://x.com"]))
        ok, moved, opened = self.run_place(1, [{10}] * 20)                 # Firefox nunca abre ventana nueva
        self.assertEqual((ok, moved, opened), (False, [], ["https://x.com"]))
        ok, _, opened = self.run_place(1, [], monitors=[])                 # sin Windows / sin monitores
        self.assertEqual((ok, opened), (False, ["https://x.com"]))

    def test_pick_monitor(self):
        from tools.winplace import pick_monitor
        self.assertEqual(pick_monitor(self.MONS, 1), self.MONS[0])
        for bad in (0, 3, None, True, "2", 1.5):
            self.assertIsNone(pick_monitor(self.MONS, bad), bad)

    def test_rutina_usa_el_monitor_de_cada_pagina(self):
        from tools.routines import SitesRoutine
        placed, plain = [], []
        cfg = {"phrases": ["abre estudios"], "urls": [{"url": "https://a.com", "monitor": 1},
                                                      {"url": "https://b.com", "monitor": 2}, "https://c.com"]}
        r = SitesRoutine(cfg, opener=plain.append, sleep=lambda s: None,
                         placer=lambda u, m, op: placed.append((u, m)) or op(u))
        r.match("abre estudios").after()
        self.assertEqual(placed, [("https://a.com", 1), ("https://b.com", 2)])
        self.assertEqual(plain, ["https://a.com", "https://b.com", "https://c.com"])   # la sin monitor se abre normal
