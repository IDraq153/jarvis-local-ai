"""Documentos de cada conversación en SQLite (la misma base que los chats) y búsqueda por parecido.

El archivo original no se guarda: solo sus fragmentos y vectores. Borrar el chat borra todo (ON DELETE CASCADE).
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
import uuid

import numpy as np

from .extract import DocumentError, Limits, extension, extract

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents(
    id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    name TEXT NOT NULL, pages INTEGER, chars INTEGER NOT NULL, empty_pages INTEGER NOT NULL DEFAULT 0,
    model TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE IF NOT EXISTS chunks(
    id INTEGER PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    label TEXT NOT NULL, page INTEGER, text TEXT NOT NULL, vec BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS idx_documents_conv ON documents(conversation_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);
"""
_PAGE_ASKED = re.compile(r"\bp(?:[aá]g(?:ina)?s?\b\.?|\.)\s*(\d{1,3})\b", re.I)
BATCH = 8


class Library:
    def __init__(self, store, embedder, limits: Limits | None = None, top_k: int = 6):
        self.db, self._lock = store.db, store._lock       # misma conexión que ConversationStore
        self.embedder, self.limits, self.top_k = embedder, limits or Limits(), top_k
        self._adding = threading.Lock()                   # una subida a la vez
        with self._lock:
            self.db.executescript(_SCHEMA)

    def _rows(self, sql: str, args=()) -> list:
        with self._lock, self.db:
            return self.db.execute(sql, args).fetchall()

    def list(self, cid: str) -> list[dict]:
        return [dict(r) for r in self._rows(
            "SELECT id, name, pages, chars, empty_pages FROM documents WHERE conversation_id=? ORDER BY created", (cid,))]

    def check(self, cid: str | None, name: str, size: int) -> None:
        """Rechazos que no necesitan leer el archivo."""
        if extension(name) not in (".pdf", ".docx", ".txt", ".md"):
            raise DocumentError("Formato no admitido. Sube PDF, DOCX, TXT o MD.")
        if size > self.limits.max_mb * 1024 * 1024:
            raise DocumentError(f"El archivo pesa más de {self.limits.max_mb:g} MB.")
        if size == 0:
            raise DocumentError("El archivo está vacío.")
        docs = self.list(cid) if cid else []
        if any(d["name"] == name for d in docs):
            raise DocumentError(f"«{name}» ya está en este chat. Quítalo antes de volver a subirlo.")
        if len(docs) >= self.limits.max_docs:
            raise DocumentError(f"Este chat ya tiene {self.limits.max_docs} documentos.")

    def add(self, cid: str, name: str, data: bytes, progress=None) -> dict:
        """Lee, calcula embeddings y guarda. Si algo falla (o `progress` lanza), no se guarda nada."""
        progress = progress or (lambda stage, done, total: None)
        with self._adding:
            self.check(cid, name, len(data))
            progress("read", 0, 0)
            doc = extract(name, data, self.limits)
            texts = [c.text for c in doc.chunks]
            vectors = []
            for start in range(0, len(texts), BATCH):
                progress("embed", start, len(texts))
                vectors.extend(self.embedder.embed(texts[start:start + BATCH]))
            progress("embed", len(texts), len(texts))
            did = uuid.uuid4().hex[:12]
            try:
                with self._lock, self.db:
                    self.db.execute("INSERT INTO documents VALUES(?,?,?,?,?,?,?,?)",
                                    (did, cid, name, doc.pages, doc.chars, doc.empty_pages,
                                     self.embedder.model, time.time()))
                    self.db.executemany(
                        "INSERT INTO chunks(document_id, label, page, text, vec) VALUES(?,?,?,?,?)",
                        [(did, c.label, c.page, c.text, np.asarray(v, dtype=np.float32).tobytes())
                         for c, v in zip(doc.chunks, vectors)])
            except sqlite3.IntegrityError as e:
                raise DocumentError("La conversación se borró mientras se procesaba el archivo.") from e
        return {"id": did, "name": name, "pages": doc.pages, "chars": doc.chars, "empty_pages": doc.empty_pages}

    def remove(self, cid: str, did: str) -> bool:
        with self._lock, self.db:
            return self.db.execute("DELETE FROM documents WHERE id=? AND conversation_id=?", (did, cid)).rowcount > 0

    def search(self, cid: str, question: str, previous: str = "", full_chars: int = 20_000) -> list[dict]:
        """Fragmentos para responder. Documentos cortos: todos. Si no: los más parecidos (y la página pedida)."""
        rows = self._rows(
            "SELECT c.id, d.name AS document, c.label, c.page, c.text, c.vec, d.model FROM chunks c "
            "JOIN documents d ON d.id = c.document_id WHERE d.conversation_id=? ORDER BY d.created, c.id", (cid,))
        if sum(len(r["text"]) for r in rows) <= full_chars:
            return [self._fragment(r) for r in rows]
        if any(r["model"] != self.embedder.model for r in rows):
            raise DocumentError("Estos documentos se indexaron con otro modelo de embeddings: súbelos otra vez.")
        # "¿y para qué sirve?" solo se entiende junto con la pregunta anterior
        queries = [question] + ([f"{previous}\n{question}"] if previous else [])
        q = self.embedder.embed(queries)
        matrix = np.stack([np.frombuffer(r["vec"], dtype=np.float32) for r in rows])
        order = np.argsort(-(matrix @ q.T).max(axis=1), kind="stable")
        asked = {int(n) for n in _PAGE_ASKED.findall(question)}
        chosen = [i for i, r in enumerate(rows) if r["page"] in asked][:self.top_k]
        for i in order:
            if len(chosen) >= self.top_k:
                break
            if int(i) not in chosen:
                chosen.append(int(i))
        return [self._fragment(rows[i]) for i in sorted(chosen)]

    @staticmethod
    def _fragment(row) -> dict:
        return {"document": row["document"], "label": row["label"], "text": row["text"]}
