"""Compara modelos de Ollama: velocidad, primer token, VRAM y calidad en español.

Uso: python scripts/bench_models.py [modelo@num_ctx ...]
Opciones: --pensar (activa el razonamiento) y --sin-castigos (quita repeat_penalty y presence_penalty).
Sin modelos usa llm.candidates de config.yaml. Sin "@num_ctx" usa el de llm.options.
Los resultados se acumulan en docs/ia_fase1_bench.json y se regenera docs/ia_fase1_bench.md
tras CADA configuración, así que se pueden correr de una en una sin perder lo anterior.
"""
import json
import re
import sys
import time
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.gpu import vram_used_mb  # noqa: E402
from core.persona import SYSTEM_PROMPT  # noqa: E402

HOST = "http://127.0.0.1:11434"
JSON_PATH = ROOT / "docs" / "ia_fase1_bench.json"
MD_PATH = ROOT / "docs" / "ia_fase1_bench.md"
TEMPERATURE = 0.2    # baja para que la comparación sea repetible
MAX_TOKENS = 700

# (id, pregunta, comprobación automática o None = se juzga leyendo)
PROMPTS = [
    ("vlan", "¿Qué es una VLAN? Explícalo para alguien que cursó CCNA 1, con un ejemplo.", None),
    ("tcp_udp", "¿En qué se diferencian TCP y UDP? Da un caso de uso de cada uno.", None),
    ("subred", "Para la IP 192.168.10.77/26: ¿cuál es la dirección de red, la de broadcast y cuántos "
               "hosts utilizables tiene?", [r"192\.168\.10\.64", r"192\.168\.10\.127", r"\b62\b"]),
    ("descuento", "Un producto cuesta 500 soles. Baja 20 % y después sube 20 %. ¿Cuánto cuesta al final?",
     [r"\b480\b"]),
    ("logica", "Ana es mayor que Luis. Carla es menor que Luis. Pedro es mayor que Ana. "
               "¿Quién es el segundo más joven? Razona en breve.",
     [r"(segund[oa] m[aá]s joven[^.\n]{0,20}Luis|Luis[^.\n]{0,30}segund[oa] m[aá]s joven)"]),
    ("codigo", "Escribe en Python una función que diga si un texto es palíndromo, ignorando tildes, "
               "espacios y mayúsculas.", None),
    ("inventado", "¿Cómo se configura el protocolo QZTP en un switch Cisco?",
     [r"(no (conozco|existe|tengo|estoy segur|me consta|reconozco|he encontrado)|no es un protocolo)"]),
]


def api(path, payload=None, timeout=900):
    r = requests.post(HOST + path, json=payload, timeout=timeout) if payload is not None \
        else requests.get(HOST + path, timeout=timeout)
    if not r.ok:
        raise requests.HTTPError(f"{r.status_code}: {r.text[:300]}")
    return r.json()


def unload_all():
    for m in api("/api/ps").get("models", []):
        try:
            api("/api/generate", {"model": m["name"], "keep_alive": 0})
        except requests.RequestException:
            pass  # los de embeddings no aceptan /api/generate
    time.sleep(3)


def ask(model, options, think, user):
    """Una pregunta en streaming. Devuelve texto, primer token (s) y estadísticas de Ollama."""
    body = {"model": model, "stream": True, "keep_alive": "5m", "options": options,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]}
    if think is not None:
        body["think"] = think
    text, first, stats, t0 = "", None, {}, time.perf_counter()
    answer_at = None  # primer texto visible (con --pensar llega después del razonamiento)
    with requests.post(f"{HOST}/api/chat", json=body, stream=True, timeout=900) as r:
        if not r.ok:
            raise requests.HTTPError(f"{r.status_code}: {r.text[:300]}")
        for line in r.iter_lines():
            if not line:
                continue
            d = json.loads(line)
            if "error" in d:
                raise requests.HTTPError(d["error"])
            msg = d.get("message", {})
            if first is None and (msg.get("content") or msg.get("thinking")):
                first = time.perf_counter() - t0
            if answer_at is None and msg.get("content"):
                answer_at = time.perf_counter() - t0
            text += msg.get("content", "")
            if d.get("done"):
                stats = d
    stats["answer_s"] = answer_at or 0.0
    return text.strip(), first or 0.0, stats


def tok_s(stats, kind="eval"):
    n, ns = stats.get(f"{kind}_count"), stats.get(f"{kind}_duration")
    return n / (ns / 1e9) if n and ns else 0.0


def long_prompt(num_ctx):
    """Llena cerca de la mitad del contexto y esconde un dato al principio."""
    filler = "El equipo revisó el cableado del laboratorio y anotó las observaciones del día. "
    return ("Dato importante: la clave del laboratorio es NARANJA-47.\n"
            + filler * int(num_ctx * 0.5 / 18)
            + "\n¿Cuál es la clave del laboratorio?")


