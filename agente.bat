@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
  start "" ".venv\Scripts\pythonw.exe" -m agente
) else (
  ".venv\Scripts\python.exe" -m agente %*
)
