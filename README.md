# JARVIS — Personal Local AI Laboratory

Asistente personal de IA que funciona de forma local: cerebro LLM, laboratorio de voces (TTS), reconocimiento de voz (STT), memoria persistente, herramientas controladas e interfaz futurista. Objetivo: máximo nivel posible de funcionamiento offline.

## Arquitectura (modular)

```
Micrófono → [STT] → [Orquestador] ⇄ [LLM local]
                         ⇅              ⇅
                    [Memoria]      [Herramientas]
                         ↓
                      [TTS] → Altavoz        Interfaz (UI)
```

Cada módulo expone una interfaz fija, así se puede cambiar un modelo sin reconstruir el sistema.

## Estructura

| Carpeta | Contenido |
|---|---|
| `core/` | Orquestador y bucle principal |
| `llm/` | Adaptadores: Ollama, llama.cpp |
| `stt/` | Adaptadores: faster-whisper, whisper.cpp, Vosk |
| `tts/` | Adaptadores: Piper, Kokoro, XTTS, F5-TTS |
| `voicelab/` | Laboratorio de voces independiente |
| `memory/` | SQLite + base vectorial |
| `tools/` | Herramientas con permisos |
| `ui/` | Interfaz futurista |
| `docs/` | Notas y decisiones por fase |

## Fases

- [x] 0. Base y hardware
- [x] 1. Cerebro (LLM)
- [x] 2. Laboratorio de voces (TTS)
- [x] 3. Oído (STT)
- [x] 4. Conversación por voz
- [x] 5. Memoria persistente
- [x] 6. Herramientas
- [x] 7. Interfaz futurista
- [x] 8. Pulido (palabra de activación, ajustes en vivo y rutinas por voz; docs/fase8.md)

## Estado

Fases 0 a 8 completadas.

- **Cerebro, voz y oído** (fases 1 a 4): qwen3:8b vía Ollama, voz clonada con Kokoro y faster-whisper small en CPU. Conversación por voz con `python voice_chat.py --debug`.
- **Memoria** (fase 5): SQLite con vectores (bge-m3 en CPU), ver docs/fase5.md.
- **Herramientas** (fase 6): UniGym por voz y texto (18 herramientas) y la rutina "estoy en casa", ver docs/fase6.md.
- **Interfaz** (fase 7): web local con un orbe que se mueve con la voz real, `python jarvis_ui.py`, ver docs/fase7.md.

- **Pulido** (fase 8), ver docs/fase8.md:
  - Palabra de activación: solo atiende si dices «Jarvis» (`wake:` en `config.yaml`).
  - Ajustes en vivo desde la interfaz (engranaje): velocidad de voz, pausas, creatividad, etc. Se guardan en `data/settings.json`.
  - Rutinas por voz: «Jarvis, estoy en casa», «Jarvis, iniciamos» (reproduce música o video de `video/` en la web) y «Jarvis, abre estudios» (abre páginas, cada una en su monitor). Se definen en `config.yaml`, sección `routines`.
  - Interrupciones: escribir pausa la música y calla a JARVIS; «Jarvis, para la música».

Ideas para más adelante: barge-in por voz, auditoría 100 % offline, arranque con Windows y más secciones en la barra lateral.

## Uso rápido

`jarvis.bat` (doble clic) abre un menú con todos los comandos. Desde la terminal: `jarvis todo` (UniGym + interfaz), `jarvis ui`, `jarvis voz`, `jarvis chat`, `jarvis test`, `jarvis ayuda`. No hace falta activar el venv y abre Ollama si está cerrado.
