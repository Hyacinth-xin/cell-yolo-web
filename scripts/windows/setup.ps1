#requires -Version 5.1
# Windows single-user installation. Package and source checkouts use the same installer.
[CmdletBinding()]
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'CellTrack'),
    [string]$PythonExe,
    [switch]$UseInstalledNodeModules,
    [switch]$NoShortcut,
    [switch]$Launch
)
$ErrorActionPreference = 'Stop'
if (![Environment]::Is64BitOperatingSystem -or ![Environment]::Is64BitProcess) {
    throw 'Run this installer in 64-bit Windows PowerShell on Windows x64.'
}
$bundle = Join-Path $PSScriptRoot 'bundle.json'
$prebuilt = Test-Path -LiteralPath $bundle -PathType Leaf
$helpers = if ($prebuilt) { 'windows' } else { 'lib' }
. (Join-Path $PSScriptRoot "$helpers\runtime.ps1")
. (Join-Path $PSScriptRoot "$helpers\files.ps1")
$sourceRoot = if ($prebuilt) { $PSScriptRoot } else { Get-CellTrackSourceRoot $PSScriptRoot }
$root = [IO.Path]::GetFullPath($InstallDir).TrimEnd('\')
if (!$root -or $root -eq $sourceRoot -or $root -match '^[A-Za-z]:$') {
    throw 'Choose a dedicated installation folder, separate from the application source.'
}
if ((Test-Path -LiteralPath $root) -and !(Test-Path -LiteralPath (Join-Path $root '.celltrack-install')) -and
    (Get-ChildItem -LiteralPath $root -Force | Select-Object -First 1)) {
    throw "The installation folder is not empty and is not managed by CellTrack: $root"
}
[IO.Directory]::CreateDirectory($root) | Out-Null
$lock = [IO.File]::Open((Join-Path $root '.celltrack-install'),'OpenOrCreate','ReadWrite','None')
$log = Join-Path $root 'install.log'
try {
    Start-Transcript -Path $log -Append | Out-Null
    Write-Host "[1/4] Preparing CellTrack in $root"
    $release = [guid]::NewGuid().ToString('N').Substring(0,16)
    if ($prebuilt) { $release = (Get-FileHash -LiteralPath $bundle).Hash.Substring(0,16) }
    $app = Join-Path $root "releases\$release"
    if (!(Test-Path -LiteralPath (Join-Path $app '.ready'))) {
        Copy-CellTrackSource $sourceRoot $app
        if ($prebuilt) {
            Copy-CellTrackClient $sourceRoot $app
        } else {
            Write-Host 'Source checkout detected. Building frontend using Node.js and npm...'
            Build-CellTrackClient $sourceRoot $app -UseInstalledNodeModules:$UseInstalledNodeModules
        }
    }
    if ($prebuilt) {
        $expected = Get-Content -LiteralPath $bundle -Raw -Encoding UTF8 | ConvertFrom-Json
        foreach ($file in $expected.files) {
            $path = Join-Path $app $file.path
            if ((Get-FileHash -LiteralPath $path).Hash -ne $file.sha256) {
                throw "Application file is damaged. Extract a new copy of the ZIP: $($file.path)"
            }
        }
    }

    Write-Host '[2/4] Preparing the Python runtime...'
    $requirements = Join-Path $app 'backend\requirements.txt'
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONUTF8 = '1'
    $env:PYTHONHOME = $null
    $env:PYTHONPATH = $null
    if ($PythonExe) {
        # Explicit developer option. Never install into a user-supplied interpreter.
        $python = (Resolve-Path -LiteralPath $PythonExe).Path
    } else {
        $runtime = Join-Path $root 'runtime'
        [IO.Directory]::CreateDirectory($runtime) | Out-Null
        Install-CellTrackRuntime $runtime $requirements
        $python = Join-Path (Get-CellTrackRuntimePath $runtime $requirements) 'Scripts\python.exe'
    }
    Write-Host '[3/4] Verifying dependencies, web assets and the local SQLite database...'
    $env:CELLTRACK_DATA_DIR = Join-Path $root 'data'
    $env:CELLTRACK_FRONTEND_DIR = Join-Path $app 'frontend\dist'
    $env:MPLCONFIGDIR = Join-Path $env:CELLTRACK_DATA_DIR 'matplotlib'
    $env:YOLO_CONFIG_DIR = Join-Path $env:CELLTRACK_DATA_DIR 'ultralytics'
    [IO.Directory]::CreateDirectory($env:CELLTRACK_DATA_DIR) | Out-Null
    Invoke-CellTrackProgram $python @('-s','-B','-X','utf8',(Join-Path $app 'windows\verify_runtime.py'))
    Invoke-CellTrackProgram $python @('-s','-B','-X','utf8',(Join-Path $app 'backend\launch_local.py'),'--check')

    Write-Host '[4/4] Publishing the verified release...'
    foreach ($name in @('Start.cmd','start-local.ps1')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $root $name) -Force
    }
    [IO.File]::WriteAllText((Join-Path $app '.ready'),$release)
    $pointer = Join-Path $root 'current.json'
    $metadata = @{ release = $release; python = $python } | ConvertTo-Json
    [IO.File]::WriteAllText("$pointer.new",$metadata)
    if (Test-Path -LiteralPath $pointer) {
        [IO.File]::Replace("$pointer.new",$pointer,"$pointer.previous")
    } else {
        [IO.File]::Move("$pointer.new",$pointer)
    }
    if (!$NoShortcut) {
        try {
            $shell = New-Object -ComObject WScript.Shell
            $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'CellTrack.lnk'))
            $link.TargetPath = Join-Path $root 'Start.cmd'
            $link.WorkingDirectory = $root
            $link.Save()
        } catch {
            Write-Warning "Desktop shortcut not available. Run $root\Start.cmd"
        }
    }
    Write-Host "CellTrack installed. Start using $root\Start.cmd"
    Write-Host "Application data: $env:CELLTRACK_DATA_DIR"
} finally {
    $lock.Dispose()
    Stop-Transcript -ErrorAction SilentlyContinue | Out-Null
}
if ($Launch) { & (Join-Path $root 'start-local.ps1') -InstallDir $root }
