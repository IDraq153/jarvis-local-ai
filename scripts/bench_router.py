"""Mide el camino real de las herramientas: rutas en Python, filtro de tema, selector y LLM.

Uso (Ollama abierto):  python scripts/bench_router.py
No escribe en tus datos: trabaja sobre una copia temporal y no confirma nada.
"""
import shutil
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from bench_tools import ALL_CASES  # noqa: E402
from core.conversation import Conversation  # noqa: E402
from core.persona import SYSTEM_PROMPT  # noqa: E402
from llm import load_backend  # noqa: E402
from memory import load_embedder  # noqa: E402
from tools.runtime import load_tools  # noqa: E402
from tools.unigym.specs import RETIRED  # noqa: E402


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    llm = load_backend(cfg["llm"])
    llm.warmup()
    embedder = load_embedder(cfg["memory"].get("embedder"))
    cases = [c for c in ALL_CASES if c[1] not in RETIRED]
    ok, fails = 0, []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        data = Path(tmp) / "unigym.json"
        local = dict(cfg, unigym=dict(cfg["unigym"], data_path=str(data)),
                     memory=dict(cfg["memory"], db_path=str(Path(tmp) / "audit.db")))
        shutil.copy(ROOT / cfg["unigym"]["data_path"], data)
        for text, expected, _ in cases:
            tools = load_tools(local, ROOT, embedder)
            conv = Conversation(llm=llm, history=[{"role": "system", "content": SYSTEM_PROMPT}], tools=tools)
            turn = conv.send(text)
            got = turn.tool or None
            offered = tools.last_selected
            good = got == expected and not (expected is None and offered)
            ok += good
            if not good:
                fails.append(f"  «{text}» esperaba {expected}, usó {got}, ofrecidas {offered}")
        print(f"\nAciertos: {ok}/{len(cases)} ({100 * ok / len(cases):.0f} %)")
        print("\n".join(fails))
        tools.tools.audit.close()


if __name__ == "__main__":
    main()
