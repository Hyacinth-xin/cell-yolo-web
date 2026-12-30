# Private runtime only. Never activate, modify or remove a machine-wide Python.
function Invoke-CellTrackProgram([string]$Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed ($LASTEXITCODE): $Executable $($Arguments -join ' ')"
    }
}

function Install-CellTrackRuntime([string]$Root, [string]$Requirements) {
    $version = '0.9.18'
    $wheelHash = 'c82b0e2e36b33e2146fba5f0ae6906b9679b3b5fe6a712e5d624e45e441e58e9'
    $url = 'https://files.pythonhosted.org/packages/11/0b/50e13ebc1eedb36d88524b7740f78351be33213073e3faf81ac8925d0c6e/uv-0.9.18-py3-none-win_amd64.whl'
    $wheel = Join-Path $Root "uv-$version.whl"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if (!(Test-Path -LiteralPath $wheel) -or (Get-FileHash -LiteralPath $wheel).Hash -ne $wheelHash) {
        Write-Host 'Downloading the Windows runtime manager...'
        $ProgressPreference = 'SilentlyContinue'
        $part = "$wheel.$([guid]::NewGuid().ToString('N')).part"
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $part -TimeoutSec 300
        if ((Get-FileHash -LiteralPath $part).Hash -ne $wheelHash) { throw 'uv checksum mismatch.' }
        Move-Item -LiteralPath $part -Destination $wheel -Force
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($wheel)
    $uv = Join-Path $Root "uv-$version.exe"
    try {
        $entry = $archive.GetEntry("uv-$version.data/scripts/uv.exe")
        if (!$entry) { throw 'uv.exe missing in the verified wheel.' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $uv, $true)
    } finally {
        $archive.Dispose()
    }

    $env:UV_PYTHON_INSTALL_DIR = Join-Path $Root 'python'
    $env:UV_CACHE_DIR = Join-Path $Root 'cache'
    $env:UV_NO_CONFIG = '1'
    $env:UV_HTTP_TIMEOUT = '300'
    $env:RUST_LOG = 'error'
    $runtime = Get-CellTrackRuntimePath $Root $Requirements
    $python = Join-Path $runtime 'Scripts\python.exe'
    if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
        Write-Host 'Preparing a private 64-bit Python 3.8.20...'
        Invoke-CellTrackProgram $uv @('venv','--managed-python','--python','3.8.20',$runtime)
    }
    Write-Host 'Installing dependencies. The first download includes PyTorch and can take several minutes.'
    Invoke-CellTrackProgram $uv @('pip','install','--python',$python,'-r',$Requirements)
    Invoke-CellTrackProgram $uv @('pip','check','--python',$python)
}

function Get-CellTrackRuntimePath([string]$Root, [string]$Requirements) {
    $key = (Get-FileHash -LiteralPath $Requirements).Hash.Substring(0,16)
    return Join-Path $Root "venv-38-$key"
}
