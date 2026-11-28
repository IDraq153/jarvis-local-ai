"""Exporta la memoria de JARVIS (SQLite) a un vault de Obsidian: notas .md enlazadas con [[wikilinks]] para ver el grafo.

Solo LEE la base; el vault se puede regenerar cuando se quiera. Solo se tocan los archivos con la marca
`jarvis_generado: true` en las carpetas Hechos, Sesiones, Dias y Temas; cualquier nota que Dario escriba a mano queda intacta.
Enlaces: cada hecho con sus vecinos más parecidos (coseno de los vectores ya guardados), con su sesión, su día y sus temas.
"""
import re
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

import numpy as np

from .text import is_standing, strip_accents, words

MARK = "jarvis_generado: true"
FOLDERS = ("Hechos", "Sesiones", "Dias", "Temas")
MOC = "JARVIS memoria.md"

# palabras (sin tildes) que ubican un hecho en un tema; ajustable
TOPICS = {
    "universidad": {"curso", "cursos", "examen", "examenes", "nota", "notas", "promedio", "tarea", "tareas", "ciclo",
                    "universidad", "evaluacion", "evaluaciones", "eda", "eda2", "estructura", "unigym", "plan", "estudio"},
    "gym": {"gym", "gimnasio", "entreno", "entrenar", "rutina", "peso", "pecho", "pierna", "ejercicio"},
    "redes-ciberseguridad": {"redes", "ccna", "cisco", "ciberseguridad", "seguridad", "vlan", "tcp"},
    "trabajo-practicas": {"practicas", "trabajo", "linkedin", "almacen", "pecosas", "kardex"},
    "jarvis": {"jarvis", "voz", "respuestas", "hablar", "memoria", "ollama"},
    "instrucciones": set(),   # lo llena is_standing()
}


def _slug(text: str, n: int = 6) -> str:
    ws = re.findall(r"[a-z0-9]+", strip_accents(text).lower())
    return "-".join(ws[:n]) or "sin-texto"


def _stamp(ts) -> str:
    return time.strftime("%Y-%m-%d", time.localtime(ts)) if ts else "sin-fecha"


def _clock(ts) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else ""


def topics_of(text: str) -> list[str]:
    ws = set(words(text))
    out = [t for t, kw in TOPICS.items() if ws & kw]
    if is_standing(text) and "instrucciones" not in out:
        out.append("instrucciones")
    return out


def _open_ro(db_path: Path):
    """Abre la base solo lectura; si falla (WAL bloqueado, disk I/O error) trabaja con una copia temporal."""
    tmp = None
    try:
        con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        con.execute("SELECT count(*) FROM facts").fetchone()
    except sqlite3.Error:
        tmp = Path(tempfile.mkdtemp())
        for suf in ("", "-wal", "-shm"):
            src = Path(str(db_path) + suf)
            if src.exists():
                shutil.copy(src, tmp / (db_path.name + suf))
        con = sqlite3.connect(str(tmp / db_path.name))
    con.row_factory = sqlite3.Row
    return con, tmp


def _neighbors(facts: list[dict], k: int, min_score: float) -> dict[int, list[tuple[int, float]]]:
    """id -> [(id_vecino, parecido)] con el modelo de embeddings más usado (los vectores de otro modelo no se mezclan)."""
    by_model: dict[str, list[dict]] = {}
    for f in facts:
        if f["embedding"] is not None and f["embed_model"]:
            by_model.setdefault(f["embed_model"], []).append(f)
    if not by_model or k <= 0:
        return {}
    group = max(by_model.values(), key=len)
    mat = np.vstack([np.frombuffer(f["embedding"], dtype=np.float32) for f in group])
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    mat = mat / np.where(norms == 0, 1, norms)
    sims = mat @ mat.T
    out: dict[int, list[tuple[int, float]]] = {}
    for i, f in enumerate(group):
        order = np.argsort(-sims[i])
        out[f["id"]] = [(group[j]["id"], float(sims[i, j])) for j in order if j != i and sims[i, j] >= min_score][:k]
    return out


