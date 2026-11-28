@echo off
rem TDF Map Editor installer: puts "TDF Map Editor" in the Start menu and on the desktop. The shortcut runs launcher.ps1,
rem which finds the editor wherever Steam keeps its Workshop download (or the copy this was run from). Nothing else changes.
setlocal
set "DEST=%LOCALAPPDATA%\TDF Map Editor"
if not exist "%DEST%" mkdir "%DEST%"
copy /y "%~dp0launcher.ps1" "%DEST%\launcher.ps1" >nul || (echo Could not copy launcher.ps1 & pause & exit /b 1)
if exist "%DEST%\editor_path.txt" del "%DEST%\editor_path.txt"
rem run from inside a full copy of the editor (GitHub): remember that copy
if exist "%~dp0..\tdf_map_editor.json" (for %%I in ("%~dp0..") do echo %%~fI> "%DEST%\editor_path.txt")
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = New-Object -ComObject WScript.Shell; foreach ($f in @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))) {" ^
  " $l = $s.CreateShortcut((Join-Path $f 'TDF Map Editor.lnk')); $l.TargetPath = 'powershell.exe';" ^
  " $l.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"' + $env:DEST + '\launcher.ps1\"';" ^
  " $l.WorkingDirectory = $env:DEST; $l.Description = 'TDF Map Editor'; $l.IconLocation = $env:SystemRoot + '\System32\imageres.dll,109'; $l.Save() }"
if errorlevel 1 (echo The shortcuts could not be made. & pause & exit /b 1)
echo.
echo Installed. Start "TDF Map Editor" from the Start menu or the desktop.
if exist "%DEST%\editor_path.txt" (echo It starts the copy in %~dp0..) else (echo It starts the editor from your Steam Workshop subscription.)
echo To remove it, run uninstall.bat.
pause
