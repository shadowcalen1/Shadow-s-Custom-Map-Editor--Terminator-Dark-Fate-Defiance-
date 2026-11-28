@echo off
rem TDF Map Editor: starts the editor on http://localhost:8780/v2/ and opens it in your browser.
rem Keep this window open while you edit; closing it stops the editor. Your maps are in Documents\TDF Map Editor.
cd /d "%~dp0"
if exist "%~dp0python\python.exe" (
  "%~dp0python\python.exe" "%~dp0tools\layout\server.py" --v2 %*
) else (
  where py >nul 2>nul && (py -3 "%~dp0tools\layout\server.py" --v2 %*) || (python "%~dp0tools\layout\server.py" --v2 %*)
)
if errorlevel 1 pause
