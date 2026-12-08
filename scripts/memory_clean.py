"""Limpia la memoria vieja de JARVIS. Hace copia antes; sin --aplicar solo muestra qué haría.

Uso:  python scripts/memory_clean.py                       lista los hechos
      python scripts/memory_clean.py --conservar 1 --aplicar
Borra los hechos no conservados y TODOS los recuerdos y resúmenes de sesiones.
"""
import argparse
import sqlite3
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--conservar", type=int, nargs="*", default=[], help="números de los hechos que se quedan")
    ap.add_argument("--aplicar", action="store_true")
    args = ap.parse_args()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    path = ROOT / cfg["memory"].get("db_path", "data/jarvis_memory.db")
    db = sqlite3.connect(path)
    facts = db.execute("SELECT id, text FROM facts ORDER BY id").fetchall()
    for fid, text in facts:
        print(f"  [{fid}] {'SE QUEDA ' if fid in args.conservar else ''}{text}")
    turns = db.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
    drop = [fid for fid, _ in facts if fid not in args.conservar]
    print(f"\nSe borrarían {len(drop)} hechos y {turns} recuerdos.")
    if not args.aplicar:
        print("No cambié nada (falta --aplicar).")
        return
    copy = path.with_name(f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    backup = sqlite3.connect(copy)
    db.backup(backup)
    backup.close()
    with db:
        db.executemany("DELETE FROM facts WHERE id=?", [(i,) for i in drop])
        db.execute("UPDATE facts SET pinned=0")
        db.execute("DELETE FROM turns")
        db.execute("DELETE FROM sessions")
    db.close()
    print(f"Hecho. Copia en {copy.name}")


if __name__ == "__main__":
    main()
