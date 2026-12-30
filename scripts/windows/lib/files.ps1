# In a checkout the entry scripts live in scripts/windows, independent of the current directory.
function Get-CellTrackSourceRoot([string]$EntryDir) {
    $source = Split-Path -Parent (Split-Path -Parent $EntryDir)
    foreach ($file in @('backend\manage.py','frontend\package.json','docs\windows.md')) {
        if (!(Test-Path -LiteralPath (Join-Path $source $file) -PathType Leaf)) {
            throw "Incomplete source checkout: missing $file under $source"
        }
    }
    return $source
}

# Only ship code and freshly compiled assets. Do not copy developer settings or research data.
function Copy-CellTrackSource([string]$From, [string]$To) {
    # This helper and the verifier are adjacent in both the checkout and the extracted ZIP.
    $tools = Join-Path $To 'windows'
    [IO.Directory]::CreateDirectory($tools) | Out-Null
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'verify_runtime.py') -Destination $tools
    foreach ($name in @('backend\manage.py','backend\launch_local.py','backend\requirements.txt')) {
        $dest = Join-Path $To $name
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest)) | Out-Null
        Copy-Item -LiteralPath (Join-Path $From $name) -Destination $dest
    }
    foreach ($sub in @('backend\api','backend\backend','libs\ultralytics','docs\examples')) {
        $path = Join-Path $From $sub
        foreach ($file in Get-ChildItem -LiteralPath $path -Recurse -File) {
            if ($file.Name -like 'test*.py' -or $file.Name -eq 'setup.py') { continue }
            if ($file.Extension -ne '.py' -and !($sub -eq 'libs\ultralytics' -and
                ($file.Name -eq 'LICENSE' -or $file.Extension -eq '.yaml'))) { continue }
            $dest = Join-Path $To $file.FullName.Substring($From.Length + 1)
            [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest)) | Out-Null
            Copy-Item -LiteralPath $file.FullName -Destination $dest
        }
    }
}

function Remove-CellTrackBuildTemp([string]$ParentDir, [string]$WorkDir) {
    $parent = (Resolve-Path -LiteralPath $ParentDir).Path
    $resolved = (Resolve-Path -LiteralPath $WorkDir).Path
    if ([IO.Path]::GetDirectoryName($resolved) -ne $parent -or
        [IO.Path]::GetFileName($resolved) -notmatch '^(web|package)-[0-9a-f]{32}$' -or
        ((Get-Item -LiteralPath $resolved -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected build path: $resolved"
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}

function Build-CellTrackClient([string]$From, [string]$To, [switch]$UseInstalledNodeModules) {
    $frontend = Join-Path $From 'frontend'
    $npm = (Get-Command npm.cmd -ErrorAction Stop).Source
    $work = Join-Path $frontend ("build\web-" + [guid]::NewGuid().ToString('N'))
    [IO.Directory]::CreateDirectory($work) | Out-Null
    $pushed = $false
    try {
        foreach ($name in @('src','public','vite.config.ts','package.json','package-lock.json',
                            'tsconfig.json','tsconfig.app.json','tsconfig.node.json','index.html','env.d.ts')) {
            Copy-Item -LiteralPath (Join-Path $frontend $name) -Destination $work -Recurse
        }
        Push-Location -LiteralPath $work
        $pushed = $true
        if ($UseInstalledNodeModules) {
            if (!(Test-Path -LiteralPath (Join-Path $frontend 'node_modules\.bin\vite.cmd'))) {
                throw 'Run npm ci in frontend or omit -UseInstalledNodeModules.'
            }
        } else {
            Invoke-CellTrackProgram $npm @('ci','--no-audit','--no-fund')
        }
        Invoke-CellTrackProgram $npm @('run','build')
        [IO.Directory]::CreateDirectory((Join-Path $To 'frontend')) | Out-Null
        Copy-Item -LiteralPath (Join-Path $work 'dist') -Destination (Join-Path $To 'frontend\dist') -Recurse
    } finally {
        if ($pushed) { Pop-Location }
        Remove-CellTrackBuildTemp (Join-Path $frontend 'build') $work
    }
}

function Copy-CellTrackClient([string]$From, [string]$To) {
    $dist = Join-Path $From 'frontend\dist'
    foreach ($file in Get-ChildItem -LiteralPath $dist -Recurse -File) {
        $name = $file.FullName.Substring($dist.Length + 1)
        if ($name -notin @('index.html','favicon.ico') -and !$name.StartsWith('assets\')) {
            throw "Unexpected web asset: $name"
        }
        $dest = Join-Path $To "frontend\dist\$name"
        [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($dest)) | Out-Null
        Copy-Item -LiteralPath $file.FullName -Destination $dest
    }
}
