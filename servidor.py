"""Arranca la IA local: API en http://127.0.0.1:8765 y Uni Tracker en el puerto 8080.

Uso:  python servidor.py [--port 8765] [--sin-web] [--abrir]        Ctrl+C para cerrar.
Con doble clic: iniciar.bat (sin ventana; se apaga desde Ajustes en la web y deja el registro en data/servidor.log).
"""
import argparse
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import requests
import yaml

from documents import Library, Limits
from llm import LLMError, load_backend
from memory import load_embedder, load_memory
from server.api import make_server
from server.service import ChatService
from server.store import ConversationStore
from tools.runtime import load_tools
from tools.unigym.server import make_server as make_web, serve_in_thread

ROOT = Path(__file__).resolve().parent


def log_if_hidden() -> bool:
    """Con pythonw no hay consola: lo que se imprimiría va a data/servidor.log. Devuelve True en ese caso."""
    if sys.stdout is not None:
        return False
    (ROOT / "data").mkdir(exist_ok=True)
    sys.stdout = sys.stderr = open(ROOT / "data" / "servidor.log", "w", encoding="utf-8", buffering=1)
    return True


def fail(message: str, hidden: bool):
    """Sale con error. Sin consola, además lo muestra en una ventana (si no, no te enterarías)."""
    if hidden and sys.platform == "win32":
        import ctypes
        print(message)
        ctypes.windll.user32.MessageBoxW(None, message, "IA local", 0x10)
        sys.exit(1)
    sys.exit(message)


def responds(url: str) -> bool:
    try:
        return requests.get(url, timeout=2).ok
    except requests.RequestException:
        return False


def start_ollama(host: str) -> None:
    """Si Ollama no está abierto, lo arranca en segundo plano y espera a que conteste."""
    if responds(host) or not shutil.which("ollama"):
        return
    print("Abriendo Ollama...", flush=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    for _ in range(30):
        if responds(host):
            return
        time.sleep(0.5)


def main():
    hidden = log_if_hidden()
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    scfg, mcfg, tcfg = cfg.get("server") or {}, cfg.get("memory") or {}, cfg.get("tools") or {}
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=scfg.get("port", 8765))
    ap.add_argument("--sin-web", action="store_true", help="no sirve Uni Tracker")
    ap.add_argument("--abrir", action="store_true", help="abre la web en el navegador (y Ollama si hace falta)")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.port}"
    if args.abrir:
        # en Windows un segundo servidor puede tomar el mismo puerto: mirar antes si ya está abierto
        if responds(f"{url}/api/health"):
            print("La IA local ya estaba abierta.")
            webbrowser.open(url)
            return
        start_ollama(cfg["llm"].get("host", "http://127.0.0.1:11434"))

    try:
        llm = load_backend(cfg["llm"])
        print(f"Cargando {llm.model}...", flush=True)
        llm.warmup()
    except LLMError as e:
        fail(f"Error: {e}", hidden)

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

    store = ConversationStore(ROOT / scfg.get("db_path", "data/conversations.db"))
    dcfg = dict(cfg.get("documents") or {})
    documents, doc_temperature = None, dcfg.pop("temperature", 0.2)
    try:
        if dcfg.pop("enabled", True):
            # bge-m3 en CPU (misma sección que la memoria), con más espera: un lote tarda más que una frase
            doc_embedder = load_embedder({**(mcfg.get("embedder") or {}), "timeout": 300})
            documents = Library(store, doc_embedder, top_k=dcfg.pop("top_k", 6), limits=Limits(**dcfg))
    except Exception as e:
        print(f"[documentos desactivados] {e}")

    service = ChatService(llm, store, documents=documents, doc_temperature=doc_temperature,
                          memory=memory, tools=tools, max_turns=(cfg.get("chat") or {}).get("max_turns", 8),
                          confirm_ttl_s=tcfg.get("confirm_ttl_s", 180),
                          chat_options=scfg.get("chat_options"), models=scfg.get("models"))
    try:
        api = make_server(service, args.port)
    except OSError as e:
        if args.abrir and responds(f"{url}/api/health"):      # doble clic dos veces seguidas
            webbrowser.open(url)
            return
        fail(f"No pude abrir el puerto {args.port} ({e}).", hidden)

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
    if args.abrir:
        webbrowser.open(url)          # el puerto ya escucha: la página carga en cuanto arranca el bucle
    try:
        api.serve_forever()
    except KeyboardInterrupt:
        pass
    try:
        llm.unload()                  # libera la VRAM ya, sin esperar a keep_alive
    except LLMError:
        pass
    print("\nCerrado.")


if __name__ == "__main__":
    main()
