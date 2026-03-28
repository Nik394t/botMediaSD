[CmdletBinding()]
param(
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

$stopArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'stop_server.ps1'))
$startArgs = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'start_server.ps1'))
if ($Rebuild) {
    $startArgs += '-Rebuild'
}

& powershell.exe @stopArgs
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& powershell.exe @startArgs
exit $LASTEXITCODE
