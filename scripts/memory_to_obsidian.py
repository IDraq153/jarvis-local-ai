r"""Exporta la memoria de JARVIS a un vault de Obsidian (solo lee la base; se puede repetir cuando quieras).

Uso: python scripts\memory_to_obsidian.py [--vault CARPETA] [--db RUTA] [--k 3] [--min-score 0.55] [--turnos]
Por defecto: base de config.yaml (memory.db_path) y vault en ..\jarvis-vault (fuera del repo, que es público).
Luego en Obsidian: "Abrir carpeta como vault" y mira la vista de grafo.
"""
import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from memory.obsidian import export_vault  # noqa: E402


def main(argv=None) -> int:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8")) or {}
    default_db = ROOT / (cfg.get("memory", {}) or {}).get("db_path", "data/jarvis_memory.db")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", default=str(ROOT.parent / "jarvis-vault"), help="carpeta del vault (se crea si no existe)")
    ap.add_argument("--db", default=str(default_db), help="base SQLite de la memoria")
    ap.add_argument("--k", type=int, default=3, help="enlaces por hecho a sus hechos más parecidos")
    ap.add_argument("--min-score", type=float, default=0.55, help="parecido mínimo (0-1) para enlazar dos hechos")
    ap.add_argument("--turnos", action="store_true", help="incluir en cada sesión lo que se habló (más privado)")
    a = ap.parse_args(argv)
    vault = Path(a.vault).resolve()
    try:
        vault.relative_to(ROOT)
        print(f"El vault no puede estar dentro del repo (es público): {vault}")
        return 2
    except ValueError:
        pass
    try:
        r = export_vault(a.db, vault, k=a.k, min_score=a.min_score, turns=a.turnos)
    except FileNotFoundError as e:
        print(e)
        return 1
    print(f"Listo: {vault}")
    print(f"  {r['hechos']} hechos, {r['sesiones']} sesiones, {r['dias']} días, {r['temas']} temas, "
          f"{r['enlaces']} enlaces de parecido, {r['notas']} notas ({r['borradas']} antiguas borradas).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
