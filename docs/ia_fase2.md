# IA local, Fase 2: servidor local (8-dic-2026)

Arranque: `python servidor.py`. API en `http://127.0.0.1:8765` (rutas en `server/api.py`) y Uni Tracker en el 8080.

- Conversaciones en `data/conversations.db`; streaming por eventos SSE.
- Uni Tracker: `js/core/sync.js` (en la web) copia el navegador a `data/unigym.json`. La primera vez pregunta.
  localStorage depende de la dirección: abrir la web en la misma de siempre. Copia previa de la web en `data/web-backup-pre-fase2/`.
- Herramientas: rutas en Python (`tools/unigym/router.py`), solo se ofrecen si la frase trata de estudios
  (`tools/gate.py`). Fuera las de gym, peso y registro diario.
- Memoria bajo demanda (`memory/demand.py`), apagada hasta limpiar: `python scripts/memory_clean.py`.
  El servidor no guarda cada turno ni extrae hechos solo; solo «recuerda que...».
- Para la Fase 2.5 (MCP): `POST /api/ask` y `POST /api/tools/NOMBRE` (solo lectura, sin guardar nada).
  Escribir exige confirmar dentro de una conversación (`/api/chat`).
- Medir las herramientas con el modelo real: `python scripts/bench_router.py`.
