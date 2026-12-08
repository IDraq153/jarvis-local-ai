"""Chat de JARVIS por terminal (IA local). Uso: python chat.py [--model NOMBRE]"""
import argparse
import sys
import time
from pathlib import Path

import yaml

from core.conversation import Conversation
from core.persona import SYSTEM_PROMPT
from llm import LLMError, load_backend

HELP = ("Comandos: /reset borra la conversación (no la memoria), /memoria lista lo que sé de ti, "
        "/recordar TEXTO, /olvidar N|TEXTO, /fijar N, /salir termina. También: \"recuerda que...\", \"olvida lo de...\".")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="sobrescribe llm.model de config.yaml")
    ap.add_argument("--debug", action="store_true", help="muestra tiempos y tokens por respuesta")
    ap.add_argument("--sin-memoria", action="store_true", help="no usa ni guarda la memoria persistente (Fase 5)")
    ap.add_argument("--sin-herramientas", action="store_true", help="no usa herramientas (UniGym, Fase 6)")
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(__file__).with_name("config.yaml").read_text(encoding="utf-8"))
    llm_cfg = cfg["llm"]
    if args.model:
        llm_cfg["model"] = args.model
    try:
        llm = load_backend(llm_cfg)
    except LLMError as e:
        sys.exit(f"Error: {e}")

    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    print(f"Cargando {llm.model}...", end=" ", flush=True)
    t0 = time.time()
    try:
        llm.warmup()
    except LLMError as e:
        sys.exit(f"\nError: {e}")
    print(f"listo ({time.time() - t0:.1f} s)")
    memory = None
    mcfg = cfg.get("memory") or {}
    if mcfg.get("enabled", True) and not args.sin_memoria:
        from memory import load_memory
        try:
            memory = load_memory(mcfg, Path(__file__).parent)
            st = memory.start_session()
            print("Cargando la memoria...", end=" ", flush=True)
            w = memory.warmup()
            print(f"lista ({w:.1f} s)" if w is not None else "sin embeddings (busco por palabras)")
            print(f"  Memoria: {st['facts']} hechos, {st['turns']} recuerdos, {st['sessions']} sesiones previas")
        except Exception as e:  # la memoria nunca debe impedir hablar con JARVIS
            print(f"\n[memoria desactivada] {e}")
            memory = None
    tools = None
    if not args.sin_herramientas:
        try:
            from tools.runtime import load_tools
            from memory import load_embedder
            embedder = memory.embedder if memory else load_embedder(mcfg.get("embedder"))
            tools = load_tools(cfg, Path(__file__).parent, embedder)
            if tools:
                print("Cargando las herramientas...", end=" ", flush=True)
                t1 = time.time()
                n = tools.selector.index()
                print(f"listas ({n} textos indexados, {time.time() - t1:.1f} s)")
        except Exception as e:  # las herramientas nunca deben impedir hablar con JARVIS
            print(f"\n[herramientas desactivadas] {e}")
            tools = None
    conv = Conversation(llm=llm, history=history, memory=memory, tools=tools,
                        max_turns=(cfg.get("chat") or {}).get("max_turns", 8),
                        on_text=lambda t: print(t, end="", flush=True))
    print(f"JARVIS en línea. {HELP}")
    while True:
        try:
            user = input("\nDario > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not user:
            continue
        if user == "/salir":
            break
        if user == "/reset":
            del history[1:]
            print("Conversación reiniciada.")
            continue
        if memory:
            if user == "/memoria":
                facts = memory.facts()
                print("\n".join(f"  [{f.id}]{'*' if f.pinned else ' '} {f.text}" for f in facts)
                      + "\n  (* = fijado: se aplica en todos los turnos)" if facts else "  (sin hechos guardados)")
                continue
            if user.startswith("/fijar ") and user[7:].strip().isdigit():
                print("Fijado." if memory.store.set_pinned(int(user[7:]), True) else "No existe ese número.")
                continue
            if user.startswith("/olvidar ") and user[9:].strip().isdigit():
                print("Olvidado." if memory.forget_id(int(user[9:])) else "No existe ese número.")
                continue
            if user.startswith("/recordar "):
                user = "recuerda que " + user[10:].strip()
            elif user.startswith("/olvidar "):
                user = "olvida " + user[9:].strip()
        print("JARVIS > ", end="", flush=True)
        turn = conv.send(user)
        print()
        if turn.kind == "exit":
            break
        if turn.kind == "error":
            print(f"[Error] {turn.error}")
            continue
        tps = llm.tokens_per_second()
        if turn.kind == "reply" and tps:
            print(f"  (primer token: {turn.llm_first_token_s:.1f} s, {tps:.1f} tok/s)")
        if args.debug:
            if turn.tool:
                print(f"  [herramienta] {turn.tool}")
            if tools and turn.kind in ("reply", "tool"):
                print(f"  [herramientas] ofrecidas: {', '.join(tools.last_selected) or 'ninguna'} "
                      f"(selección {turn.tool_select_s * 1000:.0f} ms)")
            if memory and turn.kind == "reply":
                print(f"  [memoria] búsqueda {memory.last_retrieval_s * 1000:.0f} ms, "
                      f"bloque inyectado {len(memory.last_block)} car.")
            if turn.kind == "reply":
                st = llm.last_stats
                print(f"  [debug] tokens={st.get('eval_count')}, prompt={st.get('prompt_eval_count')} tok, "
                      f"total en el servidor={st.get('total_duration', 0) / 1e9:.2f}s")
    if memory:
        print("\nGuardando la memoria...", end=" ", flush=True)
        res = memory.close_session(llm)
        print(f"{res['nuevos']} hechos nuevos, {res['actualizados']} actualizados." if res else "listo.")
    print("\nHasta luego, Dario.")


if __name__ == "__main__":
    main()
