[CmdletBinding()]
param(
    [switch]$Force,
    [switch]$RemoveImages
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

function Invoke-DockerCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,
        [string]$LogFile,
        [switch]$IgnoreErrors
    )

    Write-ServerLog ("docker {0}" -f ($Arguments -join ' ')) 'CMD' $LogFile

    $tempStdOut = [System.IO.Path]::GetTempFileName()
    $tempStdErr = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath 'docker.exe' -ArgumentList $Arguments -NoNewWindow -Wait -PassThru -RedirectStandardOutput $tempStdOut -RedirectStandardError $tempStdErr

        $lines = @()
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                $lines += Get-Content -Path $tempFile -ErrorAction SilentlyContinue
            }
        }

        foreach ($line in $lines) {
            if ($null -eq $line) {
                continue
            }
            Write-ServerLog ([string]$line) 'DOCKER' $LogFile
        }

        if ($process.ExitCode -ne 0 -and -not $IgnoreErrors) {
            throw ("docker завершился с кодом {0}." -f $process.ExitCode)
        }

        return $lines
    }
    finally {
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

Assert-Windows
Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'reset'
$paths = Get-ServerPaths
$config = Get-ServerConfig

if (-not $Force) {
    Write-Host ''
    Write-Host 'Внимание: будет выполнен полный сброс серверного окружения ServeOne.' -ForegroundColor Yellow
    Write-Host 'Что будет удалено:' -ForegroundColor Yellow
    Write-Host '- контейнеры docker compose'
    Write-Host '- volume PostgreSQL'
    Write-Host '- файл .env.server'
    Write-Host '- setup/runtime diagnostics в .server-state'
    Write-Host '- текущие runtime-логи'
    Write-Host ''
    $confirmation = Read-Host 'Для подтверждения введи RESET'
    if ($confirmation -ne 'RESET') {
        Write-ServerLog 'Сброс отменён пользователем.' 'WARN' $logFile
        exit 1
    }
}

Write-ServerLog 'Запущен полный сброс серверного окружения.' 'WARN' $logFile

Stop-LogFollowers -LogFile $logFile

$dockerReady = $false
if (Test-CommandAvailable 'docker') {
    try {
        Assert-DockerReady -LogFile $logFile
        $dockerReady = $true
    }
    catch {
        Write-ServerLog ("Docker недоступен: {0}" -f $_.Exception.Message) 'WARN' $logFile
    }
}
else {
    Write-ServerLog 'Docker CLI не найден. Будут очищены только локальные файлы состояния.' 'WARN' $logFile
}

$composeProjectName = 'serveone_server'
if (Test-Path $paths.EnvFile) {
    $envMap = Read-KeyValueFile -Path $paths.EnvFile
    if ($envMap.Contains('COMPOSE_PROJECT_NAME') -and -not [string]::IsNullOrWhiteSpace([string]$envMap['COMPOSE_PROJECT_NAME'])) {
        $composeProjectName = [string]$envMap['COMPOSE_PROJECT_NAME']
    }
}

if ($dockerReady -and (Test-Path $paths.ComposeFile)) {
    if (Test-Path $paths.EnvFile) {
        Invoke-DockerCompose -Arguments @('down', '-v', '--remove-orphans') -LogFile $logFile -IgnoreErrors | Out-Null
    }
    else {
        Write-ServerLog '.env.server уже отсутствует. Выполняю docker compose down через project name.' 'WARN' $logFile
        Invoke-DockerCommand -Arguments @('compose', '-p', $composeProjectName, '-f', $paths.ComposeFile, 'down', '-v', '--remove-orphans') -LogFile $logFile -IgnoreErrors | Out-Null
    }

    if ($RemoveImages) {
        Write-ServerLog 'Удаляю локальные docker images проекта ServeOne.' 'WARN' $logFile
        foreach ($imageName in @(
            '{0}-backend:latest' -f $composeProjectName,
            '{0}-frontend:latest' -f $composeProjectName,
            '{0}-proxy:latest' -f $composeProjectName
        )) {
            Invoke-DockerCommand -Arguments @('image', 'rm', $imageName) -LogFile $logFile -IgnoreErrors | Out-Null
        }
    }
}

foreach ($filePath in @(
    $paths.EnvFile,
    $paths.SetupStatePath,
    $paths.RuntimeStatePath,
    $paths.DiagnosticsJsonPath,
    $paths.DiagnosticsTextPath,
    $paths.ManualPortForwardPath
)) {
    if (Test-Path $filePath) {
        Remove-Item -Path $filePath -Force -ErrorAction SilentlyContinue
        Write-ServerLog ("Удалён файл: {0}" -f $filePath) 'INFO' $logFile
    }
}

foreach ($logName in @('proxy-current.log', 'frontend-current.log', 'backend-current.log', 'db-current.log')) {
    $currentLog = Join-Path $paths.LogDir $logName
    if (Test-Path $currentLog) {
        Remove-Item -Path $currentLog -Force -ErrorAction SilentlyContinue
        Write-ServerLog ("Удалён runtime-лог: {0}" -f $currentLog) 'INFO' $logFile
    }
}

Remove-RuntimeState
Write-ServerLog 'Полный сброс завершён.' 'INFO' $logFile
Write-ServerLog 'Следующий шаг: запусти setup_server.bat, затем start_server.bat -Rebuild.' 'INFO' $logFile
