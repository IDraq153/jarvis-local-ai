"""Verifica el entorno de JARVIS: Python, GPU y herramientas externas."""
import platform
import shutil
import subprocess
import sys


def run(cmd):
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return (out.stdout or out.stderr).strip().splitlines()[0]
    except Exception as e:
        return f"no disponible ({e.__class__.__name__})"


print(f"Python      : {sys.version.split()[0]} ({platform.system()} {platform.release()})")
print(f"git         : {run(['git', '--version'])}")
print(f"ollama      : {run(['ollama', '--version']) if shutil.which('ollama') else 'no instalado'}")
print(f"nvidia-smi  : {run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader']) if shutil.which('nvidia-smi') else 'no encontrado'}")
