[CmdletBinding()]
param(
    [switch]$TextOnly,
    [switch]$SkipModels,
    [string]$PythonExe
)

$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $voiceDeskVenv = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $voiceDeskVenv)) {
        if ($PythonExe) {
            & $PythonExe -m venv .venv
        } else {
            & py -3.13 -m venv .venv
        }
        if ($LASTEXITCODE -ne 0) {
            throw 'Install 64-bit Python 3.13, or pass its executable using -PythonExe.'
        }
    }
    & $voiceDeskVenv -c "import struct, sys; raise SystemExit(sys.version_info[:2] != (3, 13) or struct.calcsize('P') != 8)"
    if ($LASTEXITCODE -ne 0) { throw 'Use an environment with 64-bit CPython 3.13.' }

    $voiceDeskRequirements = @('-r', 'backend/requirements-test.txt')
    if (-not $TextOnly) { $voiceDeskRequirements += @('-r', 'backend/requirements-voice.txt') }
    & $voiceDeskVenv -m pip install --only-binary=:all: @voiceDeskRequirements
    if ($LASTEXITCODE -ne 0) { throw 'VoiceDesk dependency installation failed.' }
    if (-not ($TextOnly -or $SkipModels)) {
        & $voiceDeskVenv -m backend.app.download_models
        if ($LASTEXITCODE -ne 0) { throw 'Model download failed. Retry setup, or run with -SkipModels for text mode.' }
    }
    & $voiceDeskVenv -m pytest -q
    if ($LASTEXITCODE -ne 0) { throw 'VoiceDesk tests failed.' }
} finally {
    Pop-Location
}
