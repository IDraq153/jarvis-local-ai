# IA local, Fase 4: documentos

Subes PDF, DOCX, TXT o MD a un chat y preguntas sobre ellos. 100 % local.

## Instalar (una sola vez, con internet)

    pip install pypdfium2

## Cómo funciona

1. `documents/extract.py`: texto por página (PDF) o por sección (resto), en fragmentos de ~900 caracteres.
2. `documents/library.py`: embeddings con bge-m3 en CPU; SQLite (`data/conversations.db`, tablas `documents` y `chunks`). El archivo original no se guarda.
3. Al preguntar: documentos cortos van enteros (hasta 20 000 caracteres; ~10 000 con qwen3:8b). Si no, los 6 fragmentos más parecidos, más la página que menciones.
4. `documents/answer.py`: el modelo cita con [n]; Python pone documento y página. Estados: con cita, "no está" o "sin cita" (aviso en la web).

Un chat con documentos no usa Uni Tracker ni la memoria. Borrar el chat borra sus documentos.

Si pides opinión o cómo mejorar algo, responde con "Sugerencias (opinión mía)", marcadas como consejo de la IA.

## Límites

25 MB, 300 páginas y 600 000 caracteres por archivo; 10 documentos por chat (`documents:` en config.yaml).

- Sin OCR: los PDF escaneados se rechazan; imágenes y muchas fórmulas se pierden.
- La página citada es la del visor de PDF, no la impresa.
- DOCX, MD y TXT se citan por sección, líneas o párrafos.
- "Resume todo el documento" solo funciona bien con documentos cortos: en uno largo el modelo ve 6 fragmentos.
- Una cita dice de dónde salió el fragmento, no garantiza que el modelo lo haya entendido: ábrelo si importa.

## Estado

Pruebas con LLM y embeddings simulados (`tests/test_documents.py`). Falta probar con Ollama y un PDF real:
calidad de las respuestas y tiempo de indexado (el servidor lo imprime al terminar cada subida).
