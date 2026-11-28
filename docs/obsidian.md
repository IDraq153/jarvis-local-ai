# Memoria de JARVIS en Obsidian (grafo)

`python scripts\memory_to_obsidian.py` lee `data/jarvis_memory.db` (solo lectura) y escribe un vault de Obsidian.
Por defecto el vault queda en `..\jarvis-vault` (junto al repo, **fuera de él**: tiene datos personales y el repo es público; el script se niega a escribir dentro del repo).

## Qué genera
- `Hechos/`: una nota por hecho, con sus vecinos más parecidos (`## Relacionado`, coseno de los vectores bge-m3 ya guardados), su sesión, su día y sus temas.
- `Sesiones/`: resumen de cada sesión y sus hechos. Con `--turnos` incluye lo que se habló (más privado y grande). Las sesiones sin turnos, resumen ni hechos se omiten.
- `Dias/`: sesiones y hechos nuevos de cada día.
- `Temas/`: nodos centrales (universidad, gym, redes-ciberseguridad, trabajo-practicas, jarvis, instrucciones). Los temas salen de palabras clave (`memory/obsidian.py::TOPICS`).
- `JARVIS memoria.md`: índice con temas, hechos fijados y sesiones recientes.

## Opciones
`--vault CARPETA`, `--db RUTA`, `--k 3` (enlaces por hecho), `--min-score 0.55` (parecido mínimo), `--turnos`.
El grafo se ve más limpio con `--min-score` más alto (0.65) o `--k 2`.

## Reglas
- La base nunca se modifica. El vault se regenera cuando quieras con el mismo comando.
- Solo se reescriben o borran archivos con `jarvis_generado: true`; las notas que escribas a mano en esas carpetas no se tocan.
- Es de una sola dirección: lo que edites en Obsidian no vuelve a la memoria de JARVIS.

## Verificado
8 pruebas nuevas (`tests/test_obsidian.py`, 350 en total). Contra una copia de la memoria real: 39 hechos, 117 enlaces de parecido, 0 enlaces rotos.
