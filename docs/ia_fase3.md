# IA local, Fase 3: página web (8-dic-2026)

Arranque: `python servidor.py` y abrir `http://127.0.0.1:8765`.

- Código en `server/web/` (HTML, CSS y JavaScript propios; sin CDN, funciona sin internet).
- Conversaciones: nueva, renombrar y borrar. Streaming con markdown propio (`markdown.js`) y botón Copiar.
- Detener (botón o Esc): se guardan la pregunta y lo escrito, marcado «(detenido)». Cambiar de conversación también detiene.
- Ajustes: modelo (`server.models` en config.yaml), creatividad (solo charla) y mostrar a Michi. Se guardan en el navegador.
- Michi (`cat.js`): gato pixelado que pasea, se lame, reacciona a la IA y duerme tras 2 minutos. No bloquea clics.
- Botón «Uni Tracker» en el chat y botón «IA local» en Uni Tracker.
- API nueva: `GET /api/models`, `PATCH /api/conversations/ID`, y `model`/`temperature` en `POST /api/chat`.
- Probado con un LLM simulado en un navegador en Linux; falta probar con Ollama en Windows.
