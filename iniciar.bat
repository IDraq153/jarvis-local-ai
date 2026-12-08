@echo off
rem IA local en segundo plano. Se apaga desde la web: Ajustes, Apagar IA local.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo No encuentro el entorno .venv en esta carpeta.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" servidor.py --abrir
