$ErrorActionPreference = "Stop"

$BundleDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$StatePath = Join-Path $BundleDir "run_state.json"

if (-not (Test-Path $StatePath)) {
    Write-Host "run_state.json not found. Nothing to stop."
    exit 0
}

$state = Get-Content $StatePath -Raw | ConvertFrom-Json
$stopped = @()

foreach ($item in @(
    @{ Name = "Tunnel"; Pid = $state.tunnelPid },
    @{ Name = "Backend"; Pid = $state.backendPid }
)) {
    $processId = [int]($item.Pid)
    if ($processId -le 0) {
        continue
    }

    try {
        $proc = Get-Process -Id $processId -ErrorAction Stop
        Stop-Process -Id $processId -Force -ErrorAction Stop
        $stopped += "$($item.Name) PID $processId"
    } catch {
    }
}

Remove-Item $StatePath -Force -ErrorAction SilentlyContinue

if ($stopped.Count -eq 0) {
    Write-Host "No active processes found by stored PIDs."
} else {
    Write-Host "Stopped:"
    foreach ($line in $stopped) {
        Write-Host " - $line"
    }
}
