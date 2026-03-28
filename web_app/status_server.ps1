[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows
Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'status'
$paths = Get-ServerPaths
$config = Get-ServerConfig

$setupState = Get-SetupState
if (-not $setupState) {
    Write-ServerLog 'Setup ещё не выполнялся. Запусти setup_server.bat.' 'ERROR' $logFile
    exit 1
}

$port = [int]$setupState.Port
$externalPort = if ($setupState.ExternalPort) { [int]$setupState.ExternalPort } elseif ($setupState.Network.ExternalPort) { [int]$setupState.Network.ExternalPort } else { $port }
$urls = Get-LocalUrls -LocalIp $setupState.Network.LocalIp -Port $port -ExternalIp $setupState.Network.ExternalIp -ExternalPort $externalPort
$dockerInstalled = Test-CommandAvailable 'docker'
$dockerReady = $false
if ($dockerInstalled) {
    try {
        Assert-DockerReady -LogFile $logFile
        $dockerReady = $true
    }
    catch {
        $dockerReady = $false
    }
}

$composePs = @()
if ($dockerReady) {
    $composePs = @(Get-ComposePs -LogFile $logFile)
}

$localProbe = Test-HttpEndpoint -Url ($urls.LocalUrl + $config.loginPath)
$lanProbe = Test-HttpEndpoint -Url ($urls.LanUrl + $config.loginPath)
$healthProbe = Test-HttpEndpoint -Url ($urls.LocalUrl + $config.healthPath)
$wanProbe = Test-WanPort -ExternalIp $setupState.Network.ExternalIp -Port $externalPort
$firewall = Get-FirewallStatus -Port $port
$upnp = Get-UpnpMappingStatus -Port $port -Description $config.upnpDescription
$portOwners = @(Get-PortOwner -Port $port)
$runtimeState = Get-RuntimeState

Write-Host ''
Write-Host '=== ServeOne Server Status ==='
Write-Host ("Setup выполнен: {0}" -f $setupState.CompletedAt)
Write-Host ("Docker установлен: {0}" -f $(if ($dockerInstalled) { 'да' } else { 'нет' }))
Write-Host ("Docker daemon: {0}" -f $(if ($dockerReady) { 'доступен' } else { 'недоступен' }))
Write-Host ("Локальный адрес: {0}" -f $urls.LocalUrl)
Write-Host ("LAN адрес: {0}" -f $urls.LanUrl)
Write-Host ("Внешний адрес: {0}" -f $(if ($urls.WanUrl) { $urls.WanUrl } else { 'не определён' }))
Write-Host ("Firewall: {0}" -f $(if ($firewall.Exists) { 'правило найдено' } else { 'правило не найдено' }))
Write-Host ("UPnP: {0}" -f $upnp.Message)
Write-Host ("Localhost login: {0}" -f $(if ($localProbe.Ok) { 'ok' } else { 'fail' }))
Write-Host ("LAN login: {0}" -f $(if ($lanProbe.Ok) { 'ok' } else { 'fail' }))
Write-Host ("Health API: {0}" -f $(if ($healthProbe.Ok) { 'ok' } else { 'fail' }))
Write-Host ("Внешний порт: {0}" -f $wanProbe.Message)

if ($portOwners.Count -gt 0) {
    Write-Host ''
    Write-Host 'Порт слушают:'
    foreach ($owner in $portOwners) {
        Write-Host ("- {0} (PID {1})" -f $owner.ProcessName, $owner.ProcessId)
    }
}

if ($composePs.Count -gt 0) {
    Write-Host ''
    Write-Host 'docker compose ps:'
    foreach ($item in $composePs) {
        $propertyNames = @($item.PSObject.Properties | Select-Object -ExpandProperty Name -ErrorAction SilentlyContinue)
        if ($propertyNames -contains 'Service') {
            $health = if (($propertyNames -contains 'Health') -and $item.Health) { $item.Health } else { 'n/a' }
            Write-Host ("- {0}: {1} | health={2}" -f $item.Service, $item.State, $health)
        }
        elseif ($propertyNames -contains 'Raw') {
            Write-Host $item.Raw
        }
    }
}

Write-Host ''
Write-Host 'Логи:'
foreach ($name in @('proxy-current.log', 'frontend-current.log', 'backend-current.log', 'db-current.log')) {
    $filePath = Join-Path $paths.LogDir $name
    Write-Host ("- {0}: {1}" -f $name, $(if (Test-Path $filePath) { 'есть' } else { 'нет' }))
}

$statusPayload = [pscustomobject]@{
    GeneratedAt = (Get-Date).ToString('s')
    DockerInstalled = $dockerInstalled
    DockerReady = $dockerReady
    LocalProbe = $localProbe
    LanProbe = $lanProbe
    HealthProbe = $healthProbe
    WanProbe = $wanProbe
    Firewall = $firewall
    Upnp = $upnp
    PortOwners = $portOwners
    Compose = $composePs
    RuntimeState = $runtimeState
}
Save-JsonFile -InputObject $statusPayload -Path (Join-Path $paths.StateDir 'status-latest.json')
Write-ServerLog 'Статус сохранён в .server-state\status-latest.json.' 'INFO' $logFile
