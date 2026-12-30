@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0start-local.ps1"
if errorlevel 1 (
  echo CellTrack could not start. Please check the console message above.
  pause
  exit /b 1
)
