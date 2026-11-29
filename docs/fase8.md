# Fase 8: pulido (COMPLETADA, 28-nov-2026)

## 8.1 Palabra de activación ("Jarvis")

JARVIS solo atiende si oye su nombre. Sin dependencias nuevas ni VRAM: cada frase que capta el micrófono ya se
transcribe con faster-whisper; `core/wake.py` (`WakeGate`) mira si trae "Jarvis" y descarta el resto **sin mostrarlo,
sin guardarlo en memoria y sin pasar por el LLM**.

- Dormido: "Jarvis, ¿qué tengo hoy?" atiende esa orden (el LLM ya no ve la palabra "Jarvis") y se queda despierto.
- Despierto: durante `wake.window_s` (30 s) atiende sin repetir el nombre. La ventana corre **desde que JARVIS termina
  de hablar**, así una pregunta suya ("¿Lo guardo?") se contesta con un "sí".
- Solo "Jarvis" (o "oye, Jarvis"): responde "Dime." / "¿Sí?" / "Aquí estoy." y queda despierto.
- Tolera errores del oído (Yarvis, Harvis, Jarvi...): parecido >= 0.78 con `difflib`. El nombre debe estar entre las
  4 primeras o las 2 últimas palabras; "ayer le dije a mi hermano que Jarvis es útil" no lo activa.
- "salir" y "reinicia" también necesitan el nombre si está dormido ("Jarvis, salir").
- Interfaz: estado **Esperando «Jarvis»** (orbe tenue, color grisáceo) y **Escuchando** cuando está despierto.
- Terminal: `python voice_chat.py --activacion`. Config: sección `wake:` de `config.yaml`.
- Límite: al estar dormido sigue transcribiendo cada ruido fuerte (CPU, ~2 s por frase); si molesta, subir `--threshold`.

## 8.2 Ajustes en vivo (barra lateral, engranaje)

`core/settings.py` + `GET/POST /api/settings`. Se aplican **al instante** y se guardan en `data/settings.json`
(ignorado por git; solo lo que cambiaste). `config.yaml` queda intacto con sus comentarios; "Restablecer" borra el
archivo y vuelve a esos valores.

| Sección | Ajuste | Rango |
|---|---|---|
| Voz | Velocidad (`tts.speed`) | 0.7 – 1.8 |
| Voz | Voz animada (`tts.expressive`) | sí / no |
| Voz | Retraso del orbe (`ui.audio_delay_ms`) | 0 – 600 ms |
| Oído | Palabra de activación (`wake.enabled`) | sí / no |
| Oído | Sigue despierto (`wake.window_s`) | 5 – 120 s |
| Oído | Pausa para cerrar la frase (`stt.silence_ms`) | 300 – 2000 ms |
| Oído | Espera tras hablar (`voice.tail_ms`) | 0 – 2000 ms |
| Cerebro | Creatividad (`llm.options.temperature`) | 0 – 1.5 |
| Cerebro | Memoria de la charla (`voice.max_turns`) | 1 – 20 |

Seguridad: mismas defensas que el resto de la API (solo localhost, cabecera `X-Jarvis`, JSON). El servidor valida
claves y tipos; un valor fuera de rango se recorta, uno de tipo incorrecto da 400. Un archivo roto no impide arrancar.

Para añadir un ajuste: una línea `Spec(...)` en `core/settings.py` y, si es en vivo, un `settings.on_change(...)` en
`session()` de `jarvis_ui.py`.

## 8.3 Rutina "Jarvis, iniciamos"

Dice una frase corta ("Iniciando.", "Sistemas en línea."...) y reproduce un archivo de la carpeta `video/`.
Config: `routines.iniciamos` (`player: web|system`, `pick: random|first`).
- **En la web** (por defecto): la interfaz lo reproduce en un reproductor flotante (audio o video) servido por
  `GET /api/media/<archivo>` con Range. Botón de pausa y de parar, o por voz: "Jarvis, para la música".
  Si no hay ninguna web abierta, cae al reproductor de Windows.
- El navegador puede bloquear el sonido si no hiciste clic en la página: sale "Toca la página una vez" y suena al
  primer clic o tecla. Con la interfaz ya usada (un clic en cualquier parte) suena sola.
- El archivo sale solo de esa carpeta, con extensión de audio/video conocida; nunca de lo oído ni del LLM.
  El endpoint rechaza rutas, `..` y otras extensiones.
- `video/` está en `.gitignore` (repo público: la música no se sube).
- Después de "iniciamos" JARVIS vuelve a dormir, para no tomar la música por órdenes.

## 8.4 Rutina "Jarvis, abre estudios"

Abre en Firefox (una ventana cada una) Blackboard de la Ulima y Google Drive (cuenta u/2). Se define en `config.yaml`,
`routines.abrir`: cada bloque tiene `name`, `phrases`, `speech` y `urls` (https obligatorio); para otra rutina
("abre redes", "abre trabajo"...) se copia el bloque. Las páginas salen solo de config, nunca de lo oído.
Monitor por página (solo Windows, `tools/winplace.py`): `{url: ..., monitor: 1}`; 1 = el principal, 2 = el siguiente de
izquierda a derecha. Mejor esfuerzo: tras abrir, busca la ventana nueva de Firefox (clase MozillaWindowClass), la lleva al
monitor y la maximiza. Si no hay ese monitor o Firefox no abre ventana nueva, la página se abre igual sin moverla.
Sin `monitor` se abre donde Firefox quiera. **Sin probar en Windows real.**

## Pruebas

`tests/test_wake.py` (26): puerta de activación, bucle de voz con y sin activación, ajustes (validación, guardado,
restablecer, archivo roto) y el endpoint HTTP real. Total: ver `jarvis test`.

## Pendiente de probar en el PC
- Decir "Jarvis, ¿qué tengo hoy?" y mirar si el oído lo confunde (si pasa, añadir variantes en `wake.words`).
- Mover velocidad y pausas desde Ajustes mientras habla.

## Cierre
Dario dio la fase por completada el 28-nov-2026. Quedaron sin probar en su PC: la palabra de activación con el micrófono
real, "iniciamos" en la web, el movimiento de ventanas por monitor y los ajustes en vivo. Ideas futuras: auditoría 100 %
offline, arranque con Windows, barge-in por voz, limpiar la memoria con `/memoria` y `/olvidar N`.
