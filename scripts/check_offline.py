"""Prueba sin internet (Fase 5). Apaga el Wi-Fi, deja la IA local abierta y ejecuta:

    python scripts\\check_offline.py

Comprueba que las webs no pidan nada de fuera, que haya chat, que se lean PDF y se responda sobre ellos
y que Uni Tracker cargue. Crea dos chats de prueba y los borra al terminar.
"""
import json
import re
import socket
import sys
from pathlib import Path
from urllib.parse import quote

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# lo que el navegador descarga solo al abrir la página (los enlaces <a> no cuentan)
_REMOTE = re.compile(r"""(?:<(?:script|img|iframe)[^>]+src=|<link[^>]+href=|url\(|@import\s+|\bfrom\s+|\bimport\s*\(?\s*|\bfetch\()"""
                     r"""\s*["']?((?:https?:)?//(?!127\.0\.0\.1|localhost)[a-z0-9.-]+\.[a-z]{2,}[^"'\s)]*)""", re.I)


def remote_assets(folder: Path) -> list[str]:
    found = []
    for path in sorted(folder.rglob("*")):
        if path.suffix.lower() in (".html", ".js", ".css") and "node_modules" not in path.parts:
            text = path.read_text(encoding="utf-8", errors="replace")
            found += [f"{path.relative_to(folder)}: {url}" for url in _REMOTE.findall(text)]
    return found


def has_internet() -> bool:
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 443), timeout=2).close()
            return True
        except OSError:
            pass
    return False


def report(ok: bool, what: str, detail: str = "") -> bool:
    print(f"[{'OK' if ok else 'FALLA'}] {what}" + (f": {detail}" if detail else ""), flush=True)
    return ok


def main() -> int:
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    base = f"http://127.0.0.1:{(cfg.get('server') or {}).get('port', 8765)}"
    head = {"X-IA": "1"}
    results = [report(not has_internet(), "Internet apagado", "" if not has_internet() else
                      "todavía hay conexión: apaga el Wi-Fi o la prueba no demuestra nada")]

    web_dir = (ROOT / (cfg.get("unigym") or {}).get("web_dir", "../uni-gym-tracker")).resolve()
    for name, folder in (("Web de la IA", ROOT / "server" / "web"), ("Uni Tracker", web_dir)):
        if folder.exists():
            found = remote_assets(folder)
            results.append(report(not found, f"{name} sin archivos de internet", "; ".join(found[:5])))

    try:
        health = requests.get(f"{base}/api/health", timeout=10).json()
    except requests.RequestException:
        report(False, "Servidor", "no responde; abre iniciar.bat primero")
        return 1
    results.append(report(True, "Servidor", health.get("model", "")))
    if health.get("unitracker_url"):
        try:
            ok = requests.get(health["unitracker_url"], timeout=10).ok
        except requests.RequestException:
            ok = False
        results.append(report(ok, "Uni Tracker carga"))
    else:
        results.append(report(False, "Uni Tracker", "el servidor no lo está sirviendo"))

    created = []
    try:
        r = requests.post(f"{base}/api/chat", headers=head, timeout=300,
                          json={"message": "Responde solo con la palabra: listo", "stream": False}).json()
        created.append(r.get("conversation_id"))
        results.append(report(r.get("kind") == "reply", "Chat", (r.get("reply") or r.get("error", ""))[:60]))

        from tests.test_documents import make_pdf      # PDF de una línea, creado aquí mismo
        r = requests.post(f"{base}/api/documents", data=make_pdf(["La clave del experimento es girasol"]),
                          headers={**head, "X-Filename": quote("prueba offline.pdf")}, timeout=300)
        events = dict(re.findall(r"event: (\w+)\ndata: (.*)", r.text)) if r.ok else {}
        cid = json.loads(events["start"])["conversation_id"] if "start" in events else None
        ok = "done" in events
        results.append(report(ok, "Subir y leer un PDF (bge-m3)", "" if ok else events.get("error", r.text[:200])))
        if ok:
            created.append(cid)
            r = requests.post(f"{base}/api/chat", headers=head, timeout=300, json={
                "message": "¿Cuál es la clave del experimento?", "conversation_id": cid, "stream": False}).json()
            good = "girasol" in r.get("reply", "").lower() and r.get("doc_status") == "cited"
            results.append(report(good, "Respuesta con cita", (r.get("reply") or r.get("error", ""))[:80]))
    except requests.RequestException as e:
        results.append(report(False, "Petición al servidor", str(e)[:200]))
    finally:
        for cid in filter(None, created):
            try:
                requests.delete(f"{base}/api/conversations/{cid}", headers=head, timeout=10)
            except requests.RequestException:
                pass

    print("\nTodo funciona sin internet." if all(results) else "\nHay puntos por revisar.")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
