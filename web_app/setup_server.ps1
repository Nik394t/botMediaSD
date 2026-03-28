[CmdletBinding()]
param(
    [switch]$InstallMissingTools,
    [switch]$SkipUpnp,
    [int]$PreferredPort
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows

if (-not (Test-IsAdministrator)) {
    $argumentList = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $PSCommandPath)
    if ($InstallMissingTools) { $argumentList += '-InstallMissingTools' }
    if ($SkipUpnp) { $argumentList += '-SkipUpnp' }
    if ($PreferredPort) { $argumentList += @('-PreferredPort', [string]$PreferredPort) }

    Start-Process -FilePath 'powershell.exe' -Verb RunAs -ArgumentList $argumentList | Out-Null
    exit 0
}

Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'setup'
$paths = Get-ServerPaths
$config = Get-ServerConfig

Write-ServerLog 'Первичная подготовка ServeOne для Windows-сервера начата.' 'INFO' $logFile
Write-ServerLog 'Обнаруженный production-стек: Docker Compose + nginx proxy + Next.js frontend + FastAPI backend + PostgreSQL.' 'INFO' $logFile
Write-ServerLog 'Node.js и Python на самом Windows-хосте не требуются: они уже внутри Docker-образов проекта.' 'INFO' $logFile

if ($InstallMissingTools -and -not (Test-CommandAvailable 'docker')) {
    if (Test-CommandAvailable 'winget') {
        Write-ServerLog 'Пробую установить Docker Desktop через winget.' 'WARN' $logFile
        & winget install -e --id Docker.DockerDesktop --accept-package-agreements --accept-source-agreements 2>&1 | ForEach-Object {
            Write-ServerLog ([string]$_) 'WINGET' $logFile
        }
        if ($LASTEXITCODE -ne 0) {
            throw 'Автоустановка Docker Desktop завершилась с ошибкой.'
        }
        Write-ServerLog 'Docker Desktop установлен. Теперь запусти Docker Desktop, дождись запуска Engine и снова запусти setup.' 'WARN' $logFile
        exit 0
    }
    else {
        throw 'Docker не найден, а winget недоступен. Установи Docker Desktop вручную и повтори setup.'
    }
}

Assert-DockerInstalled -LogFile $logFile
Assert-DockerReady -LogFile $logFile

$network = Get-PrimaryNetworkInfo -PreferredLocalIp $config.preferredLocalIp
$preferredLocalIp = ''
if ($config.PSObject.Properties.Name -contains 'preferredLocalIp') {
    $preferredLocalIp = [string]$config.preferredLocalIp
}
if ($preferredLocalIp -and $network.LocalIp -ne $preferredLocalIp) {
    Write-ServerLog ("preferredLocalIp {0} не найден. Использую фактический локальный IP {1}." -f $preferredLocalIp, $network.LocalIp) 'WARN' $logFile
}
$externalIp = Get-ExternalIp
$externalPort = if ($config.externalPort) { [int]$config.externalPort } else { $null }
$existingEnv = Read-KeyValueFile -Path $paths.EnvFile
$preferredPortFromEnv = $null
if ($existingEnv.Contains('PROXY_PORT')) {
    [void][int]::TryParse([string]$existingEnv['PROXY_PORT'], [ref]$preferredPortFromEnv)
}
$desiredPort = if ($PreferredPort) { [int]$PreferredPort } elseif ($config.preferredPort) { [int]$config.preferredPort } elseif ($preferredPortFromEnv) { [int]$preferredPortFromEnv } else { 80 }

$selectedPort = $null
if ($preferredPortFromEnv -and (Test-ContainerRunning -ContainerName $config.proxyContainerName) -and ([int]$preferredPortFromEnv -eq [int]$desiredPort)) {
    Write-ServerLog ("Обнаружен уже запущенный proxy-контейнер. Сохраняю текущий порт {0}." -f $preferredPortFromEnv) 'INFO' $logFile
    $selectedPort = [int]$preferredPortFromEnv
}
else {
    if ($preferredPortFromEnv -and (Test-ContainerRunning -ContainerName $config.proxyContainerName) -and ([int]$preferredPortFromEnv -ne [int]$desiredPort)) {
        Write-ServerLog ("Обнаружен уже запущенный proxy-контейнер на старом порту {0}. Переключаю конфигурацию на порт {1}." -f $preferredPortFromEnv, $desiredPort) 'WARN' $logFile
    }
    $selectedPort = Select-ServerPort -PreferredPort $desiredPort -FallbackPorts ([int[]]$config.fallbackPorts) -LogFile $logFile
}

