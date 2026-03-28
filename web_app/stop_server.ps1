[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows
Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'stop'
$paths = Get-ServerPaths

Stop-LogFollowers -LogFile $logFile

if ((Test-Path $paths.EnvFile) -and (Test-CommandAvailable 'docker')) {
    try {
        Assert-DockerReady -LogFile $logFile
        Invoke-DockerCompose -Arguments @('down') -LogFile $logFile -IgnoreErrors | Out-Null
        Write-ServerLog 'Production-стек остановлен.' 'INFO' $logFile
    }
    catch {
        Write-ServerLog ("Не удалось корректно остановить docker compose: {0}" -f $_.Exception.Message) 'WARN' $logFile
    }
}
else {
    Write-ServerLog 'Docker или .env.server недоступны. Остановлены только локальные логгеры.' 'WARN' $logFile
}

Remove-RuntimeState
Write-ServerLog 'PID/lock-файлы очищены.' 'INFO' $logFile
