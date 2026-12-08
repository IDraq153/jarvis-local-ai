"""Lo que sabe hacer el servidor, sin HTTP: chatear, delegar una tarea y consultar Uni Tracker.

Un solo candado alrededor del modelo (hay una GPU) y de la memoria. Cada conversación tiene su propio
estado de herramientas, para que un «sí» confirme solo lo que se propuso en esa conversación.
La Fase 2.5 (MCP) usa `ask` y `run_tool`, que no guardan nada.
"""
import threading
from pathlib import Path

from core.conversation import Conversation
from core.persona import SYSTEM_PROMPT
from memory.commands import parse_memory_command
from tools.gate import about_studies
from tools.runtime import ToolRuntime
from tools.unigym.confirm import ConfirmationGate
from tools.unigym.executor import UniGymTools
from tools.unigym.specs import ACTIVE_SPECS
from tools.base import READ

TASK_PROMPT = ("Cumple la tarea pedida usando solo la información dada. Responde en español, directo, "
               "sin saludos ni ofertas. Si falta información, dilo en lugar de inventar.")
MAX_INPUT_CHARS = 40_000     # con num_ctx 16384, más texto se recortaría en silencio
MEMORY_OFF = "La memoria está apagada hasta que limpiemos los datos viejos; no guardé nada."
_READ_TOOLS = {s.name: s for s in ACTIVE_SPECS if s.level == READ}


class NotFound(LookupError):
    pass


class ChatService:
    def __init__(self, llm, store, memory=None, tools: ToolRuntime | None = None, max_turns: int = 8,
                 confirm_ttl_s: float = 180, chat_options: dict | None = None):
        self.chat_options = chat_options or {}
        self.llm, self.store, self.memory = llm, store, memory
        self.base_tools = tools
        self.max_turns, self.confirm_ttl_s = max_turns, confirm_ttl_s
        self.lock = threading.Lock()
        self._live: dict[str, Conversation] = {}

    # ------------------------------ chat ------------------------------
    def _new_runtime(self) -> ToolRuntime | None:
        base = self.base_tools
        if base is None:
            return None
        unigym = UniGymTools(base.tools.repo, base.tools.audit, gate=ConfirmationGate(ttl_s=self.confirm_ttl_s))

        def gate(text: str) -> bool:
            return unigym.last_course is not None or about_studies(text, unigym.course_names())
        return ToolRuntime(unigym, base.selector, reply_mode=base.reply_mode, warn=base.warn, gate=gate, routes=True)

    def _conversation(self, cid: str) -> Conversation:
        if cid not in self._live:
            history = [{"role": "system", "content": SYSTEM_PROMPT}, *self.store.llm_history(cid)]
            self._live[cid] = Conversation(llm=self.llm, history=history, memory=self.memory,
                                           tools=self._new_runtime(), max_turns=self.max_turns,
                                           chat_options=self.chat_options)
        return self._live[cid]

    def ensure(self, cid: str | None) -> str:
        if cid is None:
            return self.store.create()
        if self.store.get(cid) is None:
            raise NotFound("No existe esa conversación.")
        return cid

    def chat(self, cid: str, text: str, on_text=None) -> dict:
        """Un turno. Si `on_text` lanza (el cliente cortó), se detiene el modelo y no se guarda nada."""
        with self.lock:
            conv = self._conversation(cid)
            conv.on_text = on_text
            try:
                if self.memory is None and parse_memory_command(text):
                    if on_text:
                        on_text(MEMORY_OFF)
                    kind, reply, tool, error = "memory", MEMORY_OFF, "", ""
                else:
                    turn = conv.send(text)
                    kind, reply, tool, error = turn.kind, turn.reply, turn.tool, turn.error
                    if kind == "exit":
                        reply = "Hasta luego."
                        if on_text:
                            on_text(reply)
            except BaseException:
                self._live.pop(cid, None)      # historial a medias: se recarga de la base
                raise
            if kind not in ("error", "silence"):
                self.store.save_turn(cid, text, reply, conv.history[1:], kind, tool)
            pending = bool(conv.tools and conv.tools.has_pending)
        return {"conversation_id": cid, "reply": reply, "kind": kind, "tool": tool,
                "pending": pending, "error": error}

    def delete(self, cid: str) -> bool:
        with self.lock:
            self._live.pop(cid, None)
            return self.store.delete(cid)

    # ------------------------------ delegación (Fase 2.5) ------------------------------
    def ask(self, task: str, material: str = "") -> str:
        """Tarea suelta: sin historial, sin memoria y sin herramientas."""
        if len(task) + len(material) > MAX_INPUT_CHARS:
            raise ValueError(f"Texto demasiado largo (máximo {MAX_INPUT_CHARS} caracteres).")
        content = f"{task}\n\n---\n{material}" if material else task
        with self.lock:
            return self.llm.chat([{"role": "system", "content": TASK_PROMPT}, {"role": "user", "content": content}])

    def tool_list(self) -> list[dict]:
        return [s.ollama_schema()["function"] for s in _READ_TOOLS.values()] if self.base_tools else []

    def run_tool(self, name: str, args: dict) -> dict:
        """Consulta de Uni Tracker sin LLM. Solo lectura: escribir exige confirmar en una conversación."""
        if self.base_tools is None or name not in _READ_TOOLS:
            raise NotFound("No existe esa herramienta de lectura.")
        with self.lock:
            out = self._new_runtime().tools.run(name, args)
        return {"tool": out.tool, "text": out.text, "ok": out.ok, "data_updated_at": self.data_info().get("updated_at")}

    def data_info(self) -> dict:
        if self.base_tools is None:
            return {}
        try:
            snap = self.base_tools.tools.repo.read()
        except Exception as e:
            return {"error": str(e)}
        return {"revision": snap.revision, "updated_at": snap.updated_at, "by": snap.by}

    def health(self) -> dict:
        return {"ok": True, "model": getattr(self.llm, "model", ""), "tools": self.base_tools is not None,
                "memory": self.memory is not None, "unitracker": self.data_info()}
