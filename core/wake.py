"""Palabra de activación (Fase 8): JARVIS solo atiende cuando oye su nombre.

Sin dependencias nuevas ni VRAM: cada frase que oye el micrófono ya se transcribe con faster-whisper; aquí solo se
mira si trae "Jarvis" (con tolerancia a errores de oído: "Yarvis", "Harvis", "Jarvi"...). Lo demás se descarta
sin guardarlo, sin mostrarlo y sin pasar por el LLM.

Ciclo:
  dormido  --"Jarvis, ¿qué tengo hoy?"-->  atiende esa orden y se queda DESPIERTO `window_s` segundos
  despierto --cualquier frase-->            la atiende sin repetir el nombre (y renueva la ventana)
  despierto --pasa `window_s` sin hablar--> vuelve a dormir
  "Jarvis" a secas  ->  responde "Dime." y queda despierto

La ventana empieza cuando JARVIS TERMINA de hablar (`touch`), así una pregunta suya ("¿Lo guardo?") se contesta
con un "sí" sin volver a nombrarlo.
"""
import difflib
import re
import time
from dataclasses import dataclass

from stt.metrics import normalize

DEFAULT_WORDS = ("jarvis",)
DEFAULT_ACKS = ("Dime.", "¿Sí?", "Aquí estoy.")
_WORD = re.compile(r"\w+", re.UNICODE)
_LEAD = " \t\r\n,.;:¡!-–—…"       # puntuación que sobra al principio (la "¿" de una pregunta se conserva)
_TAIL = " \t\r\n,.;:!-–—…"          # y al final (el "?" se conserva)
FILLERS = {"oye", "ey", "eh", "hey", "hola", "ok", "okay", "buenas", "vamos", "atencion"}   # "Oye, Jarvis" = solo el nombre


@dataclass
class WakeResult:
    action: str          # "ignore" (dormido, no lo llamaron) | "ack" (solo dijo "Jarvis") | "accept" (hay orden)
    text: str = ""       # la orden sin el nombre (action == "accept")
    ack: str = ""        # lo que se responde (action == "ack")


class WakeGate:
    def __init__(self, words=DEFAULT_WORDS, window_s: float = 30.0, acks=DEFAULT_ACKS, enabled: bool = True,
                 min_ratio: float = 0.78, head_words: int = 4, tail_words: int = 2, clock=time.monotonic):
        self.words = [w for w in (_key(x) for x in words) if w]
        self.window_s = float(window_s)
        self.acks = list(acks) or ["Dime."]
        self.enabled = enabled
        self.min_ratio = min_ratio
        self.head_words, self.tail_words = head_words, tail_words
        self._clock = clock
        self._until = 0.0
        self._ack_i = 0

    @property
    def awake(self) -> bool:
        return (not self.enabled) or self._clock() < self._until

    def touch(self) -> None:
        """Renueva la ventana (se llama cuando JARVIS acaba de hablar)."""
        self._until = self._clock() + self.window_s

    def sleep(self) -> None:
        self._until = 0.0

    def check(self, text: str) -> WakeResult:
        if not self.enabled:
            return WakeResult("accept", text.strip())
        rest = self._strip_name(text)
        if rest is None:                      # no dijo "Jarvis"
            return WakeResult("accept", text.strip()) if self.awake else WakeResult("ignore")
        if all(w in FILLERS for w in normalize(rest)):   # solo "Jarvis" (o "oye, Jarvis")
            self.touch()
            ack = self.acks[self._ack_i % len(self.acks)]
            self._ack_i += 1
            return WakeResult("ack", ack=ack)
        return WakeResult("accept", rest)

    def matches(self, word: str) -> bool:
        k = _key(word)
        return len(k) >= 4 and any(difflib.SequenceMatcher(None, k, w).ratio() >= self.min_ratio for w in self.words)

    def _strip_name(self, text: str) -> str | None:
        """El texto sin el nombre, o None si el nombre no aparece (al principio o al final de la frase)."""
        spans = [(m.start(), m.end(), m.group()) for m in _WORD.finditer(text)]
        n = len(spans)
        order = list(range(min(self.head_words, n))) + [i for i in range(max(0, n - self.tail_words), n)
                                                         if i >= self.head_words]
        for i in order:
            s, e, w = spans[i]
            if self.matches(w):
                rest = re.sub(r"\s+", " ", text[:s] + " " + text[e:])
                return rest.lstrip(_LEAD).rstrip(_TAIL)
        return None


def _key(word: str) -> str:
    return "".join(normalize(word))


def load_wake(cfg: dict | None, clock=time.monotonic) -> WakeGate | None:
    """WakeGate desde la sección `wake:` de config.yaml (None si no existe)."""
    if not cfg:
        return None
    return WakeGate(words=cfg.get("words") or DEFAULT_WORDS, window_s=cfg.get("window_s", 30),
                    acks=cfg.get("acks") or DEFAULT_ACKS, enabled=bool(cfg.get("enabled", True)), clock=clock)
