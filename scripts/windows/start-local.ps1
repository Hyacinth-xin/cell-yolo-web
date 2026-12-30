#requires -Version 5.1
[CmdletBinding()]
param([string]$InstallDir, [switch]$Check, [switch]$NoBrowser, [int]$Port = -1)
$ErrorActionPreference = 'Stop'
if (!$InstallDir) {
    $InstallDir = if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'current.json')) {
        $PSScriptRoot
    } else { Join-Path $env:LOCALAPPDATA 'CellTrack' }
}
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$pointer = Join-Path $InstallDir 'current.json'
if (!(Test-Path -LiteralPath $pointer -PathType Leaf)) { throw 'Please run Install.cmd first.' }
$current = Get-Content -LiteralPath $pointer -Raw -Encoding UTF8 | ConvertFrom-Json
$backend = Join-Path $InstallDir "releases\$($current.release)\backend"
$env:CELLTRACK_FRONTEND_DIR = Join-Path $InstallDir "releases\$($current.release)\frontend\dist"
$env:CELLTRACK_DATA_DIR = Join-Path $InstallDir 'data'
$env:PYTHONNOUSERSITE = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONHOME = $null
$env:PYTHONPATH = $null
$env:YOLO_AUTOINSTALL = 'False'
$arguments = @('-s','-B','-X','utf8',(Join-Path $backend 'launch_local.py'))
if ($Check) { $arguments += '--check' }
if ($NoBrowser) { $arguments += '--no-browser' }
if ($Port -ge 0) { $arguments += @('--port',"$Port") }
Push-Location -LiteralPath $backend
try {
    & $current.python @arguments
    if ($LASTEXITCODE -ne 0) { throw "CellTrack exited ($LASTEXITCODE)." }
} finally {
    Pop-Location
}
