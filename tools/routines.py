"""Rutinas por frase (Fase 6, herramienta 2): "Jarvis, estoy en casa" y (Fase 8) "Jarvis, iniciamos".

No pasa por el LLM: la frase se reconoce en Python (igual que los comandos de memoria), así es instantánea y no se
dispara por error con frases parecidas ("estoy en casa de mi tío" NO la activa). Hace tres cosas:
  1. dice «Bienvenido, señor.» + lo más urgente de UniGym (si hay) + una frase para motivar el día;
  2. cuando termina de hablar, abre el video configurado en Firefox (la URL sale de config.yaml, nunca del LLM ni de lo que
     se oyó, y solo se aceptan hosts de la lista `allowed_hosts`);
  3. deja registro en `tool_calls`.
"""
import datetime as dt
import os
import random
import shutil
import sys
import time
import subprocess
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from memory.text import strip_accents

PHRASES = (
    "Hoy no necesitas ganas, necesitas el primer paso.",
    "Lo que haces hoy es lo que tu yo de mañana va a agradecer.",
    "La constancia le gana al talento cuando el talento no es constante.",
    "Un avance pequeño hoy vale más que un plan perfecto mañana.",
    "No tienes que hacerlo todo hoy, solo lo siguiente que importa.",
    "Cada línea de código, cada página, cada serie del gym te acerca a donde quieres estar.",
    "La disciplina es hacer lo que toca incluso cuando no apetece.",
    "Empieza ahora, ajusta en el camino.",
    "Estás más cerca de lo que ayer parecía lejos.",
    "Hazlo difícil hoy para que mañana sea fácil.",
    "Tu futuro profesional se construye con las horas que nadie ve.",
    "Respira, ordena tus prioridades y ataca una a la vez.",
    "Un buen día no se espera, se arma tarea por tarea.",
    "Lo importante no es ir rápido, es no detenerse.",
    "Hoy es un buen día para mejorar un uno por ciento.",
    "El cansancio pasa, lo que dejas sin hacer se queda.",
    "Si fue fácil, aprendiste poco; si costó, estás creciendo.",
    "Confía en el proceso: estás entrenando mente y cuerpo a la vez.",
    "Haz que hoy cuente.",
    "Paso a paso también se llega lejos.",
)

# Frases completas (sin tildes, sin "jarvis"): solo estas activan la rutina.
_CASA = {
    "estoy en casa", "ya estoy en casa", "ya llegue", "ya llegue a casa", "llegue a casa", "estoy en casa ya",
    "por fin estoy en casa", "ya estoy aqui en casa", "llegue", "estoy de vuelta en casa", "ya estoy de vuelta",
}
_FILLER = {"jarvis", "oye", "hola", "senor"}


def _key(text: str) -> str:
    s = strip_accents(text or "").lower()
    s = "".join(c if c.isalnum() or c.isspace() else " " for c in s)
    return " ".join(t for t in s.split() if t not in _FILLER)


def is_home_phrase(text: str) -> bool:
    if "?" in (text or "") or "¿" in (text or ""):      # "¿estoy en casa?" es una pregunta, no el aviso
        return False
    return _key(text) in _CASA


def firefox_path() -> str | None:
    """Ruta de Firefox: PATH, o las instalaciones habituales de Windows."""
    found = shutil.which("firefox")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files"):
        if base:
            cand = os.path.join(base, "Mozilla Firefox", "firefox.exe")
            if os.path.exists(cand):
                return cand
    return None


def open_in_firefox(url: str) -> str:
    """Abre `url` en Firefox (ventana nueva). Si no hay Firefox usa el navegador predeterminado. Devuelve cuál usó."""
    exe = firefox_path()
    if exe:
        subprocess.Popen([exe, "-new-window", url])      # lista de argumentos: nada pasa por un intérprete de comandos
        return "firefox"
    webbrowser.open(url, new=1)
    return "predeterminado"


def valid_url(url: str, allowed_hosts) -> bool:
    try:
        u = urlparse(url)
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    ok = [h.lower() for h in (allowed_hosts or [])]
    return u.scheme == "https" and any(host == h or host.endswith("." + h) for h in ok)


@dataclass
class RoutineResult:
    speech: str                 # lo que JARVIS dice
    after: object               # callable: abre el video (se llama cuando JARVIS ya terminó de hablar)
    tool: str = "estoy_en_casa"
    with_speech: bool = True    # True: el video se abre a la vez que JARVIS habla; False: al terminar de hablar


