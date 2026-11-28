@echo off
rem Lanzador de JARVIS: doble clic abre el menu; "jarvis ui", "jarvis test", etc. desde la terminal.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" jarvis.py %*
) else (
    python jarvis.py %*
)
if errorlevel 1 if "%~1"=="" pause
