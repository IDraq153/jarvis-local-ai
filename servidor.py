"""Arranca la IA local: API en http://127.0.0.1:8765 y Uni Tracker en el puerto 8080.

Uso:  python servidor.py [--port 8765] [--sin-web]        Ctrl+C para cerrar.
"""
import argparse
import sys
from pathlib import Path

import yaml

from llm import LLMError, load_backend
from memory import load_embedder, load_memory
from server.api import make_server
from server.service import ChatService
from server.store import ConversationStore
from tools.runtime import load_tools
from tools.unigym.server import make_server as make_web, serve_in_thread

ROOT = Path(__file__).resolve().parent


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    scfg, mcfg, tcfg = cfg.get("server") or {}, cfg.get("memory") or {}, cfg.get("tools") or {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=scfg.get("port", 8765))
    ap.add_argument("--sin-web", action="store_true", help="no sirve Uni Tracker")
    args = ap.parse_args()

    try:
        llm = load_backend(cfg["llm"])
        print(f"Cargando {llm.model}...", flush=True)
        llm.warmup()
    except LLMError as e:
        sys.exit(f"Error: {e}")

    memory = None
    if mcfg.get("enabled", True):
        try:
            memory = load_memory(mcfg, ROOT)
            memory.reindex()          # sin start_session: no guarda cada turno ni resume al salir
        except Exception as e:
            print(f"[memoria desactivada] {e}")
            memory = None
    tools = None
    try:
        embedder = memory.embedder if memory else load_embedder(mcfg.get("embedder"))
        tools = load_tools(cfg, ROOT, embedder)
        if tools:
            tools.selector.index()
    except Exception as e:
        print(f"[herramientas desactivadas] {e}")
        tools = None

    service = ChatService(llm, ConversationStore(ROOT / scfg.get("db_path", "data/conversations.db")),
                          memory=memory, tools=tools, max_turns=(cfg.get("chat") or {}).get("max_turns", 8),
                          confirm_ttl_s=tcfg.get("confirm_ttl_s", 180),
                          chat_options=scfg.get("chat_options"), models=scfg.get("models"))
    try:
        api = make_server(service, args.port)
    except OSError as e:
        sys.exit(f"No pude abrir el puerto {args.port} ({e}).")

    web_dir = (ROOT / (cfg.get("unigym") or {}).get("web_dir", "../uni-gym-tracker")).resolve()
    if tools and not args.sin_web and (web_dir / "index.html").exists():
        port = cfg["unigym"].get("port", 8080)
        try:
            serve_in_thread(make_web(tools.tools.repo, web_dir, port=port))
            # localhost y no 127.0.0.1: los datos de la web viven en el localStorage de esa dirección
            service.unitracker_url = f"http://localhost:{port}"
            print(f"Uni Tracker: puerto {port} (ábrelo en la misma dirección de siempre)")
        except OSError as e:
            print(f"[Uni Tracker no se sirve] puerto {port} ocupado ({e}). Cierra el otro servidor.")

    h = service.health()
    print(f"IA local: http://127.0.0.1:{args.port}  (herramientas: {'sí' if h['tools'] else 'no'}, "
          f"memoria: {'sí' if h['memory'] else 'no'}, datos de Uni Tracker: {h['unitracker'].get('updated_at', 'no hay')})")
    try:
        api.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrado.")


if __name__ == "__main__":
    main()
