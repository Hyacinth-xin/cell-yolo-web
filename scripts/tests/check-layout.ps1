#requires -Version 5.1
# Read-only. No application code is executed and the ZIP stays compressed.
[CmdletBinding()]
param([string]$Archive)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$windows = Join-Path $repo 'scripts\windows'
$commands = @{ 'Install.cmd' = 'setup.ps1'; 'Start.cmd' = 'start-local.ps1' }

function Test-CellTrackLauncher([string]$Name, [string]$Text) {
    $target = '-File "%~dp0' + $commands[$Name] + '"'
    if (!$Text.Contains($target)) { throw "$Name should use $target" }
}

$paths = @('docs\QUICK-START.md','docs\windows.md','scripts\unix\setup.sh',
           'backend\manage.py','backend\launch_local.py','frontend\package.json')
foreach ($name in @('Install.cmd','Start.cmd','setup.ps1','start-local.ps1','build-windows.ps1',
                    'smoke_test.py','lib\files.ps1','lib\runtime.ps1','lib\verify_runtime.py')) {
    $paths += "scripts\windows\$name"
}
foreach ($name in $paths) {
    $path = Join-Path $repo $name
    if (!(Test-Path -LiteralPath $path -PathType Leaf)) { throw "Missing file: $path" }
    if ($name.EndsWith('.ps1')) {
        $errors = $null
        [void][Management.Automation.Language.Parser]::ParseFile($path, [ref]$null, [ref]$errors)
        if ($errors) { throw "$name failed to parse: $errors" }
    }
}
foreach ($name in $commands.Keys) {
    Test-CellTrackLauncher $name (Get-Content -Raw -LiteralPath (Join-Path $windows $name))
}
Write-Host 'Source layout and launcher paths OK.'
if (!$Archive) { return }

$path = (Resolve-Path -LiteralPath $Archive).Path
if (Test-Path -LiteralPath "$path.sha256") {
    $expected = ((Get-Content -Raw -LiteralPath "$path.sha256") -split '\s+')[0]
    if ((Get-FileHash -LiteralPath $path).Hash -ne $expected) { throw 'ZIP checksum mismatch.' }
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::OpenRead($path)
try {
    $entries = @{}
    foreach ($item in $zip.Entries) { $entries.Add($item.FullName.Replace('/','\'), $item) }
    $shell = @('Install.cmd','Start.cmd','setup.ps1','start-local.ps1','README.md','bundle.json',
               'windows\files.ps1','windows\runtime.ps1')
    foreach ($name in $shell) {
        if (!$entries[$name].Length) { throw "Missing or empty ZIP entry: $name" }
        if ($commands.ContainsKey($name) -or $name -eq 'bundle.json') {
            $reader = [IO.StreamReader]::new($entries[$name].Open())
            try { $text = $reader.ReadToEnd() } finally { $reader.Dispose() }
            if ($name -eq 'bundle.json') { $bundle = $text | ConvertFrom-Json }
            else { Test-CellTrackLauncher $name $text }
        }
    }
    if ($bundle.format -ne 1) { throw 'Unknown bundle format.' }
    $verified = @{}
    foreach ($file in $bundle.files) {
        $name = $file.path.Replace('/','\')
        if (!$entries[$name] -or $shell -contains $name) { throw "Invalid manifest path: $name" }
        $stream = $entries[$name].Open()
        try { $hash = (Get-FileHash -InputStream $stream).Hash } finally { $stream.Dispose() }
        if ($hash -ne $file.sha256) { throw "File checksum mismatch: $name" }
        $verified.Add($name, $true)
    }
    foreach ($name in 'backend\launch_local.py','backend\requirements.txt','frontend\dist\index.html',
                      'windows\verify_runtime.py') {
        if (!$verified[$name]) { throw "Missing manifest entry: $name" }
    }
    if ($entries.Count -ne $shell.Count + $verified.Count) { throw 'ZIP contains unlisted files.' }
    Write-Host "ZIP entry points and $($verified.Count) payload checksums OK."
} finally {
    $zip.Dispose()
}