$resolvedExternalPort = if ($externalPort) { $externalPort } else { $selectedPort }
$envMap = Build-ServerEnv -Port $selectedPort -LocalIp $network.LocalIp -ExternalIp $externalIp -ExternalPort $resolvedExternalPort -LogFile $logFile
Write-KeyValueFile -Map $envMap -Path $paths.EnvFile
Write-ServerLog ("Создан/обновлён серверный env-файл: {0}" -f $paths.EnvFile) 'INFO' $logFile

Invoke-DockerCompose -Arguments @('config') -LogFile $logFile | Out-Null
Write-ServerLog 'docker-compose.server.yml и .env.server успешно провалидированы.' 'INFO' $logFile

Write-ServerLog 'Собираю production-образы проекта.' 'INFO' $logFile
Invoke-DockerCompose -Arguments @('build') -LogFile $logFile | Out-Null

$firewallRuleName = Ensure-FirewallRule -Port $selectedPort -LogFile $logFile
$firewallStatus = Get-FirewallStatus -Port $selectedPort

$upnpResult = [pscustomobject]@{
    Attempted = $false
    Success = $false
    Status = [pscustomobject]@{
        Supported = $false
        Configured = $false
        Message = 'UPnP не проверялся.'
    }
}
if ($config.manualPortForwardEnabled) {
    Write-ServerLog 'В server_config.json включён режим ручного проброса порта. UPnP автоматически пропускаю.' 'INFO' $logFile
    $upnpResult = [pscustomobject]@{
        Attempted = $false
        Success = $false
        Status = [pscustomobject]@{
            Supported = $false
            Configured = $true
            Message = 'Ручной проброс порта включён в server_config.json.'
        }
    }
}
elseif (-not $SkipUpnp) {
    $upnpResult = Ensure-UpnpMapping -LocalIp $network.LocalIp -Port $selectedPort -Description $config.upnpDescription -LogFile $logFile
}
else {
    Write-ServerLog 'UPnP пропущен по параметру -SkipUpnp.' 'WARN' $logFile
}

$urls = Get-LocalUrls -LocalIp $network.LocalIp -Port $selectedPort -ExternalIp $externalIp -ExternalPort $resolvedExternalPort
$wanProbe = Test-WanPort -ExternalIp $externalIp -Port $resolvedExternalPort

$diagnostic = [pscustomobject]@{
    GeneratedAt = (Get-Date).ToString('s')
    Port = $selectedPort
    Network = [pscustomobject]@{
        InterfaceAlias = $network.InterfaceAlias
        InterfaceIndex = $network.InterfaceIndex
        LocalIp = $network.LocalIp
        Gateway = $network.Gateway
        ExternalIp = $externalIp
        ExternalPort = $resolvedExternalPort
        RouterIp = $config.routerIp
    }
    Urls = $urls
    Firewall = $firewallStatus
    Upnp = if ($upnpResult.Status) { $upnpResult.Status } else { [pscustomobject]@{ Supported = $false; Configured = $false; Message = 'UPnP не настроен.' } }
    WanProbe = $wanProbe
}
Write-DiagnosticsFiles -Diagnostic $diagnostic -LogFile $logFile

$setupState = [pscustomobject]@{
    CompletedAt = (Get-Date).ToString('s')
    Port = $selectedPort
    FirewallRuleName = $firewallRuleName
    Network = $diagnostic.Network
    Urls = $diagnostic.Urls
    Upnp = $diagnostic.Upnp
    ExternalPort = $resolvedExternalPort
}
Save-SetupState -State $setupState

Write-ServerLog 'Подготовка завершена.' 'INFO' $logFile
Write-ServerLog ("Локальный URL: {0}" -f $urls.LocalUrl) 'INFO' $logFile
Write-ServerLog ("LAN URL: {0}" -f $urls.LanUrl) 'INFO' $logFile
if ($urls.WanUrl) {
    Write-ServerLog ("Возможный внешний URL: {0}" -f $urls.WanUrl) 'INFO' $logFile
}
Write-ServerLog ("Диагностика: {0}" -f $paths.DiagnosticsTextPath) 'INFO' $logFile
Write-ServerLog 'Следующий шаг: запусти start_server.bat.' 'INFO' $logFile
