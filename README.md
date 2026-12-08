# IA local

IA que corre 100 % en mi PC (Ollama) y a la que le pregunto desde mi propia página web (en construcción; hoy por terminal).
Antes fue JARVIS, un asistente por voz: esa versión completa está en la etiqueta `jarvis-v1`.

## Estructura

| Carpeta | Contenido |
|---|---|
| `core/` | Un turno de conversación, personalidad |
| `llm/` | Adaptador de Ollama |
| `memory/` | Memoria persistente (SQLite + embeddings) |
| `tools/` | Herramientas de Uni Tracker |
| `docs/` | Notas por fase (fases 0 a 8 son historial de JARVIS) |

## Uso

Con Ollama abierto:

```powershell
.\.venv\Scripts\Activate.ps1
python chat.py                          # chat por terminal (--debug para tiempos)
python unigym_serve.py                  # web de Uni Tracker
python -m unittest discover -s tests    # pruebas
```

## Fases

- [x] 0. Respaldo y limpieza
- [x] 1. Elegir modelo ([medidas](docs/ia_fase1.md))
- [ ] 2. Servidor local
- [ ] 3. Página web
- [ ] 4. Documentos (opcional)
- [ ] 5. Pulido
