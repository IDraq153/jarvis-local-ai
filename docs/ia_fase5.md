# IA local, Fase 5: pulido

## Arranque con doble clic

`iniciar.bat` usa el `.venv` del repo (no hace falta activarlo), abre Ollama si está cerrado, arranca
`servidor.py --abrir` y abre la web. Si ya estaba abierta, solo abre el navegador. Corre en segundo plano (`pythonw`):
se apaga desde Ajustes > Apagar IA local y el registro queda en `data/servidor.log`.

## Prueba 100 % offline

1. Apaga el Wi-Fi (y desconecta el cable).
2. Doble clic en `iniciar.bat`.
3. En otra PowerShell con el venv: `python scripts\check_offline.py`.

## Pendiente

- Acceso desde el celular (opcional, no hecho): exigiría clave, porque hoy el servidor solo escucha en 127.0.0.1.
