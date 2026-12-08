"""Conversaciones en SQLite: lo que se ve (messages) y el historial que recibe el LLM (llm_history)."""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations(
    id TEXT PRIMARY KEY, title TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL,
    llm_history TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS messages(
    id INTEGER PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL, content TEXT NOT NULL, ts REAL NOT NULL, kind TEXT, tool TEXT);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
"""


class ConversationStore:
    def __init__(self, path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(_SCHEMA)
        if "meta" not in {r["name"] for r in self.db.execute("PRAGMA table_info(messages)")}:
            self.db.execute("ALTER TABLE messages ADD COLUMN meta TEXT")      # citas de las respuestas (Fase 4)
        self._lock = threading.Lock()

    def _run(self, sql: str, args=()) -> list:
        with self._lock, self.db:
            return self.db.execute(sql, args).fetchall()

    def create(self) -> str:
        cid, now = uuid.uuid4().hex[:12], time.time()
        self._run("INSERT INTO conversations(id, created, updated) VALUES(?,?,?)", (cid, now, now))
        return cid

    def get(self, cid: str) -> dict | None:
        rows = self._run("SELECT id, title, created, updated FROM conversations WHERE id=?", (cid,))
        if not rows:
            return None
        msgs = []
        for r in self._run("SELECT role, content, ts, kind, tool, meta FROM messages WHERE conversation_id=? ORDER BY id", (cid,)):
            msg = dict(r)
            meta = msg.pop("meta")
            msgs.append({**msg, **(json.loads(meta) if meta else {})})
        return dict(rows[0], messages=msgs)

    def recent(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self._run(
            "SELECT id, title, created, updated FROM conversations ORDER BY updated DESC LIMIT ?", (limit,))]

    def llm_history(self, cid: str) -> list[dict]:
        rows = self._run("SELECT llm_history FROM conversations WHERE id=?", (cid,))
        return json.loads(rows[0]["llm_history"]) if rows else []

    def save_turn(self, cid: str, user: str, reply: str, history: list[dict], kind: str, tool: str = "",
                  meta: dict | None = None) -> None:
        now = time.time()
        with self._lock, self.db:
            self.db.executemany(
                "INSERT INTO messages(conversation_id, role, content, ts, kind, tool, meta) VALUES(?,?,?,?,?,?,?)",
                [(cid, "user", user, now, None, None, None),
                 (cid, "assistant", reply, now, kind, tool or None,
                  json.dumps(meta, ensure_ascii=False) if meta else None)])
            self.db.execute(
                "UPDATE conversations SET updated=?, llm_history=?, title=CASE WHEN title='' THEN ? ELSE title END WHERE id=?",
                (now, json.dumps(history, ensure_ascii=False), " ".join(user.split())[:60], cid))

    def title_if_empty(self, cid: str, title: str) -> None:
        self._run("UPDATE conversations SET title=?, updated=? WHERE id=? AND title=''", (title, time.time(), cid))

    def rename(self, cid: str, title: str) -> bool:
        with self._lock, self.db:
            return self.db.execute("UPDATE conversations SET title=? WHERE id=?", (title, cid)).rowcount > 0

    def delete(self, cid: str) -> bool:
        with self._lock, self.db:
            return self.db.execute("DELETE FROM conversations WHERE id=?", (cid,)).rowcount > 0

    def close(self) -> None:
        self.db.close()
