"""¿Vale la pena ofrecer herramientas en este turno?

El parecido por embeddings no separa un «hola» de una pregunta sobre sus estudios (Fase 6: sin umbral limpio),
así que antes se exige una palabra del tema, el nombre de un curso o que se venga hablando de uno.
"""
import re

from memory.text import strip_accents

_TOPIC = re.compile(
    r"\b(tareas?|pendientes?|entreg\w+|notas?|promedio\w*|ponderado|ppa|ppp|record|ranking|merito|carrera|ciclo|"
    r"cursos?|clases?|horario|agenda|examen\w*|parcial\w*|final|evaluacion\w*|eva|practica\w*|laboratorio\w*|"
    r"proyecto\w*|temas|silabo|habitos?|racha|aprob\w+|jal\w+|saco|saque|sacara|necesito|estudi\w+)\b"
    r"|\bque tengo (hoy|manana|el )|\bcomo (voy|me va|ando)\b")


def about_studies(text: str, courses=()) -> bool:
    said = strip_accents(text or "").lower()
    if _TOPIC.search(said):
        return True
    words = set(re.findall(r"[a-z0-9]+", said))
    for name in courses:
        parts = [w for w in re.findall(r"[a-z0-9]+", strip_accents(name).lower()) if len(w) >= 5]
        if words & set(parts):
            return True
    return False
