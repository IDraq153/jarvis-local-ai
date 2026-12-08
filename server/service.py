"""Lo que sabe hacer el servidor, sin HTTP: chatear, delegar una tarea y consultar Uni Tracker.

Un solo candado alrededor del modelo (hay una GPU) y de la memoria. Cada conversación tiene su propio
estado de herramientas, para que un «sí» confirme solo lo que se propuso en esa conversación.
La Fase 2.5 (MCP) usa `ask` y `run_tool`, que no guardan nada.
"""
import threading
import time
from pathlib import Path

from core.conversation import EMPTY_REPLY, Conversation
from core.persona import SYSTEM_PROMPT
from documents import DocumentError, build_messages, cite
from llm import LLMError
from memory.embeddings import EmbedError
from tools.gate import about_studies
from tools.runtime import ToolRuntime
from tools.unigym.confirm import ConfirmationGate
from tools.unigym.executor import UniGymTools
from tools.unigym.specs import ACTIVE_SPECS
from tools.base import READ

TASK_PROMPT = ("Cumple la tarea pedida usando solo la información dada. Responde en español, directo, "
               "sin saludos ni ofertas. Si falta información, dilo en lugar de inventar.")
MAX_INPUT_CHARS = 40_000     # con num_ctx 16384, más texto se recortaría en silencio
_READ_TOOLS = {s.name: s for s in ACTIVE_SPECS if s.level == READ}


class NotFound(LookupError):
    pass


class Stopped(Exception):
    """El cliente cortó la respuesta (botón Detener): se guarda lo que alcanzó a leer."""


STOPPED_MARK = "*(detenido)*"