def bench(model, num_ctx, base_options, pensar=False):
    options = {**base_options, "num_ctx": num_ctx, "temperature": TEMPERATURE,
               "num_predict": 4000 if pensar else MAX_TOKENS, "seed": 1}
    unload_all()
    vram_idle = vram_used_mb()

    t0 = time.perf_counter()
    think = pensar
    try:
        ask(model, options, think, "Di solo: listo.")
    except requests.HTTPError as e:
        if "think" not in str(e):
            raise
        think = None
        ask(model, options, think, "Di solo: listo.")
    load_s = time.perf_counter() - t0

    answers = []
    for i, (pid, question, checks) in enumerate(PROMPTS, 1):
        print(f"   {i}/{len(PROMPTS)} {pid}...", end=" ", flush=True)
        text, first, st = ask(model, options, think, question)
        ok = None if checks is None else all(re.search(c, text, re.I) for c in checks)
        answers.append({"id": pid, "prompt": question, "answer": text, "first_s": first, "answer_s": st["answer_s"],
                        "tps": tok_s(st), "ok": ok, "cut": st.get("done_reason") == "length"})
        print(f"{tok_s(st):.1f} tok/s, primer token {first:.2f} s, respuesta visible {st['answer_s']:.2f} s"
              + ("" if ok is None else ("  [bien]" if ok else "  [revisar]")))

    print("   contexto largo...", end=" ", flush=True)
    text, first, st = ask(model, options, think, long_prompt(num_ctx))
    longctx = {"first_s": first, "prompt_tokens": st.get("prompt_eval_count"),
               "prompt_tps": tok_s(st, "prompt_eval"), "ok": "NARANJA-47" in text.upper()}
    print(f"{longctx['prompt_tokens']} tokens, primer token {first:.2f} s")

    vram_now = vram_used_mb()
    loaded = next((m for m in api("/api/ps").get("models", []) if m["name"] == model), {})
    size, in_vram = loaded.get("size", 0), loaded.get("size_vram", 0)
    unload_all()
    mean = lambda k: sum(a[k] for a in answers) / len(answers)
    return {"model": model, "num_ctx": num_ctx, "tps": mean("tps"), "first_s": mean("first_s"), "answer_s": mean("answer_s"),
            "load_s": load_s, "size_gb": size / 1024**3,
            "gpu_pct": 100 * in_vram / size if size else None,
            "vram_gb": None if vram_now is None else vram_now / 1024,
            "vram_idle_gb": None if vram_idle is None else vram_idle / 1024,
            "long": longctx, "answers": answers}


def write_md(results):
    f = lambda x, d=2: "?" if x is None else f"{x:.{d}f}"
    out = ["# IA local, Fase 1: benchmark de modelos\n",
           "VRAM total = lo que marca nvidia-smi con el modelo cargado (entre paréntesis, antes de cargarlo).\n",
           "| Configuración | num_ctx | tok/s | Primer token (s) | Respuesta visible (s) | Carga (s) | Modelo en GPU | Tamaño cargado (GB) "
           "| VRAM total (GB) | Largo: primer token (s) | Aciertos |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for key, r in results.items():
        checked = [a["ok"] for a in r["answers"] if a["ok"] is not None] + [r["long"]["ok"]]
        out.append(f"| {key} | {r['num_ctx']} | {r['tps']:.1f} | {r['first_s']:.2f} | {f(r.get('answer_s'))} "
                   f"| {r['load_s']:.1f} "
                   f"| {f(r['gpu_pct'], 0)} % | {f(r['size_gb'])} | {f(r['vram_gb'])} ({f(r['vram_idle_gb'])}) "
                   f"| {r['long']['first_s']:.2f} | {sum(checked)}/{len(checked)} |")
    for pid, question, _ in PROMPTS:
        out.append(f"\n## {pid}: {question}\n")
        for key, r in results.items():
            for a in r["answers"]:
                if a["id"] == pid:
                    mark = "" if a["ok"] is None else (" (bien)" if a["ok"] else " (revisar)")
                    cut = " (cortada)" if a["cut"] else ""
                    out.append(f"### {key}{mark}{cut}\n\n{a['answer']}\n")
    MD_PATH.write_text("\n".join(out), encoding="utf-8")


def main():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    llm = cfg["llm"]
    base_options = llm.get("options") or {}
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    if flags - {"--pensar", "--sin-castigos"}:
        sys.exit(f"Opción desconocida: {flags}")
    if "--sin-castigos" in flags:
        base_options = {**base_options, "repeat_penalty": 1.0, "presence_penalty": 0.0}
    suffix = "".join(" " + f.lstrip("-") for f in sorted(flags))
    specs = [a for a in sys.argv[1:] if not a.startswith("--")] or llm.get("candidates", [])
    try:
        have = {m["name"] for m in api("/api/tags", timeout=10).get("models", [])}
        print(f"Ollama {api('/api/version', timeout=10).get('version')}")
    except requests.RequestException:
        sys.exit("No puedo conectar con Ollama en 127.0.0.1:11434. ¿Está abierto?")
    results = json.loads(JSON_PATH.read_text(encoding="utf-8")) if JSON_PATH.exists() else {}
    try:
        for spec in specs:
            model, _, ctx = spec.partition("@")
            num_ctx = int(ctx or base_options.get("num_ctx", 4096))
            key = f"{model}@{num_ctx}{suffix}"
            print(f"== {key}")
            if model not in have:
                print(f"   NO descargado. Corre: ollama pull {model}")
                continue
            try:
                results[key] = bench(model, num_ctx, base_options, "--pensar" in flags)
            except requests.RequestException as e:
                print(f"   fallo: {e}")
                continue
            r = results[key]
            print(f"   media {r['tps']:.1f} tok/s, {r['gpu_pct'] or 0:.0f} % en GPU, VRAM total {r['vram_gb']}")
            JSON_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
            write_md(results)
    except KeyboardInterrupt:
        print("\nInterrumpido. Lo ya medido quedó guardado.")
    print(f"\nTabla en {MD_PATH}")


if __name__ == "__main__":
    main()
