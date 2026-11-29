"""JARVIS con interfaz (Fase 7): el mismo bucle de voz de voice_chat.py, con una web local que lo muestra en vivo.

Uso:  python jarvis_ui.py              abre http://127.0.0.1:8090 en tu navegador
      python jarvis_ui.py --ventana    ventana propia (pip install pywebview)
      python jarvis_ui.py --sin-micro  empieza solo con texto (el micro se activa desde la web)
Otras opciones: --port, --no-abrir, --sin-voz, --sin-memoria, --sin-herramientas, --mic N, --stt-model, --model.
Di "salir" o cierra con Ctrl+C (o la ventana). Sin JARVIS, la web se puede ver con ui/web/index.html?demo=1.

El orbe se mueve con el audio REAL: tu micrófono mientras escucha y cada trozo de voz de Kokoro mientras habla.
"""
import argparse
import queue
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import quote

import yaml

from core import gpu
from core.persona import SYSTEM_PROMPT
from core.settings import Settings
from core.voice_loop import VoiceLoop
from core.wake import load_wake
from llm import LLMError, load_backend as load_llm
from tools.routines import MEDIA_EXT, open_media
from stt import STTError, load_backend as load_stt
from stt.recorder import calibrate_threshold, record_utterance, rms
from ui import EventBus, Throttle, envelope
from ui.server import Controller, make_server, serve_in_thread, shutdown

ROOT = Path(__file__).resolve().parent


class QuietableSpeaker:
    """Envuelve al Speaker para que el botón "callar" silencie el RESTO de la respuesta, no solo la frase actual."""

    def __init__(self, inner):
        self.inner, self.muted = inner, False

    def feed(self, text):
        if not self.muted:
            self.inner.feed(text)

    def finish(self):
        if not self.muted:
            self.inner.finish()

    def __getattr__(self, name):          # stop, wait, wait_playback, first_audio_delay, close...
        return getattr(self.inner, name)


class App(Controller):
    """Conecta la web (Controller) con el bucle de voz que corre en su propio hilo."""

    def __init__(self, bus: EventBus, mic_on: bool):
        self.bus = bus
        self.inbox: queue.Queue = queue.Queue()
        self.mic_on = mic_on
        self.mic_ok = True
        self.speaker: QuietableSpeaker | None = None
        self.closing = threading.Event()
        self.speaking = False
        self.settings: Settings | None = None
        self.media_dir: Path | None = None       # carpeta video/ (rutina "iniciamos"): la web reproduce desde ahí

    # --- música/video en la web (rutina "Jarvis, iniciamos") ---
    def media_path(self, name: str):
        """Solo archivos sueltos de la carpeta de media y con extensión conocida: nada de rutas ni '..'."""
        if not self.media_dir or not name or name != Path(name).name or Path(name).suffix.lower() not in MEDIA_EXT:
            return None
        p = self.media_dir / name
        try:
            return p if p.is_file() and p.resolve().is_relative_to(self.media_dir.resolve()) else None
        except OSError:
            return None

    def play_media(self, path: str) -> str:
        """La rutina pide reproducir `path`: lo hace la web abierta; si no hay ninguna, el reproductor del sistema."""
        p = Path(path)
        if self.bus.listeners == 0 or self.media_path(p.name) is None:
            return open_media(str(p))
        self.bus.publish("media", action="play", name=p.stem, url="/api/media/" + quote(p.name),
                         video=p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".avi"})
        return "web"

    def stop_media(self) -> None:
        self.bus.publish("media", action="stop")

    # --- ajustes (Fase 8): se aplican en vivo y se guardan en data/settings.json ---
    def get_settings(self) -> dict:
        return self.settings.snapshot() if self.settings else {}

    def change_settings(self, changes: dict) -> dict:
        if not self.settings:
            raise ValueError("los ajustes no están disponibles")
        snap = self.settings.update(changes)
        self.bus.publish("settings", values=snap["values"])
        return snap

    def reset_settings(self) -> dict:
        if not self.settings:
            raise ValueError("los ajustes no están disponibles")
        snap = self.settings.reset()
        self.bus.publish("settings", values=snap["values"])
        return snap

    # --- lo que pide la web ---
    def say(self, text: str) -> None:
        if self.speaking and self.speaker:      # escribir interrumpe a JARVIS: calla y atiende lo nuevo
            self.speaker.muted = True
            self.speaker.stop()
            self.bus.publish("silence")
        self.inbox.put(text)

    def set_mic(self, on: bool) -> None:
        if on and not self.mic_ok:
            on = False
            self.bus.publish("turn", kind="error", error="No hay micrófono disponible.")
        self.mic_on = on
        self.bus.publish("mic_on", on=on)
        if not on and not self.speaking:
            self.bus.publish("state", state="idle")

    def stop(self) -> None:
        if self.speaker:
            self.speaker.muted = True
            self.speaker.stop()
        self.bus.publish("silence")

    # --- ganchos del bucle de voz ---
    def on_heard(self, text):
        self.bus.publish("heard", text=text)
        self.bus.publish("state", state="thinking")

    def on_text(self, chunk):
        self.bus.publish("token", text=chunk)

    def on_audio(self, audio):
        if not self.speaking:
            self.speaking = True
            self.bus.publish("state", state="speaking")
        self.bus.publish("speak", frame_ms=20, env=envelope(audio.samples, audio.sample_rate, 20))

    def new_turn(self):
        self.speaking = False
        if self.speaker:
            self.speaker.muted = False