class ChatService:
    def __init__(self, llm, store, memory=None, tools: ToolRuntime | None = None, max_turns: int = 8,
                 confirm_ttl_s: float = 180, chat_options: dict | None = None, models: list[dict] | None = None,
                 documents=None, doc_temperature: float = 0.2):
        self.documents, self.doc_temperature = documents, doc_temperature
        self.chat_options = chat_options or {}
        # modelos que se pueden elegir en la web; el primero tiene que ser el de config.yaml
        self.default_model = getattr(llm, "model", "")
        self.default_llm_options = dict(getattr(llm, "default_options", {}))
        self.models = {self.default_model: {"name": self.default_model, "label": self.default_model, "options": {}}}
        for m in models or []:
            self.models[m["name"]] = {"label": m["name"], "options": {}, **m}
        self.llm, self.store, self.memory = llm, store, memory
        self.base_tools = tools
        self.max_turns, self.confirm_ttl_s = max_turns, confirm_ttl_s
        self.lock = threading.Lock()
        self.unitracker_url = ""       # lo pone servidor.py si sirve Uni Tracker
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

    def _use_model(self, name: str | None) -> None:
        """Cambia el modelo del backend. Llamar con el candado tomado."""
        spec = self.models[name or self.default_model]
        self.llm.model = spec["name"]
        if hasattr(self.llm, "default_options"):
            self.llm.default_options = {**self.default_llm_options, **spec["options"]}

    def check_options(self, model, temperature) -> None:
        if model is not None and (not isinstance(model, str) or model not in self.models):
            raise ValueError("modelo no disponible")
        if temperature is not None and (isinstance(temperature, bool) or not isinstance(temperature, (int, float))
                                        or not 0 <= temperature <= 1.5):
            raise ValueError("'temperature' debe estar entre 0 y 1.5")

    def model_list(self) -> dict:
        return {"default": self.default_model, "temperature": self.chat_options.get("temperature", 0.7),
                "models": [{"name": m["name"], "label": m["label"]} for m in self.models.values()]}

    def chat(self, cid: str, text: str, on_text=None, model: str | None = None,
             temperature: float | None = None) -> dict:
        """Un turno. Si `on_text` lanza `Stopped` (el cliente cortó), se detiene el modelo y se guarda lo escrito."""
        self.check_options(model, temperature)
        with self.lock:
            self._use_model(model)
            if self.documents and self.documents.list(cid):
                return self._chat_documents(cid, text, on_text)
            conv = self._conversation(cid)
            conv.chat_options = dict(self.chat_options)      # la creatividad afecta solo a la charla
            if temperature is not None:
                conv.chat_options["temperature"] = float(temperature)
            sent = []

            def emit(piece: str):
                sent.append(piece)
                on_text(piece)
            conv.on_text = emit if on_text else None
            try:
                turn = conv.send(text)         # sin memoria global: lo dicho queda en el historial de ESTE chat
                kind, reply, tool, error = turn.kind, turn.reply, turn.tool, turn.error
                if kind == "exit":
                    reply = "Hasta luego."
                    if on_text:
                        emit(reply)
            except Stopped:
                self._live.pop(cid, None)
                partial = f"{''.join(sent).strip()}\n\n{STOPPED_MARK}".strip()
                history = [*self.store.llm_history(cid), {"role": "user", "content": text},
                           {"role": "assistant", "content": partial}]
                self.store.save_turn(cid, text, partial, history, "stopped")
                raise
            except BaseException:
                self._live.pop(cid, None)      # historial a medias: se recarga de la base
                raise
            if kind not in ("error", "silence"):
                self.store.save_turn(cid, text, reply, conv.history[1:], kind, tool)
            pending = bool(conv.tools and conv.tools.has_pending)
        return {"conversation_id": cid, "reply": reply, "kind": kind, "tool": tool,
                "pending": pending, "error": error}

    # ------------------------------ documentos (Fase 4) ------------------------------
    def _chat_documents(self, cid: str, text: str, on_text=None) -> dict:
        """Chat con documentos: sin herramientas ni memoria, solo los fragmentos. Llamar con el candado tomado."""
        self._live.pop(cid, None)
        history = self.store.llm_history(cid)
        previous = next((m["content"] for m in reversed(history) if m.get("role") == "user"), "")
        num_ctx = getattr(self.llm, "default_options", {}).get("num_ctx", 8192)
        result = {"conversation_id": cid, "reply": "", "kind": "error", "tool": "", "pending": False, "error": ""}
        sent = []

        def keep(reply: str, kind: str, meta: dict | None = None):
            turn = [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
            self.store.save_turn(cid, text, reply, [*history, *turn], kind, meta=meta)
        try:
            fragments = self.documents.search(cid, text, previous, full_chars=min(20_000, int(num_ctx * 1.25)))
            for piece in self.llm.stream(build_messages(text, fragments, history), temperature=self.doc_temperature):
                sent.append(piece)
                if on_text:
                    on_text(piece)
        except Stopped:
            keep(f"{''.join(sent).strip()}\n\n{STOPPED_MARK}".strip(), "stopped")
            raise
        except (LLMError, EmbedError, DocumentError) as e:
            return {**result, "error": str(e)}
        reply, sources, status = cite("".join(sent), fragments)
        if not reply:
            reply, status = EMPTY_REPLY, "unverified"
        meta = {"sources": sources, "doc_status": status}
        keep(reply, "documents", meta)
        return {**result, "reply": reply, "kind": "documents", **meta}

    def add_document(self, cid: str, name: str, data: bytes, progress=None) -> dict:
        start = time.perf_counter()
        doc = self.documents.add(cid, name, data, progress)
        print(f"[documentos] {name}: {doc['chars']} caracteres listos en {time.perf_counter() - start:.1f} s", flush=True)
        self.store.title_if_empty(cid, name[:60])
        with self.lock:
            self._live.pop(cid, None)        # una propuesta pendiente de Uni Tracker ya no vale
        return doc

    def remove_document(self, cid: str, did: str) -> bool:
        return bool(self.documents) and self.documents.remove(cid, did)

    def conversation(self, cid: str) -> dict | None:
        conv = self.store.get(cid)
        if conv is not None:
            conv["documents"] = self.documents.list(cid) if self.documents else []
        return conv

    def rename(self, cid: str, title) -> str:
        title = " ".join(title.split())[:60] if isinstance(title, str) else ""
        if not title:
            raise ValueError("falta 'title' (texto)")
        if not self.store.rename(cid, title):
            raise NotFound("No existe esa conversación.")
        return title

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
            self._use_model(None)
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
        return {"ok": True, "model": self.default_model, "unitracker_url": self.unitracker_url, "tools": self.base_tools is not None,
                "documents": self.documents is not None,
                "memory": self.memory is not None, "unitracker": self.data_info()}
