@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Uruchom Instaluj.ps1, aby zainstalowac program.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0studia.py"