def _front(**kv) -> str:
    lines = ["---", MARK]
    for key, v in kv.items():
        lines.append(f"{key}: [{', '.join(v)}]" if isinstance(v, list) else f"{key}: {v}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def export_vault(db_path, vault, k: int = 3, min_score: float = 0.55, turns: bool = False, now: float | None = None) -> dict:
    """Escribe el vault y devuelve contadores. `turns=True` añade lo que se habló en cada sesión (más privado y más grande)."""
    db_path, vault = Path(db_path), Path(vault)
    if not db_path.exists():
        raise FileNotFoundError(f"No existe la base de memoria: {db_path}")
    con, tmp = _open_ro(db_path)
    try:
        facts = [dict(r) for r in con.execute("SELECT * FROM facts ORDER BY id")]
        sessions = [dict(r) for r in con.execute("SELECT * FROM sessions ORDER BY id")]
        turn_rows = [dict(r) for r in con.execute("SELECT id, session_id, ts, user_text, reply_text FROM turns ORDER BY id")] if turns else []
    finally:
        con.close()
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)

    with_facts = {f["session_id"] for f in facts}
    sessions = [s for s in sessions if (s["turns"] or 0) > 0 or s["summary"] or s["id"] in with_facts]   # sin sesiones vacías

    fname = {f["id"]: f"Hecho {f['id']:04d} - {_slug(f['text'])}" for f in facts}
    sname = {s["id"]: f"Sesión {s['id']:04d} - {_stamp(s['started'])}" for s in sessions}
    neigh = _neighbors(facts, k, min_score)

    notes: dict[str, dict[str, str]] = {f: {} for f in FOLDERS}
    topic_facts: dict[str, list[int]] = {}
    days: dict[str, dict[str, list]] = {}

    def day(d: str) -> dict:
        return days.setdefault(d, {"sessions": [], "facts": []})

    for f in facts:
        tp = topics_of(f["text"])
        for t in tp:
            topic_facts.setdefault(t, []).append(f["id"])
        d = _stamp(f["created"])
        day(d)["facts"].append(f["id"])
        body = [_front(tags=["hecho"] + tp, fuente=f["source"] or "desconocida", creado=_stamp(f["created"]),
                       fijado=str(bool(f["pinned"])).lower()),
                f["text"].strip(), ""]
        if f["session_id"] in sname:
            body.append(f"Sesión: [[{sname[f['session_id']]}]]")
        body.append(f"Día: [[{d}]]")
        if tp:
            body.append("Temas: " + ", ".join(f"[[Tema {t}]]" for t in tp))
        near = neigh.get(f["id"], [])
        if near:
            body += ["", "## Relacionado"] + [f"- [[{fname[i]}]] ({s:.2f})" for i, s in near if i in fname]
        notes["Hechos"][fname[f["id"]]] = "\n".join(body) + "\n"

    by_session: dict[int, list[dict]] = {}
    for t in turn_rows:
        by_session.setdefault(t["session_id"], []).append(t)
    for s in sessions:
        d = _stamp(s["started"])
        day(d)["sessions"].append(s["id"])
        sf = [f for f in facts if f["session_id"] == s["id"]]
        body = [_front(tags=["sesion"], inicio=_clock(s["started"]), turnos=str(s["turns"] or 0)), f"# {sname[s['id']]}", "",
                (s["summary"] or "Sin resumen.").strip(), "", f"Día: [[{d}]]"]
        if sf:
            body += ["", "## Hechos de esta sesión"] + [f"- [[{fname[f['id']]}]]" for f in sf]
        if turns and by_session.get(s["id"]):
            body += ["", "## Conversación"]
            for t in by_session[s["id"]]:
                body += [f"**Dario:** {t['user_text'].strip()}", f"**JARVIS:** {t['reply_text'].strip()}", ""]
        notes["Sesiones"][sname[s["id"]]] = "\n".join(body) + "\n"

    for d, v in days.items():
        body = [_front(tags=["dia"]), f"# {d}", ""]
        if v["sessions"]:
            body += ["## Sesiones"] + [f"- [[{sname[i]}]]" for i in v["sessions"]] + [""]
        if v["facts"]:
            body += ["## Hechos nuevos"] + [f"- [[{fname[i]}]]" for i in v["facts"]]
        notes["Dias"][d] = "\n".join(body) + "\n"

    for t, ids in topic_facts.items():
        notes["Temas"][f"Tema {t}"] = "\n".join(
            [_front(tags=["tema"]), f"# Tema {t}", ""] + [f"- [[{fname[i]}]]" for i in ids]) + "\n"

    gen = time.strftime("%Y-%m-%d %H:%M", time.localtime(now if now is not None else time.time()))
    moc = [_front(tags=["indice"]), "# JARVIS memoria", "",
           f"Exportado {gen}: {len(facts)} hechos, {len(sessions)} sesiones, {len(days)} días.", "", "## Temas"]
    moc += [f"- [[Tema {t}]] ({len(ids)})" for t, ids in sorted(topic_facts.items())]
    pinned = [f for f in facts if f["pinned"]]
    if pinned:
        moc += ["", "## Fijados (van en todos los turnos)"] + [f"- [[{fname[f['id']]}]]" for f in pinned]
    moc += ["", "## Sesiones recientes"] + [f"- [[{sname[s['id']]}]]" for s in sessions[-10:][::-1]]

    # --- escritura: solo archivos generados por este script ---
    vault.mkdir(parents=True, exist_ok=True)
    written = 0
    removed = 0
    for folder in FOLDERS:
        d = vault / folder
        d.mkdir(exist_ok=True)
        keep = {f"{name}.md" for name in notes[folder]}
        for name, text in notes[folder].items():
            (d / f"{name}.md").write_text(text, encoding="utf-8")
            written += 1
        for old in d.glob("*.md"):
            if old.name not in keep and MARK in old.read_text(encoding="utf-8", errors="ignore")[:200]:
                old.unlink()
                removed += 1
    (vault / MOC).write_text("\n".join(moc) + "\n", encoding="utf-8")
    return {"hechos": len(facts), "sesiones": len(sessions), "dias": len(days), "temas": len(topic_facts),
            "enlaces": sum(len(v) for v in neigh.values()), "notas": written + 1, "borradas": removed}
