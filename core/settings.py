"""Ajustes editables desde la interfaz (Fase 8): velocidad de la voz, activación, pausas, temperatura...

Los cambios se aplican EN VIVO (sin reiniciar) y se guardan en `data/settings.json` (ignorado por git). Ese archivo
solo guarda lo que Dario cambió y se aplica ENCIMA de config.yaml al arrancar; config.yaml conserva sus comentarios y
sus valores por defecto, y "Restablecer" simplemente borra el archivo.
"""
import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Spec:
    key: str               # ruta en config.yaml, p. ej. "tts.speed"
    kind: str              # "float" | "int" | "bool"
    label: str
    section: str
    lo: float = 0
    hi: float = 0
    step: float = 1
    unit: str = ""
    hint: str = ""


SPECS: tuple[Spec, ...] = (
    Spec("tts.speed", "float", "Velocidad de la voz", "Voz", 0.7, 1.8, 0.05, "×", "1.0 normal · 1.3 es tu ajuste actual"),
    Spec("tts.expressive", "bool", "Voz animada", "Voz", hint="Signos «!» en frases cortas alegres: más ánimo"),
    Spec("ui.audio_delay_ms", "int", "Retraso del orbe", "Voz", 0, 600, 10, "ms", "Si el orbe se mueve antes o después del sonido"),
    Spec("wake.enabled", "bool", "Palabra de activación", "Oído", hint='Solo atiende si dices «Jarvis»'),
    Spec("wake.window_s", "int", "Sigue despierto", "Oído", 5, 120, 5, "s", "Tiempo que atiende sin repetir «Jarvis»"),
    Spec("stt.silence_ms", "int", "Pausa para cerrar la frase", "Oído", 300, 2000, 50, "ms", "Menos = responde antes, pero puede cortarte"),
    Spec("voice.tail_ms", "int", "Espera tras hablar", "Oído", 0, 2000, 50, "ms", "Anti-eco: micrófono cerrado este tiempo extra"),
    Spec("llm.options.temperature", "float", "Creatividad", "Cerebro", 0.0, 1.5, 0.05, "", "Bajo = más serio y exacto · alto = más variado"),
    Spec("voice.max_turns", "int", "Memoria de la charla", "Cerebro", 1, 20, 1, "turnos", "Intercambios que recuerda en la conversación"),
)
BY_KEY = {s.key: s for s in SPECS}


def get_path(cfg: dict, key: str, default=None):
    cur = cfg
    for part in key.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def set_path(cfg: dict, key: str, value) -> None:
    parts = key.split(".")
    cur = cfg
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = cur[part] = {}
        cur = nxt
    cur[parts[-1]] = value


def coerce(spec: Spec, value):
    """Valida y ajusta al rango. Lanza ValueError si el tipo no es el esperado."""
    if spec.kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{spec.key} debe ser true o false")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{spec.key} debe ser un número")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{spec.key} no es un número válido")
    v = min(max(float(value), spec.lo), spec.hi)
    if spec.kind == "int":
        return int(round(v))
    return round(round(v / spec.step) * spec.step, 4)


class Settings:
    """Valores actuales + los de fábrica (config.yaml) + enlaces para aplicarlos en vivo."""

    def __init__(self, cfg: dict, path: Path | str):
        self.cfg = cfg
        self.path = Path(path)
        self.defaults: dict = {}
        self.values: dict = {}
        self._appliers: dict[str, list] = {}
        self._lock = threading.Lock()
        self.load_error = ""
        self._load()

    def _default_from_cfg(self):
        for s in SPECS:
            v = get_path(self.cfg, s.key)
            if v is None:
                v = {"bool": False, "int": int(s.lo), "float": s.lo}[s.kind]
            try:
                self.defaults[s.key] = coerce(s, v)
            except ValueError:
                self.defaults[s.key] = v
        self.values = dict(self.defaults)

    def _load(self) -> None:
        """Lee el archivo y lo aplica sobre `cfg` (antes de que se carguen los modelos)."""
        self._default_from_cfg()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            if not isinstance(raw, dict):
                raise ValueError("se esperaba un objeto JSON")
        except (OSError, ValueError) as e:      # un archivo roto nunca impide arrancar
            self.load_error = f"settings.json ignorado: {e}"
            raw = {}
        for key, val in raw.items():
            spec = BY_KEY.get(key)
            if spec is None:
                continue
            try:
                self.values[key] = coerce(spec, val)
            except ValueError:
                continue
            set_path(self.cfg, key, self.values[key])

    # ------------------------------------------------------------------ API
    def on_change(self, key: str, fn) -> None:
        """Registra qué hacer cuando `key` cambia (fn(valor)); se llama también una vez con el valor actual."""
        self._appliers.setdefault(key, []).append(fn)

    def apply_all(self) -> None:
        for key, fns in self._appliers.items():
            for fn in fns:
                self._safe(fn, self.values[key])

    @staticmethod
    def _safe(fn, value) -> None:
        try:
            fn(value)
        except Exception:        # un ajuste que falla no debe tumbar a JARVIS
            pass

    def update(self, changes: dict) -> dict:
        if not isinstance(changes, dict) or not changes:
            raise ValueError("no hay cambios")
        clean = {}
        for key, val in changes.items():
            spec = BY_KEY.get(key)
            if spec is None:
                raise ValueError(f"ajuste desconocido: {key}")
            clean[key] = coerce(spec, val)
        with self._lock:
            for key, val in clean.items():
                self.values[key] = val
                set_path(self.cfg, key, val)
            self._save()
        for key, val in clean.items():
            for fn in self._appliers.get(key, []):
                self._safe(fn, val)
        return self.snapshot()

    def reset(self) -> dict:
        with self._lock:
            self.values = dict(self.defaults)
            for key, val in self.values.items():
                set_path(self.cfg, key, val)
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
        self.apply_all()
        return self.snapshot()

    def snapshot(self) -> dict:
        """Lo que la web necesita para dibujar el panel."""
        return {
            "values": dict(self.values),
            "defaults": dict(self.defaults),
            "specs": [{"key": s.key, "kind": s.kind, "label": s.label, "section": s.section, "min": s.lo,
                       "max": s.hi, "step": s.step, "unit": s.unit, "hint": s.hint} for s in SPECS],
        }

    def _save(self) -> None:
        changed = {k: v for k, v in self.values.items() if v != self.defaults.get(k)}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(changed, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass
