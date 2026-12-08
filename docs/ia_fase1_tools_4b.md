# Fase 6, 6.0: bench de tool calling (qwen3.5:4b, num_ctx 4096)

Memoria simulada en el prompt: sí. VRAM usada: 1133 MB antes, 4677 MB después (de 8151 MB).

## Vuelta 1 (el LLM elige herramienta)

| N herram. | tokens esquemas (aprox.) | tokens prompt (mediana) | herramienta correcta | args correctos | falsos positivos | latencia mediana | p95 |
|---|---|---|---|---|---|---|---|
| 5 | 605 | 1694 | 36/45 (80 %) | 36/45 (80 %) | 0/12 (0 %) | 0.95 s | 2.41 s |
| 8 | 951 | 2036 | 41/45 (91 %) | 41/45 (91 %) | 0/12 (0 %) | 0.93 s | 2.41 s |

## Vuelta 2 (el LLM redacta con el resultado de la herramienta)

Muestras: 25. Primer token: mediana 0.12 s. Total: mediana 0.57 s. Alternativa con plantilla de Python: ~0 s.

## Fallos de la vuelta 1

- N=5: «¿Cuánto necesito en la próxima evaluación de redes para llegar a 15?» esperaba nota_necesaria, dio None ; «Agrega una tarea de EDA2 para el viernes» esperaba crear_tarea, dio None ; «Tomé un vaso de agua» esperaba registrar_diario, dio None ; «¿Qué me falta entregar de redes?» esperaba tareas_pendientes, dio None ; «¿Cómo me está yendo en gestión financiera?» esperaba notas_curso, dio None ; «Léeme mis notas del ciclo» esperaba notas_curso, dio None ; «Recuérdame entregar el laboratorio de EDA2 el 30» esperaba crear_tarea, dio None ; «Ya cumplí con el hábito de ejercicio» esperaba marcar_habito, dio None ; «En la EVA 2 de redes me pusieron 16» esperaba registrar_nota, dio None 
- N=8: «¿Cuánto necesito en la próxima evaluación de redes para llegar a 15?» esperaba nota_necesaria, dio None ; «Agrega una tarea de EDA2 para el viernes» esperaba crear_tarea, dio None ; «¿Qué me falta entregar de redes?» esperaba tareas_pendientes, dio None ; «Léeme mis notas del ciclo» esperaba notas_curso, dio record_academico {'ciclo': 'todos'}
