"""Interfaz de JARVIS (Fase 7): bus de eventos, servidor local (SSE) y la web en ui/web."""
from .events import EventBus, Throttle, envelope

__all__ = ["EventBus", "Throttle", "envelope"]
