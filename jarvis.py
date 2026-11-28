"""Lanzador único de JARVIS: todos los comandos del proyecto en un solo sitio.

Uso:  python jarvis.py                 menú interactivo
      python jarvis.py COMANDO [args]  los args extra pasan tal cual al script (p. ej. --debug)
      jarvis.bat COMANDO               igual, con doble clic o desde cualquier terminal (usa el .venv)

No hace falta activar el venv: si no estás en él, el lanzador se vuelve a abrir con .venv\\Scripts\\python.exe.
Antes de los comandos que usan el LLM o los embeddings, comprueba Ollama y lo abre si está cerrado.
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
OLLAMA = "http://127.0.0.1:11434/api/tags"

# nombre: (descripción, comando, necesita Ollama)
COMMANDS = {
    "todo":       ("UniGym (servidor) + JARVIS con interfaz: el día a día", None, True),
    "ui":         ("JARVIS con interfaz en el navegador (Fase 7)", ["jarvis_ui.py"], True),
    "ventana":    ("JARVIS con interfaz en ventana propia (pip install pywebview)", ["jarvis_ui.py", "--ventana"], True),
    "voz":        ("Conversación por voz en la terminal (Fase 4)", ["voice_chat.py"], True),
    "chat":       ("Chat por texto en la terminal (añade --voz para oírlo)", ["chat.py"], True),
    "oido":       ("Probar el micrófono y el STT (--list-mics, --once)", ["listen.py"], False),
    "unigym":     ("Solo el servidor de UniGym (web en http://localhost:8080)", ["unigym_serve.py"], False),
    "demo":       ("Ver el diseño de la interfaz sin cargar modelos", None, False),
    "test":       ("Todas las pruebas automáticas", ["-m", "unittest", "discover", "-s", "tests"], False),
    "entorno":    ("Revisar Python, GPU/CUDA y herramientas", ["scripts/check_env.py"], False),
    "importar":   ("Importar un respaldo .json de UniGym a data/unigym.json", ["scripts/unigym_import.py"], False),
    "obsidian":   ("Exportar la memoria a una bóveda de Obsidian", ["scripts/memory_to_obsidian.py"], True),
    "bench-llm":  ("Benchmark de modelos LLM", ["scripts/bench_models.py"], True),
    "bench-stt":  ("Benchmark del oído (--record para grabar frases)", ["scripts/bench_stt.py"], False),
    "bench-emb":  ("Benchmark de embeddings de la memoria", ["scripts/bench_embeddings.py"], True),
    "bench-tools": ("Benchmark de selección de herramientas", ["scripts/bench_tools.py"], True),
    "bench-voz":  ("Laboratorio de voces: comparar TTS", ["-m", "voicelab.bench"], False),
    "tune-voz":   ("Laboratorio de voces: probar velocidades", ["-m", "voicelab.tune"], False),
    "paridad":    ("Comparar las cuentas de UniGym (Python vs. web)", ["scripts/check_stats_parity.py"], False),
}


def in_venv() -> bool:
    try:
        return Path(sys.executable).resolve() == VENV_PY.resolve()
    except OSError:
        return False


def ollama_up(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(OLLAMA, timeout=timeout):
            return True
    except Exception:
        return False


def ensure_ollama() -> bool:
    if ollama_up():
        return True
    print("Ollama está cerrado; lo abro...", end=" ", flush=True)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
    except FileNotFoundError:
        print("no encuentro 'ollama' en el PATH. Ábrelo a mano.")
        return False
    for _ in range(30):
        time.sleep(0.5)
        if ollama_up():
            print("listo.")
            return True
    print("no respondió en 15 s. Ábrelo a mano.")
    return False


def run(args: list[str]) -> int:
    return subprocess.call([sys.executable, *args], cwd=ROOT)


def run_todo(extra: list[str]) -> int:
    """UniGym en segundo plano mientras JARVIS (interfaz) está abierto; al salir se cierra también."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    uni = subprocess.Popen([sys.executable, "unigym_serve.py"], cwd=ROOT, creationflags=flags,
                           stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    print("UniGym en http://localhost:8080 (se cierra al salir de JARVIS)")
    try:
        return run(["jarvis_ui.py", *extra])
    finally:
        uni.terminate()
        try:
            uni.wait(5)
        except subprocess.TimeoutExpired:
            uni.kill()


def run_demo() -> int:
    import webbrowser
    page = (ROOT / "ui" / "web" / "index.html").as_uri() + "?demo=1"
    webbrowser.open(page)
    print("Abierto:", page)
    return 0


def menu() -> tuple[str, list[str]] | None:
    names = list(COMMANDS)
    print("\n  J A R V I S  ·  ¿qué abrimos?\n")
    for i, n in enumerate(names, 1):
        print(f"  {i:>2}. {n:<12} {COMMANDS[n][0]}")
    print("   0. salir\n")
    choice = input("Número o nombre (puedes añadir opciones, p. ej. '4 --debug'): ").strip().split()
    if not choice or choice[0] in ("0", "salir", "q"):
        return None
    key = choice[0]
    if key.isdigit() and 1 <= int(key) <= len(names):
        key = names[int(key) - 1]
    return key, choice[1:]


def main() -> int:
    if not in_venv() and VENV_PY.exists():   # re-lanzar con el Python del proyecto
        return subprocess.call([str(VENV_PY), __file__, *sys.argv[1:]], cwd=ROOT)
    if not in_venv():
        print("Aviso: no encuentro .venv; uso este Python:", sys.executable)

    argv = sys.argv[1:]
    if argv and argv[0] in ("-h", "--help", "ayuda"):
        print(__doc__)
        for n, (desc, *_r) in COMMANDS.items():
            print(f"  {n:<12} {desc}")
        return 0
    if argv:
        key, extra = argv[0], argv[1:]
    else:
        picked = menu()
        if picked is None:
            return 0
        key, extra = picked
    if key not in COMMANDS:
        print(f"No conozco '{key}'. Opciones: {', '.join(COMMANDS)}")
        return 2
    desc, cmd, needs_ollama = COMMANDS[key]
    if needs_ollama and not ensure_ollama():
        return 1
    if key == "todo":
        return run_todo(extra)
    if key == "demo":
        return run_demo()
    return run([*cmd, *extra])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
