#requires -Version 5.1
[CmdletBinding()]
param([switch]$UseInstalledNodeModules)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'lib\runtime.ps1')
. (Join-Path $PSScriptRoot 'lib\files.ps1')
Add-Type -AssemblyName System.IO.Compression.FileSystem

$sourceRoot = Get-CellTrackSourceRoot $PSScriptRoot
$build = Join-Path $sourceRoot 'build'
$work = Join-Path $build ('package-' + [guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($work) | Out-Null
try {
    Copy-CellTrackSource $sourceRoot $work
    Build-CellTrackClient $sourceRoot $work -UseInstalledNodeModules:$UseInstalledNodeModules

    $files = foreach ($file in Get-ChildItem -LiteralPath $work -File -Recurse | Sort-Object FullName) {
        $path = $file.FullName.Substring($work.Length + 1)
        if ($path -match '(^|\\)\.|\.env|\.pt$|\.pyc$|\.sqlite3$|node_modules|__pycache__|\.map$') {
            throw "Unexpected file in release: $path"
        }
        [ordered]@{ path = $path; sha256 = (Get-FileHash -LiteralPath $file.FullName).Hash }
    }
    $metadata = [ordered]@{ format = 1; files = @($files) } | ConvertTo-Json -Depth 4
    [IO.File]::WriteAllText((Join-Path $work 'bundle.json'),$metadata)

    # Keep the public ZIP layout independent of the developer checkout.
    foreach ($name in @('setup.ps1','start-local.ps1','Start.cmd','Install.cmd')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination $work
    }
    foreach ($name in @('files.ps1','runtime.ps1')) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot "lib\$name") -Destination (Join-Path $work 'windows')
    }
    Copy-Item -LiteralPath (Join-Path $sourceRoot 'docs\windows.md') -Destination (Join-Path $work 'README.md')
    $id = Get-Date -Format 'yyyyMMdd-HHmmss'
    $zip = Join-Path $build "CellTrack-Windows-x64-$id.zip"
    [IO.Compression.ZipFile]::CreateFromDirectory($work, $zip)
    $hash = (Get-FileHash -LiteralPath $zip).Hash
    [IO.File]::WriteAllText("$zip.sha256", "$hash  $([IO.Path]::GetFileName($zip))")
    Write-Host "ZIP: $zip"
    Write-Host "SHA256: $hash"
} finally {
    Remove-CellTrackBuildTemp $build $work
}
