"""Un turno de conversación por texto: órdenes, memoria, herramientas o LLM.

No imprime ni lee del teclado: recibe el LLM, la memoria y las herramientas por inyección,
así lo usan igual `chat.py`, las pruebas y (Fase 2) el servidor web.
"""
import time
from dataclasses import dataclass, field

from core.phrasing import rephrase
from llm import LLMError, ToolCall
from memory.text import words
from tools.runtime import NOT_FROM_DATA, NOT_SAVED, claims_unbacked_write, invents_data, known_context
from tools.unigym.readers import READERS

EXIT_PHRASES = {"salir", "adios", "hasta luego", "apagate", "apagate jarvis", "jarvis salir"}
RESET_PHRASES = {"reinicia", "reiniciar", "olvida todo", "nueva conversacion", "jarvis reinicia"}
EMPTY_REPLY = "No te entendí bien. ¿Me lo repites?"


def parse_command(text: str) -> str | None:
    """'exit' / 'reset' si toda la frase es una orden de control; si no, None."""
    key = " ".join(words(text))
    if key in EXIT_PHRASES:
        return "exit"
    if key in RESET_PHRASES:
        return "reset"
    return None


def trim_history(history: list[dict], max_turns: int) -> list[dict]:
    """Prompt de sistema + los últimos `max_turns` intercambios previos (+ la pregunta pendiente).

    El LLM tiene un contexto limitado (num_ctx): en una charla larga hay que olvidar lo más antiguo.
    """
    n = 2 * max_turns + (1 if history and history[-1]["role"] == "user" else 0)
    if max_turns <= 0 or len(history) <= 1 + n:
        return history
    tail = history[-n:]
    while tail and tail[0]["role"] != "user":
        tail = tail[1:]
    return history[:1] + tail


@dataclass
class Turn:
    kind: str                    # "reply" | "memory" | "tool" | "silence" | "exit" | "reset" | "error"
    reply: str = ""
    llm_first_token_s: float = 0.0
    error: str = ""
    tool: str = ""               # herramienta usada ("" si ninguna); kind == "tool"
    tool_select_s: float = 0.0   # tiempo de elegir herramientas con embeddings


@dataclass
class Conversation:
    llm: object                  # LLMBackend
    history: list = field(default_factory=list)
    max_turns: int = 8
    on_text: object = None       # callback(str) con cada trozo de la respuesta
    memory: object | None = None  # memory.Memory o None: sin memoria a largo plazo
    tools: object | None = None   # tools.runtime.ToolRuntime o None: sin herramientas
    chat_options: dict = field(default_factory=dict)  # opciones del LLM solo para charla (sin herramientas)

    def _emit(self, text: str) -> None:
        if self.on_text:
            self.on_text(text)

    def _say(self, question: str, out) -> str:
        """Texto final de una herramienta: las consultas las redacta la IA; escrituras y preguntas van literales."""
        if getattr(self.tools, "reply_mode", "") == "llm" and out.kind == "answer" and out.ok \
                and out.tool in READERS:
            return rephrase(self.llm, question, out.text) or out.text
        return out.text

    def _keep(self, said: str, template: str) -> None:
        """Lo que la IA redactó entra al historial, para que la charla siga sobre lo que Dario leyó."""
        if said != template and self.history and self.history[-1].get("role") == "tool":
            self.history.append({"role": "assistant", "content": said})

    def send(self, text: str) -> Turn:
        text = (text or "").strip()
        if not text:
            return Turn("silence")
        cmd = parse_command(text)
        if cmd == "exit":
            return Turn("exit")
        if cmd == "reset":
            del self.history[1:]
            self._emit("Conversación reiniciada.")
            return Turn("reset", reply="Conversación reiniciada.")

        prefix = ""
        if self.tools:  # ¿hay una escritura esperando "sí"? Se resuelve antes que todo lo demás
            pre = self.tools.before(text)
            if pre.outcome is not None:
                said = self._say(text, pre.outcome)
                self._emit(said)
                self.tools.remember_direct(self.history, text, pre.outcome)
                self._keep(said, pre.outcome.text)
                return Turn("tool", reply=said, tool=pre.outcome.tool)
            prefix = pre.prefix
        if self.memory:  # "recuerda que...", "olvida lo de...", "qué sabes de mí": no pasan por el LLM
            answer = self.memory.handle_command(text)
            if answer is not None:
                answer = (prefix + " " + answer).strip()
                self._emit(answer)
                return Turn("memory", reply=answer)
        self.history.append({"role": "user", "content": text})
        messages = trim_history(self.history, self.max_turns)
        if self.memory:  # añade al prompt de sistema lo recordado (el historial no se toca)
            messages = self.memory.augment(messages, text)
        schemas, select_s = None, 0.0
        if self.tools:  # elige las herramientas más parecidas y añade la guía al prompt de sistema
            messages, schemas = self.tools.prepare(messages, text)
            select_s = self.tools.last_select_s
        reply, ttft, t_llm, call = "", None, time.perf_counter(), None
        if prefix:  # "Descarté lo que estaba pendiente." antes de atender la orden nueva
            self._emit(prefix + " ")
            reply = prefix + " "
        try:
            events = self.llm.stream_events(messages, tools=schemas) if schemas else self.llm.stream(messages, **self.chat_options)
            for chunk in events:
                if ttft is None:
                    ttft = time.perf_counter() - t_llm
                if isinstance(chunk, ToolCall):
                    call = call or chunk  # una herramienta por turno
                    continue
                self._emit(chunk)
                reply += chunk
        except LLMError as e:
            self.history.pop()
            return Turn("error", error=str(e))
        ttft = ttft or 0.0
        if call is None and not reply.replace(prefix, "").strip():   # el LLM no dijo nada: mejor pedir que repita
            reply = (reply + EMPTY_REPLY).strip()
            self._emit(EMPTY_REPLY)
        if call is not None:  # el LLM eligió una herramienta: Python responde (exacto) o pide confirmación
            out = self.tools.execute(call, text)
            said = self._say(text, out)
            self._emit(("\n" if reply.strip() and not prefix else "") + said)
            reply = (prefix + " " + said).strip() if prefix else said
            self.tools.remember(self.history, call, out)   # ver ToolRuntime.remember: no se guardan preguntas ni confirmaciones
            self._keep(said, out.text)
            return Turn("tool", reply=reply, llm_first_token_s=ttft, tool=call.name, tool_select_s=select_s)
        if self.tools:
            self.tools.plain_turn()
        warn = NOT_SAVED if (schemas and self.tools and claims_unbacked_write(reply)) else \
            NOT_FROM_DATA if (self.tools and invents_data(reply, known_context(text, self.history))) else ""
        if warn:   # dijo que guardó algo, o dio notas/promedios, sin usar ninguna herramienta
            reply += warn
            self._emit(warn)
            self.history.pop()   # una respuesta falsa no entra al historial: el LLM la imitaría después
        else:
            self.history.append({"role": "assistant", "content": reply})
            if self.memory:
                self.memory.record_turn(text, reply)
        return Turn("reply", reply=reply, llm_first_token_s=ttft, tool_select_s=select_s)
