# TDF Map Editor launcher (copied to %LOCALAPPDATA%\TDF Map Editor by install.bat; the shortcuts run it).
# Finds the editor every time it starts, so it keeps working when Steam moves or updates it:
#   1. a copy chosen at install time (editor_path.txt: a GitHub copy install.bat was run from)
#   2. the Steam Workshop download: every Steam library's steamapps\workshop\content\1839950\<item>\ holding tdf_map_editor.json
# If the editor is already running, it only opens the page.
$ErrorActionPreference = 'SilentlyContinue'
$AppId = '1839950'; $Port = 8780; $Marker = 'tdf_map_editor.json'
Add-Type -AssemblyName System.Windows.Forms
function Say($m) { [System.Windows.Forms.MessageBox]::Show($m, 'TDF Map Editor') | Out-Null }
$c = New-Object Net.Sockets.TcpClient
try { $c.Connect('127.0.0.1', $Port); $c.Close(); Start-Process "http://localhost:$Port/v2/"; exit 0 } catch { }
$found = $null
$cfg = Join-Path $PSScriptRoot 'editor_path.txt'
if (Test-Path $cfg) { $p = (Get-Content $cfg -Raw).Trim().TrimEnd('\'); if ($p -and (Test-Path (Join-Path $p $Marker))) { $found = $p } }
if (-not $found) {
  $roots = @()
  $sp = (Get-ItemProperty 'HKCU:\Software\Valve\Steam').SteamPath
  if ($sp) {
    $sp = $sp -replace '/', '\'; $roots += $sp
    $vdf = Join-Path $sp 'steamapps\libraryfolders.vdf'
    if (Test-Path $vdf) { foreach ($m in [regex]::Matches((Get-Content $vdf -Raw), '"path"\s+"([^"]+)"')) { $roots += ($m.Groups[1].Value -replace '\\\\', '\') } }
  }
  foreach ($r in ($roots | Select-Object -Unique)) {
    $d = Join-Path $r "steamapps\workshop\content\$AppId"
    if (-not (Test-Path $d)) { continue }
    foreach ($i in (Get-ChildItem $d -Directory)) { if (Test-Path (Join-Path $i.FullName $Marker)) { $found = $i.FullName; break } }
    if ($found) { break }
  }
}
if (-not $found) {
  Say "The map editor was not found.`n`nSubscribe to it on its Steam Workshop page and let Steam finish downloading it, then start it again.`n`n(Using a copy from GitHub instead? Run install.bat from inside that copy.)"
  exit 1
}
Start-Process -FilePath (Join-Path $found 'Start map editor.bat') -WorkingDirectory $found
