"""La IA redacta la respuesta de una consulta; los datos los sigue poniendo Python.

Si el texto del modelo trae un número que no está en los datos ni en la pregunta, se descarta
y se usa la plantilla exacta.
"""
import re

from llm import LLMError
from tools.prompt import today_label

PROMPT = ("Eres el asistente de Dario y le respondes en español, hablándole de tú. Contesta SU pregunta como en una "
          "conversación, con tus palabras y empezando por lo que le importa; no repitas los datos como un informe. "
          "Si hay varias cosas, usa una lista corta y ordenada. Señala lo urgente o lo que va bien solo si se ve en los datos. "
          "Usa únicamente los DATOS: copia números, nombres, horas y aulas tal cual, sin calcular ni añadir nada. "
          "Sin saludos ni ofertas al final. Hoy es {hoy}.")
MAX_DATA_CHARS = 900     # listas largas (temas, plan de estudio) se muestran tal cual: resumirlas perdería datos


def _numbers(text: str) -> set[float]:
    text = re.sub(r"(?m)^\s*\d+[.)]\s", " ", text or "")           # la numeración de una lista no es un dato
    return {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def rephrase(llm, question: str, data: str) -> str | None:
    """Respuesta redactada, o None si hay que usar la plantilla."""
    if len(data) > MAX_DATA_CHARS or "¿" in data or "\n" in data:  # preguntas y listas ya armadas, literales
        return None
    hoy = today_label()
    messages = [{"role": "system", "content": PROMPT.format(hoy=hoy)},
                {"role": "user", "content": f"Pregunta: {question}\n\nDATOS: {data}"}]
    try:
        reply = "".join(llm.stream(messages)).strip()
    except LLMError:
        return None
    if not reply or _numbers(reply) - _numbers(f"{data} {question} {hoy}"):
        return None
    return reply
