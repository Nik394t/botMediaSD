[CmdletBinding()]
param(
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows
Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'start'
$paths = Get-ServerPaths
$config = Get-ServerConfig

if (-not (Test-Path $paths.EnvFile) -or -not (Test-Path $paths.SetupStatePath)) {
    throw 'Сначала выполни setup_server.bat. Серверный env-файл или setup-state не найдены.'
}

Assert-DockerInstalled -LogFile $logFile
Assert-DockerReady -LogFile $logFile

$envMap = Read-KeyValueFile -Path $paths.EnvFile
$port = [int]$envMap['PROXY_PORT']
$proxyRunning = Test-ContainerRunning -ContainerName $config.proxyContainerName
if (-not $proxyRunning) {
    $owners = @(Get-PortOwner -Port $port)
    if ($owners.Count -gt 0) {
        foreach ($owner in $owners) {
            Write-ServerLog ("Порт {0} уже слушает процесс {1} (PID {2})." -f $port, $owner.ProcessName, $owner.ProcessId) 'ERROR' $logFile
        }
        throw 'Нужный порт уже занят. Останови конфликтующий процесс или измени порт в .env.server и заново выполни setup.'
    }
}

$needsBuild = $Rebuild
if (-not $needsBuild) {
    try {
        $imageOutput = Invoke-DockerCompose -Arguments @('images', '-q') -LogFile $logFile -IgnoreErrors
        $normalizedImageOutput = @($imageOutput | ForEach-Object { [string]$_ })
        $imageErrors = @($normalizedImageOutput | Where-Object { $_ -match 'No such image|Error response from daemon' })
        $imageIds = @($normalizedImageOutput | Where-Object { -not [string]::IsNullOrWhiteSpace($_) -and $_ -notmatch 'No such image|Error response from daemon' })
        $needsBuild = ($imageIds.Count -eq 0 -or $imageErrors.Count -gt 0)
    }
    catch {
        $needsBuild = $true
    }
}

if ($needsBuild) {
    Write-ServerLog 'Запускаю стек с пересборкой production-образов.' 'WARN' $logFile
    try {
        Invoke-DockerCompose -Arguments @('up', '-d', '--build') -LogFile $logFile | Out-Null
    }
    catch {
        Write-ServerLog 'docker compose up --build завершился ошибкой. Пытаюсь выгрузить логи backend и db.' 'ERROR' $logFile
        Invoke-DockerCompose -Arguments @('logs', '--tail', '120', 'backend', 'db') -LogFile $logFile -IgnoreErrors | Out-Null
        throw
    }
}
else {
    Write-ServerLog 'Запускаю production-стек без пересборки.' 'INFO' $logFile
    try {
        Invoke-DockerCompose -Arguments @('up', '-d') -LogFile $logFile | Out-Null
    }
    catch {
        Write-ServerLog 'docker compose up завершился ошибкой. Пытаюсь выгрузить логи backend и db.' 'ERROR' $logFile
        Invoke-DockerCompose -Arguments @('logs', '--tail', '120', 'backend', 'db') -LogFile $logFile -IgnoreErrors | Out-Null
        throw
    }
}

$setupState = Get-SetupState
$localIp = $setupState.Network.LocalIp
$externalIp = $setupState.Network.ExternalIp
$externalPort = if ($setupState.ExternalPort) { [int]$setupState.ExternalPort } elseif ($setupState.Network.ExternalPort) { [int]$setupState.Network.ExternalPort } else { $port }
$urls = Get-LocalUrls -LocalIp $localIp -Port $port -ExternalIp $externalIp -ExternalPort $externalPort

$healthOk = Wait-HttpEndpoint -Url ($urls.LocalUrl + $config.healthPath) -TimeoutSec 180 -LogFile $logFile
$loginOk = Wait-HttpEndpoint -Url ($urls.LocalUrl + $config.loginPath) -TimeoutSec 180 -LogFile $logFile
if (-not $healthOk -or -not $loginOk) {
    Write-ServerLog 'Стек поднялся, но HTTP health-check не прошёл. Проверь logs\*.log и status_server.bat.' 'ERROR' $logFile
    Invoke-DockerCompose -Arguments @('logs', '--tail', '120', 'backend', 'db', 'frontend', 'proxy') -LogFile $logFile -IgnoreErrors | Out-Null
    throw 'Приложение не прошло стартовый health-check.'
}

$followers = Start-LogFollowers -LogFile $logFile
$runtimeState = [pscustomobject]@{
    StartedAt = (Get-Date).ToString('s')
    Port = $port
    Urls = $urls
    LogFollowers = $followers
}
Save-RuntimeState -State $runtimeState

$firewall = Get-FirewallStatus -Port $port
$upnpStatus = Get-UpnpMappingStatus -Port $port -Description $config.upnpDescription
$wanProbe = Test-WanPort -ExternalIp $externalIp -Port $externalPort

Write-ServerLog 'ServeOne запущен.' 'INFO' $logFile
Write-ServerLog ("Localhost: {0}" -f $urls.LocalUrl) 'INFO' $logFile
Write-ServerLog ("LAN: {0}" -f $urls.LanUrl) 'INFO' $logFile
if ($urls.WanUrl) {
    Write-ServerLog ("Возможный внешний URL: {0}" -f $urls.WanUrl) 'INFO' $logFile
}
Write-ServerLog ("Firewall: {0}" -f $(if ($firewall.Exists) { 'правило активно' } else { 'правило не найдено' })) 'INFO' $logFile
Write-ServerLog ("UPnP: {0}" -f $upnpStatus.Message) 'INFO' $logFile
Write-ServerLog ("Проверка внешнего порта: {0}" -f $wanProbe.Message) 'INFO' $logFile
Write-ServerLog 'Для диагностики используй status_server.bat, для остановки — stop_server.bat.' 'INFO' $logFile
