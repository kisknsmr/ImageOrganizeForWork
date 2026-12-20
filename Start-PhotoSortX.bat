@echo off
setlocal
cd /d "%~dp0"
set "EXE=%~dp0app\src-tauri\target\release\photosortx_app.exe"
if not exist "%EXE%" (
  echo PhotoSortX release binary not found: %EXE%
  echo Build it with: cd app ^&^& npm run tauri -- build
  pause
  exit /b 1
)
set "PHOTOSORTX_API_PORT=18765"
start "" "%EXE%"
endlocal