class RoutineRunner:
    def __init__(self, cfg: dict | None, repo=None, audit=None, today=dt.date.today, opener=open_in_firefox,
                 rng: random.Random | None = None, sleep=time.sleep):
        cfg = cfg or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.url = cfg.get("url") or ""
        self.allowed = cfg.get("allowed_hosts") or ["youtube.com", "youtu.be"]
        self.repo, self.audit, self._today, self.opener = repo, audit, today, opener
        self.rng = rng or random.Random()
        self.with_speech = bool(cfg.get("open_with_speech", True))
        self.delay_s = float(cfg.get("open_delay_s", 1.0))   # margen extra tras la última palabra antes de abrir el video
        self._sleep = sleep
        self.last_opened = None

    def match(self, text: str) -> RoutineResult | None:
        if not self.enabled or not is_home_phrase(text):
            return None
        parts = ["Bienvenido, señor."]
        urgent = self._urgent()
        if urgent:
            parts.append(f"Lo más urgente: {urgent}.")
        parts.append(self.rng.choice(PHRASES))
        speech = " ".join(parts)
        self._log("said", text, speech)
        return RoutineResult(speech, lambda: self._open(text), with_speech=self.with_speech)

    # ------------------------------------------------------------------
    def _urgent(self) -> str:
        """La tarea pendiente más urgente (misma ordenación que tareas_pendientes), o ''."""
        if self.repo is None:
            return ""
        try:
            from .unigym.readers import tareas_pendientes
            r = tareas_pendientes(self.repo.read().state, {}, self._today())
        except Exception:
            return ""
        titles = (r.data or {}).get("titulos") or []
        return str(titles[0]) if titles else ""

    def _open(self, heard: str) -> str:
        if not self.url or not valid_url(self.url, self.allowed):
            self._log("rejected", heard, "URL no válida o no permitida en config.yaml (routines.casa.url)")
            return "sin video"
        if self.delay_s > 0 and not self.with_speech:
            self._sleep(self.delay_s)
        try:
            used = self.opener(self.url)
        except Exception as e:  # abrir el navegador nunca debe tumbar a JARVIS
            self._log("error", heard, f"no pude abrir el navegador: {e}")
            return "error"
        self.last_opened = used
        self._log("opened", heard, f"video abierto en {used}")
        return used

    def _log(self, status, heard, result):
        if self.audit:
            try:
                self.audit.record("estoy_en_casa", status, level="write", heard=heard, result=result)
            except Exception:
                pass


# --------------------------------------------------------------------------- "Jarvis, iniciamos" (Fase 8)
MEDIA_EXT = {".mp3", ".mp4", ".wav", ".m4a", ".flac", ".ogg", ".mkv", ".webm", ".mov", ".avi"}
_INICIAMOS = {"iniciamos", "ya iniciamos", "iniciemos", "comenzamos", "empezamos", "ya empezamos"}
_STOP_MEDIA = {"para la musica", "deten la musica", "detener la musica", "apaga la musica", "quita la musica",
               "para el video", "deten el video", "apaga el video", "quita el video", "para la cancion",
               "silencio la musica", "pausa la musica", "para la reproduccion"}
DEFAULT_START_SPEECH = ("Iniciando.", "Sistemas en línea.", "Todo listo, empecemos.")


def is_start_phrase(text: str) -> bool:
    if "?" in (text or "") or "¿" in (text or ""):
        return False
    return _key(text) in _INICIAMOS


def is_stop_media_phrase(text: str) -> bool:
    return _key(text) in _STOP_MEDIA


def open_media(path: str) -> str:
    """Abre el archivo con el reproductor predeterminado del sistema (lista de argumentos: nada pasa por un intérprete)."""
    if hasattr(os, "startfile"):                     # Windows
        os.startfile(path)                           # noqa: S606 - ruta de nuestra carpeta, nunca texto oído
        return "predeterminado"
    subprocess.Popen(["open" if os.uname().sysname == "Darwin" else "xdg-open", path])
    return "predeterminado"


