# Fase 7: interfaz

Meta: una interfaz visual futurista que muestre a JARVIS en vivo y se mueva con la voz real, sin gastar la VRAM que
necesitan el LLM y Kokoro (~535 MB libres).

## Decisión: web local + ventana opcional

- **Web local** servida por Python, abierta en el navegador o dentro de una ventana propia con **pywebview**
  (`--ventana`). Mismo código para las dos.
- Descartados: Electron (+200-300 MB de RAM y algo de GPU para lo mismo) y Qt/Tkinter (animaciones fluidas mucho más
  costosas de hacer).
- **Sin dependencias nuevas**: el servidor usa solo la stdlib (`http.server`) y **SSE** (Server-Sent Events) en vez de
  WebSocket. El flujo en tiempo real va de JARVIS a la web; lo poco que va de la web a JARVIS (texto, micro, callar)
  son `POST` sueltos. pywebview solo hace falta para la ventana.
- Sin fuentes ni librerías externas en la web: funciona offline.

## 7.1 Eventos y servidor (`ui/events.py`, `ui/server.py`)

- `EventBus`: el bucle publica, cada pestaña recibe por `GET /api/events`. Publicar nunca bloquea la voz: si una
  pestaña va lenta, pierde sus eventos más viejos. `status`, `state` y `mic_on` se reenvían a quien se conecta tarde.
- Eventos: `state` (idle / listening / thinking / speaking / loading / saving), `mic` (volumen, ~16/s), `speak`
  (envolvente RMS de cada trozo de Kokoro en tramas de 20 ms, enviada justo antes de sonar), `heard`, `token`, `turn`,
  `status`, `mic_on`, `silence`, `bye`.
- `POST /api/say`, `/api/mic`, `/api/stop`. Solo 127.0.0.1; exigen `X-Jarvis: 1`, JSON y Host de localhost (mismas
  defensas que UniGym contra CSRF y DNS rebinding). Texto máx. 2000 caracteres.
- Ganchos mínimos en el código existente:
  - `Speaker(on_audio=...)`: avisa cada trozo de audio antes de sonar (si la web falla, la voz sigue).
  - `record_utterance(on_frame=..., should_stop=...)`: volumen de cada trama y salida limpia si escribes en la web o
    silencias el micro.
  - `VoiceLoop.run_text(text)`: un turno escrito por el mismo camino que la voz (órdenes, rutinas, memoria,
    herramientas, LLM). `run_turn` ahora escucha, transcribe y llama a `handle(text, base)`.

## 7.2 La web (`ui/web/`)

- Diseño de Dario: barra lateral, cabecera con estado (cerebro, voz, memoria, herramientas, VRAM libre), orbe central,
  estado, lo que dijiste y la respuesta en vivo, botones de micro y callar, caja de texto y panel "Conversación".
- **Orbe en canvas** que reacciona al audio real: anillos que ondulan, núcleo que brilla, barras centrales, partículas
  y marcas exteriores. Escuchando = verde agua con tu volumen; pensando/cargando = azul con arcos que giran; hablando =
  cian con la envolvente de Kokoro; en espera = respiración lenta. Sube rápido y baja suave.
- Atajos: `Esc` calla a JARVIS, `/` va a la caja de texto. Respeta "reducir movimiento" de Windows.
- `ui/web/index.html?demo=1` simula una conversación sin JARVIS (para probar el diseño).

## 7.3 Lanzador (`jarvis_ui.py`)

- Abre la web primero (JARVIS "despierta" mientras cargan los modelos) y luego carga lo mismo que `voice_chat.py`.
- Hilo del bucle: si escribiste algo, `run_text`; si el micro está activo, `run_turn`; si no, espera texto.
- "Callar" silencia el resto de la respuesta (no solo la frase en curso) con `QuietableSpeaker`.
- Si el micrófono falla, sigue por texto. "salir" (o cerrar la ventana / Ctrl+C) guarda la memoria como siempre.
- Config: sección `ui:` en config.yaml (`port: 8090`, `window`, `mic_on_start`).

## Verificado

- Pruebas: **364 OK** (22 nuevas en `tests/test_ui.py`: bus, envolvente, servidor por HTTP real con SSE y
  defensas, ganchos del Speaker, turno escrito, callar, hilo del bucle), con semillas de hash 0 y 21.
- Web revisada en Chrome headless: modo demo (espera, escuchando, hablando, panel) y el camino real SSE + POST con un
  JARVIS simulado. Sin errores en consola.
- **Falta probar en la PC de Dario** con modelos, micrófono y voz reales.

## Pendiente / ideas

- Medir el desfase entre la envolvente y el sonido real (el buffer de Windows puede adelantar la animación unos ms);
  si se nota, añadir `ui.audio_delay_ms`.
- Secciones de la barra lateral (laboratorio de voces, memoria, tareas de UniGym, herramientas, ajustes).
- Barge-in (interrumpir hablando) sigue pendiente desde la Fase 4; hoy se interrumpe con el botón o `Esc`.
- Arranque con Windows y acceso directo con icono (con `--ventana`).
