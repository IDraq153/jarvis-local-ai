"""Rutas claras resueltas en Python, sin LLM (Fase 2 de la IA local).

qwen3.5:4b falla sobre todo por NO llamar la herramienta; lo inequívoco no se le pregunta.
`route(frase, cursos, hoy)` devuelve (herramienta, argumentos) o None (decide el LLM).
Las escrituras siguen pidiendo confirmación antes de guardar.
"""
import re

from memory.text import strip_accents

from .dates import find_date_phrase

_DIA = r"(?:hoy|manana|pasado manana|(?:el |este |esta )?(?:lunes|martes|miercoles|jueves|viernes|sabado|domingo))"
_AGENDA = re.compile(rf"^(?:dime |y )?(?:que (?:tengo|hay)(?: programado)?(?: para)?|que clases tengo|mi agenda(?: de| para)?) +{_DIA}$"
                     rf"|^(?:tengo (?:algo|clases?)(?: programad[oa])?(?: para)?) +{_DIA}$")
_SEMANA = re.compile(r"^(?:dime |y )?(?:que (?:tengo|hay)|que clases tengo|mi agenda|mis clases)(?: de| en| para)?"
                     r" (?:la |esta |toda la )?semana$")
_CICLO = re.compile(r"^(?:y )?(?:como|que tal)(?: me)? (?:va|fue|voy en|me fue en)?(?: en)? ?(?:este|mi) ciclo$")
_PENDIENTES = re.compile(r"^(?:dime |y )?(?:que|cuales)(?: son)?(?: mis)? (?:tareas|pendientes)\b(?!.*\b(?:agrega|crea|marca)\b)"
                         r"|^(?:dime )?mis (?:tareas|pendientes)\b|^que me falta (?:por )?entregar\b")
_PROXIMAS = re.compile(r"^(?:dime |y )?(?:que|cuales)(?: son)?(?: mis)?(?: proxim[oa]s)? (?:evaluaciones|examenes)\b"
                       r".*\b(?:acercan|vienen|pronto|proxim\w*|faltan)\b|^(?:dime )?mis proxim[oa]s (?:evaluaciones|examenes)\b")
_NECESITA = re.compile(r"\b(?:cuanto|que nota)\b.*\b(?:necesito|me hace falta|me falta|debo sacar|tengo que sacar)\b"
                       r"|\b(?:necesito|me hace falta)\b.*\bnota\b")
_META = re.compile(r"\b(?:llegar a|para sacar|sacar|quiero|para un|para tener|terminar con|acabar con)\s+(?:un\s+)?(\d{1,2}(?:[.,]\d+)?)\b")
_CREAR = re.compile(r"^(?:agrega|agregar|anade|crea|crear|pon|anota|apunta)(?:me)? (?:una |la )?(?:nueva )?tarea\b"
                    r"|^(?:anota|apunta) que tengo que "
                    r"|^recuerdame (?=(?:entregar|estudiar|hacer|terminar|presentar|enviar|repasar|subir)\b)")
_DIA_MES = re.compile(r"\b(?:para )?el (\d{1,2})$")


def _clean(text: str) -> str:
    """minúsculas, sin tildes ni signos, sin «jarvis» ni «por favor»; conserva los espacios para recortar."""
    s = strip_accents(text or "").lower()
    s = re.sub(r"[¿?¡!\"«»]|[.,;:](?!\d)", " ", s)
    s = re.sub(r"\b(?:jarvis|por favor|oye)\b", " ", s)
    return " ".join(s.split())


def _create(text: str, said: str, course: str | None, today) -> tuple:
    """Título = lo dicho tras el verbo, sin la fecha ni el curso. Si queda vacío, la herramienta lo pregunta."""
    rest = _CREAR.sub("", said).strip()
    fecha = find_date_phrase(rest, today)
    if fecha:
        rest = re.sub(rf"\b(?:para (?:el )?|el )?{re.escape(fecha)}\b", " ", rest)
    else:
        m = _DIA_MES.search(rest)
        if m:
            fecha, rest = m.group(1), rest[:m.start()]
    rest = " ".join(rest.split())
    words = " ".join((text or "").split()).strip(" .!?¿¡")
    # recupera tildes y mayúsculas del texto original cuando el título es un tramo literal
    start = strip_accents(words).lower().find(rest) if rest else -1
    title = words[start:start + len(rest)] if start >= 0 else rest
    args = {"titulo": title}
    if re.fullmatch(r"(?:de|del|para)(?: el)?(?: curso)?(?: de)? [\w ]{1,40}", rest) and course:
        args["titulo"] = ""                      # «una tarea de EDA2»: eso es el curso, no el título
    if fecha:
        args["fecha"] = fecha
    if course:
        args["curso"] = course
    return "crear_tarea", args


def route(text: str, courses: list[str], today) -> tuple | None:
    """`courses`: nombres de los cursos que la frase menciona (los calcula el ejecutor)."""
    said = _clean(text)
    if not said or len(said.split()) > 22:
        return None
    course = courses[0] if len(courses) == 1 else None
    extra = {"curso": course} if course else {}
    if _CREAR.search(said):
        return _create(text, said, course, today)
    if _NECESITA.search(said) and not re.search(r"\bsi saco\b", said):
        if not course:
            return None
        meta = _META.search(said)
        return "nota_necesaria", dict(extra, **({"meta": meta.group(1).replace(",", ".")} if meta else {}))
    if _SEMANA.search(said):
        return "consultar_agenda", {"semana": True}
    if _CICLO.search(said):
        return "record_academico", {"_ultimo": True}
    if _AGENDA.search(said):
        fecha = find_date_phrase(said, today)
        return "consultar_agenda", ({"fecha": fecha} if fecha else {})
    if _PENDIENTES.search(said):
        return "tareas_pendientes", extra
    if _PROXIMAS.search(said):
        return "evaluaciones_proximas", extra
    return None
