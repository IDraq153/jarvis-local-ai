# IA local, Fase 1: elección del modelo (8-dic-2026)

PC: RTX 5060 (8 GB). Elegido: **qwen3.5:4b**, num_ctx 16384, sin pensar y sin castigos por repetición.

| | qwen3.5:4b (16k) | qwen3:8b (8k) | qwen3.5:9b (4k) |
|---|---|---|---|
| tok/s | 102 | 69 | 66 |
| VRAM total en uso (GB) | 5.3 | 6.8 | 7.3 |
| Subred /26 | bien | mal | bien |
| Protocolo inventado (QZTP) | lo admitió | inventó | inventó |
| Código (palíndromo) | mal | mal | mal |
| Herramientas, 5 / 8 | 80 % / 91 % | 98 % / 96 % | 82 % / 78 % |

Cifras de la tanda sin castigos (herramientas: temperatura 0, num_ctx 4096).

- Es una sola respuesta por pregunta: sirve para orientarse, no como estadística.
- La columna "Aciertos" de `ia_fase1_bench.md` es automática y falla (dio por buena una respuesta inventada).
- qwen3.5:9b no entra entero en la GPU a partir de 8k; qwen3:8b tampoco con 16k.
- Pendiente Fase 2: mejorar las herramientas con qwen3.5:4b (casi todos los fallos son no llamarlas).

Detalle: `ia_fase1_bench.md` e `ia_fase1_tools_*.md`.
