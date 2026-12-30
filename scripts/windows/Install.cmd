@echo off
setlocal
powershell.exe -NoLogo -NoProfile -ExecutionPolicy RemoteSigned -File "%~dp0setup.ps1" -Launch
if errorlevel 1 (
  echo Installation or startup failed. Please check the console and the install log.
  pause
  exit /b 1
)
