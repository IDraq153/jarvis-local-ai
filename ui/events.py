"""Bus de eventos de la interfaz (Fase 7): el bucle de voz publica, la web escucha por SSE.

Cada evento es un dict JSON con `type` y sus datos:

    state   {"state": "idle" | "listening" | "armed" | "thinking" | "speaking" | "saving"}   armed = esperando "Jarvis"
    mic     {"level": rms}                      nivel del micrófono (~16 por segundo)
    speak   {"frame_ms": 20, "env": [rms...]}   envolvente del audio que va a sonar (un trozo de Kokoro)
    heard   {"text": "..."}                     lo que JARVIS te entendió
    token   {"text": "..."}                     un trozo de la respuesta mientras se escribe
    turn    {"kind", "heard", "reply", "tool", "perceived_s", ...}   fin del turno
    status  {"model", "voice", "memory", "tools", "mic", "vram_free_mb"}
    mic_on  {"on": bool}                        micrófono activado / silenciado desde la web
    settings {"values": {...}}                  ajustes vigentes (Fase 8); también en GET /api/settings
    bye     {}                                  JARVIS se apaga

Publicar nunca bloquea al bucle de voz: si una pestaña no lee, se descartan sus eventos más antiguos.
"""
import queue
import threading
import time

import numpy as np

STICKY = ("status", "state", "mic_on", "settings")   # los recibe también quien se conecta tarde


class EventBus:
    def __init__(self, maxsize: int = 400):
        self._subs: set[queue.Queue] = set()
        self._lock = threading.Lock()
        self._maxsize = maxsize
        self._sticky: dict[str, dict] = {}

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(self._maxsize)
        with self._lock:
            for ev in self._sticky.values():
                q.put_nowait(ev)
            self._subs.add(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            self._subs.discard(q)

    @property
    def listeners(self) -> int:
        with self._lock:
            return len(self._subs)

    def last(self, kind: str) -> dict | None:
        with self._lock:
            return self._sticky.get(kind)

    def publish(self, type_: str, /, **data) -> dict:
        ev = {"type": type_, "t": round(time.time(), 3), **data}   # `/`: los datos pueden llevar "kind"
        with self._lock:
            if type_ in STICKY:
                self._sticky[type_] = ev
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(ev)
            except queue.Full:   # pestaña lenta: se pierde lo más viejo, nunca se frena la voz
                try:
                    q.get_nowait()
                    q.put_nowait(ev)
                except (queue.Empty, queue.Full):
                    pass
        return ev


def envelope(samples, sample_rate: int, frame_ms: int = 20) -> list[float]:
    """RMS por tramas de `frame_ms`: lo que la web usa para mover el orbe al ritmo de la voz."""
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    n = max(1, int(sample_rate * frame_ms / 1000))
    if x.size == 0 or sample_rate <= 0:
        return []
    pad = (-x.size) % n
    if pad:
        x = np.concatenate([x, np.zeros(pad, dtype=np.float32)])
    frames = x.reshape(-1, n).astype(np.float64)
    return [round(float(v), 4) for v in np.sqrt(np.mean(frames * frames, axis=1))]


class Throttle:
    """Deja pasar 1 de cada `every` llamadas (el micrófono da 33 tramas/s; la web no necesita tantas)."""

    def __init__(self, every: int = 2):
        self.every, self._n = max(1, every), 0

    def __call__(self) -> bool:
        self._n += 1
        if self._n >= self.every:
            self._n = 0
            return True
        return False
