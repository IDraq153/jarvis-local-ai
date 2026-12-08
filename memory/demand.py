"""Memoria bajo demanda: solo se busca cuando la frase habla de Dario o de algo ya conversado."""
import re

from .text import strip_accents

_NEEDS = re.compile(
    r"\b(recuerdas|te acuerdas|acuerdate|sabes (de|sobre) mi|sobre mi|te (dije|conte|comente|pedi)|"
    r"la otra vez|el otro dia|la vez pasada|para mi|mi|mis|yo|conmigo|soy|tengo|"
    r"me (gusta\w*|conviene|recomiendas|llamo|sirve))\b")


def needs_memory(text: str) -> bool:
    return bool(_NEEDS.search(strip_accents(text or "").lower()))