def load_all(cfg: dict, args, log=print):
    """Carga LLM, oído, voz, memoria, herramientas y rutinas (como voice_chat.py). Devuelve un dict."""
    stt_cfg = dict(cfg["stt"])
    if args.stt_model:
        stt_cfg["model"] = args.stt_model
    if args.model:
        cfg["llm"]["model"] = args.model
    out = {"stt_cfg": stt_cfg}

    llm = load_llm(cfg["llm"])
    log(f"Cargando {llm.model}...", end=" ", flush=True)
    t0 = time.time()
    llm.warmup()
    log(f"listo ({time.time() - t0:.1f} s)")
    out["llm"] = llm

    stt = load_stt(stt_cfg)
    log(f"Cargando el oído ({stt_cfg['model']}, {stt_cfg['device']})...", end=" ", flush=True)
    t0 = time.time()
    stt.load()
    log(f"listo ({time.time() - t0:.1f} s)")
    out["stt"] = stt

    out["speaker"] = None
    if not args.sin_voz:
        from tts import load_backend as load_tts
        from tts.speaker import Speaker
        log("Cargando la voz...", end=" ", flush=True)
        t0 = time.time()
        tts_cfg = dict(cfg["tts"])
        min_chars = tts_cfg.pop("min_chars", 25)
        expressive = tts_cfg.pop("expressive", False)   # opción del Speaker, no del backend
        voice = load_tts(tts_cfg)
        voice.load()
        list(voice.stream("Listo."))  # calentamiento
        out["speaker"] = Speaker(voice, min_chars=min_chars, expressive=expressive, on_audio=args.on_audio)
        log(f"lista ({time.time() - t0:.1f} s)")

    out["memory"] = None
    mcfg = cfg.get("memory") or {}
    if mcfg.get("enabled", True) and not args.sin_memoria:
        try:
            from memory import load_memory
            memory = load_memory(mcfg, ROOT)
            st = memory.start_session()
            memory.warmup()
            log(f"Memoria: {st['facts']} hechos, {st['turns']} recuerdos, {st['sessions']} sesiones previas")
            out["memory"] = memory
        except Exception as e:  # la memoria nunca debe impedir hablar con JARVIS
            log(f"[memoria desactivada] {e}")

    out["tools"] = None
    if not args.sin_herramientas:
        try:
            from memory import load_embedder
            from tools.runtime import load_tools
            embedder = out["memory"].embedder if out["memory"] else load_embedder(mcfg.get("embedder"))
            tools = load_tools(cfg, ROOT, embedder)
            if tools:
                n = tools.selector.index()
                log(f"Herramientas listas ({n} textos indexados)")
            out["tools"] = tools
        except Exception as e:
            log(f"[herramientas desactivadas] {e}")

    out["routines"] = None
    try:
        from tools.runtime import load_routines
        out["routines"] = load_routines(cfg, ROOT, out["tools"], media_opener=getattr(args, "media_opener", None),
                                        media_stopper=getattr(args, "media_stopper", None))
    except Exception as e:
        log(f"[rutinas desactivadas] {e}")
    return out


