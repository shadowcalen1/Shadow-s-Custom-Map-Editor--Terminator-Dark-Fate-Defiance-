@echo off
rem Removes what install.bat added: the two shortcuts and %LOCALAPPDATA%\TDF Map Editor. Your maps (Documents\TDF Map Editor)
rem and the editor itself are not touched.
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -Command "foreach ($f in @([Environment]::GetFolderPath('Programs'), [Environment]::GetFolderPath('Desktop'))) { Remove-Item -LiteralPath (Join-Path $f 'TDF Map Editor.lnk') -ErrorAction SilentlyContinue }"
if exist "%LOCALAPPDATA%\TDF Map Editor" rmdir /s /q "%LOCALAPPDATA%\TDF Map Editor"
echo Removed the shortcuts. Your maps in Documents\TDF Map Editor are still there.
pause
