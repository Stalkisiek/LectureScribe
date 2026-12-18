@echo off
echo Installing LectureScribe. The first download is several GB.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1"
if errorlevel 1 (
  echo Installation failed. Check the message above and try again.
  pause
  exit /b 1
)
pause