def voice_worker(loop: VoiceLoop, app: App, bus: EventBus):
    """Hilo del bucle: escribe -> run_text; micro activo -> run_turn; si no, espera texto de la web."""
    while not app.closing.is_set():
        try:
            text = app.inbox.get_nowait()
        except queue.Empty:
            text = None
        if text is None and not app.mic_on:
            try:
                text = app.inbox.get(timeout=0.2)
            except queue.Empty:
                continue
        app.new_turn()
        try:
            turn = loop.run_text(text) if text is not None else loop.run_turn()
        except STTError as e:          # el micrófono dejó de funcionar: se sigue por texto
            app.mic_ok = False
            app.set_mic(False)
            bus.publish("turn", kind="error", error=f"Micrófono: {e}")
            continue
        except Exception as e:         # nada debe tumbar la interfaz
            bus.publish("turn", kind="error", error=str(e))
            bus.publish("state", state="idle")
            continue
        bus.publish("turn", kind=turn.kind, heard=turn.heard, reply=turn.reply, tool=turn.tool,
                    error=turn.error, perceived_s=round(turn.perceived_s, 2))
        if turn.kind == "exit":
            app.closing.set()
            break
        if turn.kind not in ("silence", "asleep"):
            bus.publish("state", state="idle")


def session(cfg: dict, args, app: App, bus: EventBus) -> None:
    """Todo lo que toca SQLite (memoria, registro de herramientas) vive en ESTE hilo: carga, bucle y cierre.

    sqlite3 no permite usar una conexión desde otro hilo distinto al que la creó.
    """
    try:
        parts = load_all(cfg, args)
    except Exception as e:
        print(f"\nError: {e}")
        bus.publish("turn", kind="error", error=str(e))
        app.failed = str(e)
        app.closing.set()
        return

    stt_cfg = parts["stt_cfg"]
    mic = args.mic if args.mic is not None else stt_cfg.get("device_index")
    silence_ms = stt_cfg.get("silence_ms", 800)
    threshold = args.threshold or stt_cfg.get("threshold")
    if not threshold:
        print("Midiendo el ruido ambiente (1 s, no hables)...", end=" ", flush=True)
        try:
            threshold = calibrate_threshold(mic)
            print(f"umbral {threshold:.4f}")
        except Exception as e:
            print(f"\n[sin micrófono] {e}")
            app.mic_ok, app.mic_on, threshold = False, False, 0.015

    speaker = QuietableSpeaker(parts["speaker"]) if parts["speaker"] else None
    app.speaker = speaker
    mic_throttle = Throttle(2)   # 1 de cada 2 tramas de 30 ms: ~16 niveles por segundo
    wake = load_wake(cfg.get("wake"))
    live = {"silence_ms": silence_ms, "armed": None}   # lo que Ajustes cambia sin reiniciar

    def listen_state() -> str:
        return "armed" if wake is not None and wake.enabled and not wake.awake else "listening"

    def on_frame(frame):
        if mic_throttle():
            bus.publish("mic", level=round(rms(frame), 4))
            st = listen_state()          # la ventana de "despierto" puede vencer mientras se escucha
            if st != live["armed"]:
                live["armed"] = st
                bus.publish("state", state=st)

    def listen():
        live["armed"] = listen_state()
        bus.publish("state", state=live["armed"])
        return record_utterance(mic, threshold=threshold, silence_ms=live["silence_ms"], on_frame=on_frame,
                                should_stop=lambda: app.closing.is_set() or not app.mic_on or not app.inbox.empty())

    vcfg = cfg.get("voice") or {}
    loop = VoiceLoop(
        listen=listen, transcribe=parts["stt"].transcribe, llm=parts["llm"], speaker=speaker,
        history=[{"role": "system", "content": SYSTEM_PROMPT}], memory=parts["memory"], tools=parts["tools"],
        routines=parts["routines"], tail_ms=vcfg.get("tail_ms", 500), max_turns=vcfg.get("max_turns", 8),
        on_text=app.on_text, on_heard=app.on_heard, wake=wake)

    st = app.settings            # ajustes en vivo: cada uno sabe a qué pieza viva se aplica
    if st:
        inner = parts["speaker"]
        if inner is not None:
            st.on_change("tts.speed", lambda v: setattr(inner.backend, "speed", v))
            st.on_change("tts.expressive", lambda v: setattr(inner, "_expressive", v))
        if wake is not None:
            st.on_change("wake.enabled", lambda v: setattr(wake, "enabled", v))
            st.on_change("wake.window_s", lambda v: setattr(wake, "window_s", float(v)))
        st.on_change("stt.silence_ms", lambda v: live.__setitem__("silence_ms", v))
        st.on_change("voice.tail_ms", lambda v: setattr(loop, "tail_ms", v))
        st.on_change("voice.max_turns", lambda v: setattr(loop, "max_turns", v))
        st.on_change("llm.options.temperature", lambda v: parts["llm"].default_options.__setitem__("temperature", v))
        st.apply_all()
        bus.publish("settings", values=st.snapshot()["values"])

    used, total = gpu.vram_used_mb(), gpu.vram_total_mb()
    tools = parts["tools"]
    bus.publish("status", model=parts["llm"].model, voice=speaker is not None, memory=parts["memory"] is not None,
                tools=len(tools.selector.specs) if tools else 0, mic=app.mic_on,
                vram_free_mb=(total - used) if used is not None and total else None)
    bus.publish("mic_on", on=app.mic_on)
    bus.publish("state", state="idle")
    print('JARVIS en línea. Habla o escribe en la web ("salir" termina).')

    try:
        voice_worker(loop, app, bus)
    finally:
        if speaker:
            speaker.close()
        if parts["memory"]:
            bus.publish("state", state="saving")
            print("\nGuardando la memoria...", end=" ", flush=True)
            try:
                res = parts["memory"].close_session(parts["llm"])
                print(f"{res['nuevos']} hechos nuevos, {res['actualizados']} actualizados." if res else "listo.")
            except Exception as e:
                print(f"no se pudo ({e})")
        bus.publish("bye")


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    ucfg = cfg.get("ui") or {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=ucfg.get("port", 8090))
    ap.add_argument("--ventana", action="store_true", default=ucfg.get("window", False),
                    help="ventana propia con pywebview en vez del navegador")
    ap.add_argument("--no-abrir", action="store_true", help="no abre el navegador (entra tú a la dirección)")
    ap.add_argument("--sin-micro", action="store_true", help="empieza con el micrófono silenciado")
    ap.add_argument("--model", help="sobrescribe llm.model")
    ap.add_argument("--stt-model", help="tiny/base/small (sobrescribe stt.model)")
    ap.add_argument("--mic", type=int, help="índice del micrófono (python listen.py --list-mics)")
    ap.add_argument("--threshold", type=float, help="umbral de voz (RMS); por defecto se calibra")
    ap.add_argument("--sin-voz", action="store_true")
    ap.add_argument("--sin-memoria", action="store_true")
    ap.add_argument("--sin-herramientas", action="store_true")
    args = ap.parse_args()

    bus = EventBus()
    app = App(bus, mic_on=not args.sin_micro and ucfg.get("mic_on_start", True))
    app.failed = None
    app.settings = Settings(cfg, ROOT / ucfg.get("settings_path", "data/settings.json"))   # ya aplicado sobre cfg
    if app.settings.load_error:
        print(f"[ajustes] {app.settings.load_error}")
    args.on_audio = app.on_audio
    app.media_dir = ROOT / ((cfg.get("routines") or {}).get("iniciamos") or {}).get("folder", "video")
    if ((cfg.get("routines") or {}).get("iniciamos") or {}).get("player", "web") == "web":
        args.media_opener, args.media_stopper = app.play_media, app.stop_media

    # La web abre primero: así ves a JARVIS "despertar" mientras cargan los modelos.
    try:
        srv = make_server(bus, app, port=args.port)
    except OSError as e:
        sys.exit(f"No pude abrir el puerto {args.port} ({e}). ¿Ya hay otro jarvis_ui.py abierto? Usa --port.")
    serve_in_thread(srv)
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Interfaz en {url}")
    bus.publish("state", state="loading")
    bus.publish("status", model=(args.model or cfg["llm"]["model"]), voice=False, memory=False, tools=0,
                mic=app.mic_on, loading=True)

    window = None
    if args.ventana:
        try:
            import webview  # pywebview
            window = webview
        except ImportError:
            print("Falta pywebview (pip install pywebview); abro el navegador.")
    if window is None and not args.no_abrir:
        webbrowser.open(url)

    worker = threading.Thread(target=session, args=(cfg, args, app, bus), daemon=True, name="jarvis-session")
    worker.start()

    try:
        if window is not None:
            win = window.create_window("JARVIS", url, width=1400, height=900, min_size=(900, 640),
                                       background_color="#04080e")
            threading.Thread(target=lambda: (app.closing.wait(), worker.join(90), win.destroy()), daemon=True).start()
            window.start()          # bloquea hasta que cierras la ventana
            app.closing.set()
        else:
            while not app.closing.wait(0.5):
                pass
    except KeyboardInterrupt:
        app.closing.set()

    worker.join(timeout=90)         # el hilo guarda la memoria (el LLM resume la sesión: unos segundos)
    time.sleep(0.3)                 # que la web reciba el "bye"
    shutdown(srv)
    if app.failed:
        sys.exit(1)
    print("\nHasta luego, Dario.")


if __name__ == "__main__":
    main()
