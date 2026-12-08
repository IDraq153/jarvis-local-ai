# Fase 6, 6.0: bench de tool calling (qwen3.5:9b, num_ctx 4096)

Memoria simulada en el prompt: sí. VRAM usada: 4677 MB antes, 7276 MB después (de 8151 MB).

## Vuelta 1 (el LLM elige herramienta)

| N herram. | tokens esquemas (aprox.) | tokens prompt (mediana) | herramienta correcta | args correctos | falsos positivos | latencia mediana | p95 |
|---|---|---|---|---|---|---|---|
| 5 | 605 | 1694 | 37/45 (82 %) | 37/45 (82 %) | 0/12 (0 %) | 1.26 s | 4.48 s |
| 8 | 951 | 2036 | 35/45 (78 %) | 35/45 (78 %) | 0/12 (0 %) | 1.43 s | 4.36 s |

## Vuelta 2 (el LLM redacta con el resultado de la herramienta)

Muestras: 24. Primer token: mediana 0.14 s. Total: mediana 1.08 s. Alternativa con plantilla de Python: ~0 s.

## Fallos de la vuelta 1

- N=5: «Agrega una tarea de EDA2 para el viernes» esperaba crear_tarea, dio None ; «Registra que peso 70.5 kilos» esperaba registrar_peso, dio None ; «Hoy pesé 71 kilos» esperaba registrar_peso, dio None ; «Tomé un vaso de agua» esperaba registrar_diario, dio None ; «Saqué 15 en el parcial de redes» esperaba registrar_nota, dio None ; «Llevo 4 vasos de agua» esperaba registrar_diario, dio None ; «Hoy caminé 9000 pasos» esperaba registrar_diario, dio None ; «En la EVA 2 de redes me pusieron 16» esperaba registrar_nota, dio None 
- N=8: «¿Qué tareas me faltan por entregar?» esperaba tareas_pendientes, dio None ; «Agrega una tarea de EDA2 para el viernes» esperaba crear_tarea, dio None ; «Marca como hecha la tarea de EDA2» esperaba completar_tarea, dio None ; «Registra que peso 70.5 kilos» esperaba registrar_peso, dio None ; «Hoy pesé 71 kilos» esperaba registrar_peso, dio None ; «¿Cuáles son mis pendientes?» esperaba tareas_pendientes, dio None ; «Léeme mis notas del ciclo» esperaba notas_curso, dio record_academico {'ciclo': 'todos'}; «Recuérdame entregar el laboratorio de EDA2 el 30» esperaba crear_tarea, dio None ; «Ya cumplí con el hábito de ejercicio» esperaba marcar_habito, dio None ; «Llevo 4 vasos de agua» esperaba registrar_diario, dio None 
