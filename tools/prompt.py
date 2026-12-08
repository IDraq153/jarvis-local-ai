"""Texto que se añade al prompt de sistema cuando hay herramientas disponibles en el turno."""
import datetime as dt

_DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]

TOOL_GUIDE = (
    "Herramientas: son la única fuente de los datos de estudios de Dario (tareas, horario, cursos, notas, "
    "evaluaciones, hábitos, récord). Si la frase pide consultar o cambiar algo de eso, LLAMA la herramienta "
    "antes de escribir nada, pasando sus palabras tal cual (\"viernes\", \"EDA 2\"). Si falta un dato, llámala "
    "igual: ella lo pregunta. Si Dario cuenta algo que hizo (\"ya terminé el informe\"), llámala para registrarlo. "
    "\"¿Cómo voy en un curso?\" es notas_curso; \"temas del examen\" es temas_examen. No preguntes tú "
    "\"¿agrego...?\" ni digas que guardaste algo. Si la frase no trata de sus datos, responde sin herramientas. "
    "Hoy es {hoy}.")


def today_label(today: dt.date | None = None) -> str:
    d = today or dt.date.today()
    return f"{_DIAS[d.weekday()]} {d.isoformat()}"


def tool_guide(today: dt.date | None = None) -> str:
    return TOOL_GUIDE.format(hoy=today_label(today))
