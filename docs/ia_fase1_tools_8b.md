# Fase 6, 6.0: bench de tool calling (qwen3:8b, num_ctx 4096)

Memoria simulada en el prompt: sí. VRAM usada: 917 MB antes, 6410 MB después (de 8151 MB).

## Vuelta 1 (el LLM elige herramienta)

| N herram. | tokens esquemas (aprox.) | tokens prompt (mediana) | herramienta correcta | args correctos | falsos positivos | latencia mediana | p95 |
|---|---|---|---|---|---|---|---|
| 5 | 605 | 1578 | 44/45 (98 %) | 44/45 (98 %) | 0/12 (0 %) | 0.61 s | 2.05 s |
| 8 | 951 | 1858 | 43/45 (96 %) | 43/45 (96 %) | 0/12 (0 %) | 0.72 s | 2.78 s |

## Vuelta 2 (el LLM redacta con el resultado de la herramienta)

Muestras: 26. Primer token: mediana 0.06 s. Total: mediana 0.62 s. Alternativa con plantilla de Python: ~0 s.

## Fallos de la vuelta 1

- N=5: «Ya cumplí con el hábito de ejercicio» esperaba marcar_habito, dio None 
- N=8: «¿Cuántos pasos he dado hoy?» esperaba progreso_diario, dio None ; «Léeme mis notas del ciclo» esperaba notas_curso, dio record_academico {'ciclo': 'todos'}