class StartRoutine:
    """"Jarvis, iniciamos": dice una frase corta y reproduce un archivo de la carpeta `video/` (música o video).

    El archivo sale SOLO de esa carpeta (config `routines.iniciamos.folder`), con extensión de audio/video conocida;
    nunca de lo que se oyó ni del LLM. Se abre con el reproductor predeterminado de Windows.
    """

    tool = "iniciamos"

    def __init__(self, cfg: dict | None, root=".", audit=None, opener=open_media, rng: random.Random | None = None,
                 stopper=None):
        cfg = cfg or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.folder = (Path(root) / (cfg.get("folder") or "video")).resolve()
        self.pick = cfg.get("pick", "random")
        self.speech = tuple(cfg.get("speech") or DEFAULT_START_SPEECH)
        self.with_speech = bool(cfg.get("open_with_speech", True))
        self.audit, self.opener = audit, opener
        self.stopper = stopper     # callable() que para lo que suena; solo hay uno si se reproduce en la web
        self.rng = rng or random.Random()
        self.last_opened = None

    def files(self) -> list[Path]:
        try:
            items = sorted(self.folder.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return []
        out = []
        for p in items:
            try:
                ok = p.is_file() and p.suffix.lower() in MEDIA_EXT and p.resolve().is_relative_to(self.folder)
            except OSError:
                ok = False
            if ok:
                out.append(p)
        return out

    def match(self, text: str) -> RoutineResult | None:
        if self.enabled and self.stopper is not None and is_stop_media_phrase(text):
            return RoutineResult("Listo.", self.stopper, tool="iniciamos_stop", with_speech=False)
        if not self.enabled or not is_start_phrase(text):
            return None
        files = self.files()
        if not files:
            self._log("rejected", text, f"sin archivos de audio/video en {self.folder}")
            return RoutineResult("No encuentro nada para reproducir en la carpeta video.", lambda: None, tool=self.tool,
                                 with_speech=self.with_speech)
        path = files[0] if self.pick == "first" else self.rng.choice(files)
        speech = self.rng.choice(self.speech)
        self._log("said", text, speech)
        return RoutineResult(speech, lambda: self._open(path, text), tool=self.tool, with_speech=self.with_speech)

    def _open(self, path: Path, heard: str) -> str:
        try:
            used = self.opener(str(path))
        except Exception as e:       # abrir el reproductor nunca debe tumbar a JARVIS
            self._log("error", heard, f"no pude abrir {path.name}: {e}")
            return "error"
        self.last_opened = path.name
        self._log("opened", heard, f"reproduciendo {path.name}")
        return used

    def _log(self, status, heard, result):
        if self.audit:
            try:
                self.audit.record(self.tool, status, level="write", heard=heard, result=result)
            except Exception:
                pass


class RoutineSet:
    """Varias rutinas por frase: la primera que reconoce la frase responde."""

    def __init__(self, runners):
        self.runners = [r for r in runners if r is not None]

    def match(self, text: str):
        for r in self.runners:
            res = r.match(text)
            if res is not None:
                return res
        return None


# --------------------------------------------------------------------------- "Jarvis, abre estudios" (Fase 8)
class SitesRoutine:
    """Frase -> abre una lista de páginas en Firefox (una ventana cada una). Se define en config.yaml (`routines.abrir`).

    Las páginas salen SOLO de config.yaml (https obligatorio), nunca de lo que se oyó ni del LLM.
    """

    def __init__(self, cfg: dict, audit=None, opener=open_in_firefox, sleep=time.sleep, gap_s: float = 0.6,
                 placer=None):
        self.name = str(cfg.get("name") or "abrir")
        self.tool = f"abrir_{self.name}"
        self.enabled = bool(cfg.get("enabled", True))
        self.phrases = {_key(p) for p in (cfg.get("phrases") or []) if _key(p)}
        self.sites = []          # [(url, monitor | None)]: cada entrada es "https://..." o {url:, monitor: 1|2|...}
        for item in cfg.get("urls") or []:
            url, mon = (item, None) if isinstance(item, str) else (item.get("url"), item.get("monitor")) \
                if isinstance(item, dict) else (None, None)
            if isinstance(url, str) and urlparse(url).scheme == "https":
                self.sites.append((url, mon))
        self.urls = [u for u, _ in self.sites]
        self.speech = cfg.get("speech") or "Abriendo."
        self.audit, self.opener, self._sleep, self.gap_s = audit, opener, sleep, gap_s
        self.placer = placer     # (url, monitor, opener) -> bool; por defecto, mover la ventana en Windows
        self.with_speech = bool(cfg.get("open_with_speech", True))
        self.last_opened: list[str] = []

    def match(self, text: str) -> RoutineResult | None:
        if not self.enabled or not self.urls or "?" in (text or "") or "¿" in (text or ""):
            return None
        if _key(text) not in self.phrases:
            return None
        self._log("said", text, self.speech)
        return RoutineResult(self.speech, lambda: self._open(text), tool=self.tool, with_speech=self.with_speech)

    def _open(self, heard: str) -> list[str]:
        opened = []
        placer = self.placer
        if placer is None and sys.platform == "win32":
            from .winplace import open_on_monitor as placer
        for i, (url, monitor) in enumerate(self.sites):
            if i:
                self._sleep(self.gap_s)          # que Firefox termine de abrir la anterior
            try:
                if monitor and placer is not None:
                    placer(url, monitor, self.opener)
                else:
                    self.opener(url)
                opened.append(url)
            except Exception as e:               # una página que falla no impide abrir las demás
                self._log("error", heard, f"no pude abrir {urlparse(url).hostname}: {e}")
        self.last_opened = opened
        self._log("opened", heard, f"{len(opened)} de {len(self.urls)} páginas abiertas")
        return opened

    def _log(self, status, heard, result):
        if self.audit:
            try:
                self.audit.record(self.tool, status, level="write", heard=heard, result=result)
            except Exception:
                pass
