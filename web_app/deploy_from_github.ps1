[CmdletBinding()]
param(
    [string]$ProjectPath = 'D:\web_app',
    [switch]$Rebuild,
    [switch]$RunSetupIfMissing
)

$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path $ProjectPath).Path
Set-Location $projectRoot

function Invoke-ServeOneScript {
    param(
        [Parameter(Mandatory = $true)][string]$ScriptName,
        [string[]]$Arguments = @()
    )

    $scriptPath = Join-Path $projectRoot $ScriptName
    if (-not (Test-Path $scriptPath)) {
        throw ("Script not found: {0}" -f $scriptPath)
    }

    Write-Host (">>> {0} {1}" -f $ScriptName, ($Arguments -join ' '))
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $scriptPath @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("{0} exited with code {1}" -f $ScriptName, $LASTEXITCODE)
    }
}

function Show-LatestLogs {
    $logsDir = Join-Path $projectRoot 'logs'
    if (-not (Test-Path $logsDir)) {
        return
    }

    Write-Host ''
    Write-Host 'Recent logs:'
    Get-ChildItem -Path $logsDir -Filter '*.log' -File -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending |
        Select-Object -First 4 |
        ForEach-Object {
            Write-Host ''
            Write-Host ("--- {0} ---" -f $_.Name)
            Get-Content -Path $_.FullName -Tail 40 -ErrorAction SilentlyContinue
        }
}

$envFile = Join-Path $projectRoot '.env.server'
$setupState = Join-Path $projectRoot '.server-state\setup-state.json'

try {
    if ((-not (Test-Path $envFile)) -or (-not (Test-Path $setupState))) {
        if (-not $RunSetupIfMissing) {
            throw 'Initial setup is missing on the server. Run setup_server.bat once manually or enable -RunSetupIfMissing.'
        }

        Invoke-ServeOneScript -ScriptName 'setup_server.ps1'
    }

    $startArgs = @()
    if ($Rebuild) {
        $startArgs += '-Rebuild'
    }

    Invoke-ServeOneScript -ScriptName 'start_server.ps1' -Arguments $startArgs
    Invoke-ServeOneScript -ScriptName 'status_server.ps1'
}
catch {
    Write-Host ''
    Write-Host ("Deployment failed: {0}" -f $_.Exception.Message)

    try {
        Invoke-ServeOneScript -ScriptName 'collect_server_report.ps1'
    }
    catch {
        Write-Host ("Failed to collect report: {0}" -f $_.Exception.Message)
    }

    Show-LatestLogs
    throw
}
