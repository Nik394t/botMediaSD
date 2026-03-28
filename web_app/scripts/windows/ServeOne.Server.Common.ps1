Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-ServerRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
}

function Get-ServerConfig {
    $hasCachedConfig = $null -ne (Get-Variable -Name ServerConfig -Scope Script -ErrorAction SilentlyContinue)
    if (-not $hasCachedConfig) {
        $configPath = Join-Path (Get-ServerRoot) 'server_config.json'
        $script:ServerConfig = Get-Content -Path $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'preferredLocalIp')) {
            $script:ServerConfig | Add-Member -NotePropertyName preferredLocalIp -NotePropertyValue ''
        }
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'routerIp')) {
            $script:ServerConfig | Add-Member -NotePropertyName routerIp -NotePropertyValue ''
        }
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'externalPort')) {
            $script:ServerConfig | Add-Member -NotePropertyName externalPort -NotePropertyValue $script:ServerConfig.preferredPort
        }
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'manualPortForwardEnabled')) {
            $script:ServerConfig | Add-Member -NotePropertyName manualPortForwardEnabled -NotePropertyValue $false
        }
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'portForwardServiceName')) {
            $script:ServerConfig | Add-Member -NotePropertyName portForwardServiceName -NotePropertyValue $script:ServerConfig.appName
        }
        if (-not ($script:ServerConfig.PSObject.Properties.Name -contains 'portForwardProtocol')) {
            $script:ServerConfig | Add-Member -NotePropertyName portForwardProtocol -NotePropertyValue 'TCP'
        }
    }

    return $script:ServerConfig
}

function Get-ServerPaths {
    $root = Get-ServerRoot
    $config = Get-ServerConfig
    $stateDir = Join-Path $root $config.stateDir
    $logDir = Join-Path $root $config.logDir

    return [pscustomobject]@{
        Root = $root
        ComposeFile = Join-Path $root $config.composeFile
        EnvFile = Join-Path $root $config.envFile
        EnvTemplate = Join-Path $root $config.envTemplate
        LogDir = $logDir
        StateDir = $stateDir
        SetupStatePath = Join-Path $stateDir 'setup-state.json'
        RuntimeStatePath = Join-Path $stateDir 'runtime-state.json'
        DiagnosticsJsonPath = Join-Path $stateDir 'diagnostics.json'
        DiagnosticsTextPath = Join-Path $stateDir 'diagnostics.txt'
        ManualPortForwardPath = Join-Path $stateDir 'manual-port-forward.txt'
        FollowLogsScript = Join-Path $root 'scripts\windows\follow-docker-logs.ps1'
    }
}

function Initialize-ServerDirectories {
    $paths = Get-ServerPaths
    foreach ($path in @($paths.LogDir, $paths.StateDir)) {
        if (-not (Test-Path $path)) {
            New-Item -ItemType Directory -Force -Path $path | Out-Null
        }
    }
}

function New-ServerLogFile {
    param(
        [Parameter(Mandatory = $true)]
        [string]$Prefix
    )

    $paths = Get-ServerPaths
    $timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    return Join-Path $paths.LogDir ("{0}-{1}.log" -f $Prefix, $timestamp)
}

function Write-ServerLog {
    param(
        [Parameter(Mandatory = $true)]
        [AllowEmptyString()]
        [string]$Message,
        [string]$Level = 'INFO',
        [string]$LogFile
    )

    $timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = "[{0}] [{1}] {2}" -f $timestamp, $Level.ToUpperInvariant(), $Message
    Write-Host $line
    if ($LogFile) {
        Add-Content -Path $LogFile -Value $line -Encoding UTF8
    }
}

function Save-JsonFile {
    param(
        [Parameter(Mandatory = $true)]
        [object]$InputObject,
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $json = $InputObject | ConvertTo-Json -Depth 8
    Set-Content -Path $Path -Value $json -Encoding UTF8
}

function Load-JsonFile {
    param([string]$Path)

    if (-not (Test-Path $Path)) {
        return $null
    }

    return Get-Content -Path $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Read-KeyValueFile {
    param([Parameter(Mandatory = $true)][string]$Path)

    $map = [ordered]@{}
    if (-not (Test-Path $Path)) {
        return $map
    }

    foreach ($line in Get-Content -Path $Path -Encoding UTF8) {
        if ([string]::IsNullOrWhiteSpace($line)) {
            continue
        }

        $trimmed = $line.Trim()
        if ($trimmed.StartsWith('#')) {
            continue
        }

        $separatorIndex = $line.IndexOf('=')
        if ($separatorIndex -lt 1) {
            continue
        }

        $key = $line.Substring(0, $separatorIndex).Trim()
        $value = $line.Substring($separatorIndex + 1).Trim()
        $map[$key] = $value
    }

    return $map
}

function Merge-KeyValueMaps {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Base,
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Overlay
    )

    $result = [ordered]@{}
    foreach ($key in $Base.Keys) {
        $result[$key] = $Base[$key]
    }
    foreach ($key in $Overlay.Keys) {
        $result[$key] = $Overlay[$key]
    }
    return $result
}

function Write-KeyValueFile {
    param(
        [Parameter(Mandatory = $true)]
        [System.Collections.IDictionary]$Map,
        [Parameter(Mandatory = $true)]
        [string]$Path
    )

    $lines = New-Object System.Collections.Generic.List[string]
    foreach ($key in $Map.Keys) {
        $lines.Add(("{0}={1}" -f $key, $Map[$key]))
    }

    Set-Content -Path $Path -Value $lines -Encoding UTF8
}

function New-RandomSecret {
    param([int]$Bytes = 32)

    $buffer = New-Object byte[] $Bytes
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($buffer)
    $rng.Dispose()

    return ([Convert]::ToBase64String($buffer)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Test-IsWindows {
    return [Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT
}

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Assert-Windows {
    if (-not (Test-IsWindows)) {
        throw 'Этот серверный контур рассчитан только на Windows.'
    }
}

function Test-CommandAvailable {
    param([Parameter(Mandatory = $true)][string]$Name)

    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Assert-DockerInstalled {
    param([string]$LogFile)

    if (-not (Test-CommandAvailable 'docker')) {
        Write-ServerLog 'Docker CLI не найден. Для этого проекта нужен Docker Desktop с Docker Compose v2.' 'ERROR' $LogFile
        Write-ServerLog 'Автоустановка не запускается молча. Можно установить вручную через https://www.docker.com/products/docker-desktop/ или winget install -e --id Docker.DockerDesktop' 'ERROR' $LogFile
        throw 'Docker Desktop не установлен.'
    }

    $output = & docker compose version 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-ServerLog 'docker compose v2 недоступен. Убедись, что установлен Docker Desktop с Compose plugin.' 'ERROR' $LogFile
        if ($output) {
            $output | ForEach-Object { Write-ServerLog $_ 'ERROR' $LogFile }
        }
        throw 'docker compose недоступен.'
    }

    Write-ServerLog 'Docker CLI и docker compose обнаружены.' 'INFO' $LogFile
}

function Assert-DockerReady {
    param([string]$LogFile)

    $output = & docker info 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-ServerLog 'Docker Desktop установлен, но daemon сейчас недоступен. Запусти Docker Desktop и дождись статуса Engine running.' 'ERROR' $LogFile
        if ($output) {
            $output | ForEach-Object { Write-ServerLog $_ 'ERROR' $LogFile }
        }
        throw 'Docker daemon недоступен.'
    }

    Write-ServerLog 'Docker daemon доступен.' 'INFO' $LogFile
}

function Get-ComposeBaseArgs {
    $paths = Get-ServerPaths
    return @('compose', '--env-file', $paths.EnvFile, '-f', $paths.ComposeFile)
}

function Invoke-DockerCompose {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments,
        [string]$LogFile,
        [switch]$IgnoreErrors
    )

    $baseArgs = Get-ComposeBaseArgs
    $allArgs = $baseArgs + $Arguments
    Write-ServerLog ("docker {0}" -f ($allArgs -join ' ')) 'CMD' $LogFile

    $tempStdOut = [System.IO.Path]::GetTempFileName()
    $tempStdErr = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath 'docker.exe' -ArgumentList $allArgs -NoNewWindow -Wait -PassThru -RedirectStandardOutput $tempStdOut -RedirectStandardError $tempStdErr
        $exitCode = $process.ExitCode

        $output = New-Object System.Collections.Generic.List[string]
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                foreach ($line in Get-Content -Path $tempFile -ErrorAction SilentlyContinue) {
                    $output.Add([string]$line)
                }
            }
        }
    }
    finally {
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
            }
        }
    }

    if ($output) {
        foreach ($line in $output) {
            if ($null -eq $line) {
                continue
            }
            Write-ServerLog ([string]$line) 'DOCKER' $LogFile
        }
    }

    if ($exitCode -ne 0 -and -not $IgnoreErrors) {
        throw ("docker compose завершился с кодом {0}." -f $exitCode)
    }

    return $output
}

function Test-ContainerRunning {
    param([Parameter(Mandatory = $true)][string]$ContainerName)

    if (-not (Test-CommandAvailable 'docker')) {
        return $false
    }

    $tempStdOut = [System.IO.Path]::GetTempFileName()
    $tempStdErr = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath 'docker.exe' -ArgumentList @('inspect', '-f', '{{.State.Running}}', $ContainerName) -NoNewWindow -Wait -PassThru -RedirectStandardOutput $tempStdOut -RedirectStandardError $tempStdErr
        if ($process.ExitCode -ne 0) {
            return $false
        }

        $output = ''
        if (Test-Path $tempStdOut) {
            $output = (Get-Content -Path $tempStdOut -ErrorAction SilentlyContinue | Out-String).Trim()
        }
        return $output -eq 'true'
    }
    finally {
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

function Get-ComposePs {
    param([string]$LogFile)

    try {
        $output = Invoke-DockerCompose -Arguments @('ps', '--format', 'json') -LogFile $LogFile
        $lines = @($output | ForEach-Object { [string]$_ } | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
        if ($lines.Count -eq 0) {
            return @()
        }

        $items = @()
        foreach ($line in $lines) {
            try {
                $items += ($line | ConvertFrom-Json)
            }
            catch {
                throw ("Не удалось разобрать docker compose ps JSON строку: {0}" -f $line)
            }
        }

        return @($items)
    }
    catch {
        Write-ServerLog 'Не удалось получить docker compose ps в JSON, использую текстовый режим.' 'WARN' $LogFile
        $textOutput = Invoke-DockerCompose -Arguments @('ps') -LogFile $LogFile -IgnoreErrors
        return ,([pscustomobject]@{ Raw = ($textOutput -join [Environment]::NewLine) })
    }
}

function Get-PortOwner {
    param([Parameter(Mandatory = $true)][int]$Port)

    $connections = @(Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
    if ($connections.Count -eq 0) {
        return @()
    }

    $items = @()
    foreach ($connection in $connections) {
        $process = Get-Process -Id $connection.OwningProcess -ErrorAction SilentlyContinue
        $items += [pscustomobject]@{
            Port = $Port
            ProcessId = $connection.OwningProcess
            ProcessName = if ($process) { $process.ProcessName } else { 'unknown' }
            LocalAddress = $connection.LocalAddress
        }
    }

    return @($items)
}

function Select-ServerPort {
    param(
        [int]$PreferredPort,
        [int[]]$FallbackPorts,
        [string]$LogFile
    )

    $candidates = New-Object System.Collections.Generic.List[int]
    foreach ($candidate in @($PreferredPort) + $FallbackPorts) {
        if ($candidate -and -not $candidates.Contains([int]$candidate)) {
            $candidates.Add([int]$candidate)
        }
    }

    foreach ($candidate in $candidates) {
        $owners = @(Get-PortOwner -Port $candidate)
        if ($owners.Count -eq 0) {
            Write-ServerLog ("Порт {0} свободен." -f $candidate) 'INFO' $LogFile
            return $candidate
        }

        foreach ($owner in $owners) {
            Write-ServerLog ("Порт {0} занят процессом {1} (PID {2})." -f $candidate, $owner.ProcessName, $owner.ProcessId) 'WARN' $LogFile
        }
    }

    throw 'Не найден свободный порт для публикации приложения.'
}

function Get-PrimaryNetworkInfo {
    param([string]$PreferredLocalIp)

    if ($PreferredLocalIp) {
        $preferred = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -eq $PreferredLocalIp } |
            Select-Object -First 1

        if ($preferred) {
            $preferredConfig = Get-NetIPConfiguration -InterfaceIndex $preferred.InterfaceIndex -ErrorAction SilentlyContinue
            return [pscustomobject]@{
                InterfaceAlias = $preferred.InterfaceAlias
                InterfaceIndex = $preferred.InterfaceIndex
                LocalIp = $preferred.IPAddress
                Gateway = if ($preferredConfig -and $preferredConfig.IPv4DefaultGateway) { $preferredConfig.IPv4DefaultGateway.NextHop } else { $null }
            }
        }
    }

    $route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Sort-Object -Property @{ Expression = 'RouteMetric'; Ascending = $true }, @{ Expression = 'InterfaceMetric'; Ascending = $true } |
        Select-Object -First 1

    if ($route) {
        $ipConfig = Get-NetIPConfiguration -InterfaceIndex $route.InterfaceIndex -ErrorAction SilentlyContinue
        if ($ipConfig -and $ipConfig.IPv4Address) {
            return [pscustomobject]@{
                InterfaceAlias = $ipConfig.InterfaceAlias
                InterfaceIndex = $route.InterfaceIndex
                LocalIp = $ipConfig.IPv4Address[0].IPAddress
                Gateway = if ($ipConfig.IPv4DefaultGateway) { $ipConfig.IPv4DefaultGateway.NextHop } else { $null }
            }
        }
    }

    $fallback = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object {
            $_.IPAddress -notlike '169.254.*' -and
            $_.IPAddress -ne '127.0.0.1' -and
            $_.PrefixOrigin -ne 'WellKnown'
        } |
        Select-Object -First 1

    if (-not $fallback) {
        throw 'Не удалось определить локальный IPv4 адрес.'
    }

    return [pscustomobject]@{
        InterfaceAlias = $fallback.InterfaceAlias
        InterfaceIndex = $fallback.InterfaceIndex
        LocalIp = $fallback.IPAddress
        Gateway = $null
    }
}

function Get-ExternalIp {
    $providers = @(
        'https://api.ipify.org?format=json',
        'https://ifconfig.me/ip'
    )

    foreach ($provider in $providers) {
        try {
            $response = Invoke-RestMethod -Uri $provider -Method Get -TimeoutSec 6
            if ($provider -like '*ipify*') {
                if ($response.ip) {
                    return [string]$response.ip
                }
            }
            elseif ($response) {
                return ([string]$response).Trim()
            }
        }
        catch {
            continue
        }
    }

    return $null
}

function Get-FirewallRuleName {
    param([Parameter(Mandatory = $true)][int]$Port)

    $config = Get-ServerConfig
    return ("{0} (TCP {1})" -f $config.firewallDisplayName, $Port)
}

function Ensure-FirewallRule {
    param(
        [Parameter(Mandatory = $true)][int]$Port,
        [string]$LogFile
    )

    $config = Get-ServerConfig
    $ruleName = Get-FirewallRuleName -Port $Port

    Get-NetFirewallRule -Group $config.firewallGroupName -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -ne $ruleName } |
        Remove-NetFirewallRule -ErrorAction SilentlyContinue | Out-Null

    $existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-ServerLog ("Правило Windows Firewall уже существует: {0}" -f $ruleName) 'INFO' $LogFile
        return $ruleName
    }

    New-NetFirewallRule -DisplayName $ruleName -Group $config.firewallGroupName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port -Profile Any | Out-Null
    Write-ServerLog ("Создано правило Windows Firewall: {0}" -f $ruleName) 'INFO' $LogFile
    return $ruleName
}

function Get-FirewallStatus {
    param([Parameter(Mandatory = $true)][int]$Port)

    $config = Get-ServerConfig
    $ruleName = Get-FirewallRuleName -Port $Port
    $rule = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
    if (-not $rule) {
        return [pscustomobject]@{
            Exists = $false
            Enabled = $false
            DisplayName = $ruleName
            Group = $config.firewallGroupName
        }
    }

    $portFilters = Get-NetFirewallRule -DisplayName $ruleName | Get-NetFirewallPortFilter
    $localPorts = @($portFilters | Select-Object -ExpandProperty LocalPort -ErrorAction SilentlyContinue)
    $enabledValues = @($rule | Select-Object -ExpandProperty Enabled -ErrorAction SilentlyContinue)

    return [pscustomobject]@{
        Exists = $true
        Enabled = ($enabledValues -contains 'True' -or $enabledValues -contains $true)
        DisplayName = $ruleName
        Group = $config.firewallGroupName
        LocalPorts = $localPorts
    }
}

function Get-UpnpCollection {
    try {
        $upnp = New-Object -ComObject HNetCfg.NATUPnP
        return $upnp.StaticPortMappingCollection
    }
    catch {
        return $null
    }
}

function Get-UpnpMappingStatus {
    param(
        [Parameter(Mandatory = $true)][int]$Port,
        [string]$Description
    )

    $collection = Get-UpnpCollection
    if (-not $collection) {
        return [pscustomobject]@{
            Supported = $false
            Configured = $false
            Message = 'UPnP недоступен на этом ПК или выключен на роутере.'
        }
    }

    try {
        foreach ($mapping in $collection) {
            if ($null -eq $mapping) {
                continue
            }

            $propertyNames = @($mapping.PSObject.Properties | Select-Object -ExpandProperty Name -ErrorAction SilentlyContinue)
            if ($propertyNames.Count -eq 0 -or $propertyNames -notcontains 'ExternalPort' -or $propertyNames -notcontains 'Protocol') {
                continue
            }

            if ($mapping.ExternalPort -eq $Port -and $mapping.Protocol -eq 'TCP') {
                return [pscustomobject]@{
                    Supported = $true
                    Configured = $true
                    InternalClient = $mapping.InternalClient
                    InternalPort = $mapping.InternalPort
                    Description = $mapping.Description
                    Message = if ($mapping.Description -eq $Description) { 'UPnP mapping найден.' } else { 'TCP mapping на этот порт уже существует, но создан не ServeOne.' }
                }
            }
        }
    }
    catch {
        return [pscustomobject]@{
            Supported = $false
            Configured = $false
            Message = ("UPnP обнаружен, но список пробросов не удалось прочитать: {0}" -f $_.Exception.Message)
        }
    }

    return [pscustomobject]@{
        Supported = $true
        Configured = $false
        Message = 'UPnP поддерживается, но mapping на этот порт не найден.'
    }
}

function Ensure-UpnpMapping {
    param(
        [Parameter(Mandatory = $true)][string]$LocalIp,
        [Parameter(Mandatory = $true)][int]$Port,
        [Parameter(Mandatory = $true)][string]$Description,
        [string]$LogFile
    )

    $status = Get-UpnpMappingStatus -Port $Port -Description $Description
    if (-not $status.Supported) {
        Write-ServerLog $status.Message 'WARN' $LogFile
        return [pscustomobject]@{
            Attempted = $true
            Success = $false
            Status = $status
        }
    }

    if ($status.Configured -and $status.Description -eq $Description -and $status.InternalClient -eq $LocalIp) {
        Write-ServerLog 'UPnP mapping уже существует и указывает на текущий ПК.' 'INFO' $LogFile
        return [pscustomobject]@{
            Attempted = $true
            Success = $true
            Status = $status
        }
    }

    if ($status.Configured -and $status.Description -ne $Description) {
        Write-ServerLog 'UPnP mapping на нужный внешний порт уже занят другим правилом. Автоматически не переписываю.' 'WARN' $LogFile
        return [pscustomobject]@{
            Attempted = $true
            Success = $false
            Status = $status
        }
    }

    $collection = Get-UpnpCollection
    try {
        $collection.Add($Port, 'TCP', $Port, $LocalIp, $true, $Description) | Out-Null
        Write-ServerLog ("UPnP mapping создан: внешний TCP {0} -> {1}:{2}" -f $Port, $LocalIp, $Port) 'INFO' $LogFile
        return [pscustomobject]@{
            Attempted = $true
            Success = $true
            Status = (Get-UpnpMappingStatus -Port $Port -Description $Description)
        }
    }
    catch {
        Write-ServerLog ("Не удалось создать UPnP mapping: {0}" -f $_.Exception.Message) 'WARN' $LogFile
        return [pscustomobject]@{
            Attempted = $true
            Success = $false
            Error = $_.Exception.Message
            Status = (Get-UpnpMappingStatus -Port $Port -Description $Description)
        }
    }
}

function Test-HttpEndpoint {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [int]$TimeoutSec = 5
    )

    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec
        return [pscustomobject]@{
            Ok = $true
            StatusCode = $response.StatusCode
            Message = 'ok'
        }
    }
    catch {
        $statusCode = $null
        if ($_.Exception.Response -and $_.Exception.Response.StatusCode) {
            $statusCode = [int]$_.Exception.Response.StatusCode
        }
        return [pscustomobject]@{
            Ok = $false
            StatusCode = $statusCode
            Message = $_.Exception.Message
        }
    }
}

function Wait-HttpEndpoint {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [int]$TimeoutSec = 180,
        [string]$LogFile
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    do {
        $probe = Test-HttpEndpoint -Url $Url -TimeoutSec 5
        if ($probe.Ok) {
            Write-ServerLog ("HTTP endpoint доступен: {0}" -f $Url) 'INFO' $LogFile
            return $true
        }

        Start-Sleep -Seconds 3
    }
    while ((Get-Date) -lt $deadline)

    Write-ServerLog ("Endpoint не дождался ответа: {0}" -f $Url) 'ERROR' $LogFile
    return $false
}

function Start-LogFollowers {
    param([string]$LogFile)

    $paths = Get-ServerPaths
    $config = Get-ServerConfig
    $followers = @(
        @{ Name = 'proxy'; Container = $config.proxyContainerName; File = (Join-Path $paths.LogDir 'proxy-current.log') },
        @{ Name = 'frontend'; Container = $config.frontendContainerName; File = (Join-Path $paths.LogDir 'frontend-current.log') },
        @{ Name = 'backend'; Container = $config.backendContainerName; File = (Join-Path $paths.LogDir 'backend-current.log') },
        @{ Name = 'db'; Container = $config.dbContainerName; File = (Join-Path $paths.LogDir 'db-current.log') }
    )

    Stop-LogFollowers -LogFile $LogFile
    $result = @()

    foreach ($follower in $followers) {
        if (-not (Test-ContainerRunning -ContainerName $follower.Container)) {
            Write-ServerLog ("Контейнер {0} пока не запущен, логгер не стартует." -f $follower.Container) 'WARN' $LogFile
            continue
        }

        $process = Start-Process -FilePath 'powershell.exe' -WindowStyle Hidden -PassThru -ArgumentList @(
            '-NoProfile',
            '-ExecutionPolicy', 'Bypass',
            '-File', $paths.FollowLogsScript,
            '-ContainerName', $follower.Container,
            '-OutputPath', $follower.File
        )

        Write-ServerLog ("Запущен логгер {0} (PID {1})." -f $follower.Name, $process.Id) 'INFO' $LogFile
        $result += [pscustomobject]@{
            Name = $follower.Name
            ContainerName = $follower.Container
            Pid = $process.Id
            FilePath = $follower.File
        }
    }

    return $result
}

function Stop-LogFollowers {
    param([string]$LogFile)

    $paths = Get-ServerPaths
    $runtimeState = Load-JsonFile -Path $paths.RuntimeStatePath
    if (-not $runtimeState -or -not $runtimeState.LogFollowers) {
        return
    }

    foreach ($logger in @($runtimeState.LogFollowers)) {
        try {
            $process = Get-Process -Id $logger.Pid -ErrorAction SilentlyContinue
            if ($process) {
                Stop-Process -Id $logger.Pid -Force -ErrorAction Stop
                Write-ServerLog ("Остановлен логгер {0} (PID {1})." -f $logger.Name, $logger.Pid) 'INFO' $LogFile
            }
        }
        catch {
            Write-ServerLog ("Не удалось остановить логгер {0}: {1}" -f $logger.Name, $_.Exception.Message) 'WARN' $LogFile
        }
    }
}

function Get-LocalUrls {
    param(
        [Parameter(Mandatory = $true)][string]$LocalIp,
        [Parameter(Mandatory = $true)][int]$Port,
        [string]$ExternalIp,
        [int]$ExternalPort = $Port
    )

    $wanUrl = $null
    if ($ExternalIp) {
        $wanUrl = "http://{0}:{1}" -f $ExternalIp, $ExternalPort
    }

    return [pscustomobject]@{
        LocalUrl = "http://127.0.0.1:{0}" -f $Port
        LanUrl = "http://{0}:{1}" -f $LocalIp, $Port
        WanUrl = $wanUrl
    }
}

function Test-WanPort {
    param(
        [string]$ExternalIp,
        [int]$Port
    )

    if (-not $ExternalIp) {
        return [pscustomobject]@{
            Tested = $false
            Reachable = $false
            Message = 'Внешний IP не определён.'
        }
    }

    $client = $null
    $waitHandle = $null
    try {
        $client = New-Object System.Net.Sockets.TcpClient
        $asyncResult = $client.BeginConnect($ExternalIp, $Port, $null, $null)
        $waitHandle = $asyncResult.AsyncWaitHandle
        $connected = $waitHandle.WaitOne(3000, $false)

        if (-not $connected) {
            return [pscustomobject]@{
                Tested = $true
                Reachable = $false
                Message = 'Внешний порт с этого ПК не подтверждён. Это может быть нормой при отсутствии NAT loopback, ручного проброса или белого IP.'
            }
        }

        $client.EndConnect($asyncResult)
        return [pscustomobject]@{
            Tested = $true
            Reachable = $true
            Message = 'Порт отвечает даже при проверке на внешний IP с самого ПК.'
        }
    }
    catch {
        return [pscustomobject]@{
            Tested = $true
            Reachable = $false
            Message = $_.Exception.Message
        }
    }
    finally {
        if ($waitHandle) {
            $waitHandle.Close()
        }
        if ($client) {
            $client.Close()
            $client.Dispose()
        }
    }
}

function Get-SetupState {
    return Load-JsonFile -Path (Get-ServerPaths).SetupStatePath
}

function Get-RuntimeState {
    return Load-JsonFile -Path (Get-ServerPaths).RuntimeStatePath
}

function Save-SetupState {
    param([Parameter(Mandatory = $true)][object]$State)
    Save-JsonFile -InputObject $State -Path (Get-ServerPaths).SetupStatePath
}

function Save-RuntimeState {
    param([Parameter(Mandatory = $true)][object]$State)
    Save-JsonFile -InputObject $State -Path (Get-ServerPaths).RuntimeStatePath
}

function Remove-RuntimeState {
    $path = (Get-ServerPaths).RuntimeStatePath
    if (Test-Path $path) {
        Remove-Item -Path $path -Force
    }
}

function Build-ServerEnv {
    param(
        [Parameter(Mandatory = $true)][int]$Port,
        [Parameter(Mandatory = $true)][string]$LocalIp,
        [string]$ExternalIp,
        [int]$ExternalPort = $Port,
        [string]$LogFile
    )

    $paths = Get-ServerPaths
    $template = Read-KeyValueFile -Path $paths.EnvTemplate
    $rootEnv = Read-KeyValueFile -Path (Join-Path $paths.Root '.env')
    $serverEnv = Read-KeyValueFile -Path $paths.EnvFile

    $merged = Merge-KeyValueMaps -Base $template -Overlay $serverEnv

    foreach ($safeKey in @(
        'FIRST_CREATOR_LOGIN',
        'FIRST_CREATOR_PASSWORD',
        'FIRST_CREATOR_FULL_NAME',
        'VAPID_PUBLIC_KEY',
        'VAPID_PRIVATE_KEY',
        'VAPID_SUBJECT',
        'NEXT_PUBLIC_APP_NAME'
    )) {
        if ((-not $merged[$safeKey]) -and $rootEnv[$safeKey]) {
            $merged[$safeKey] = $rootEnv[$safeKey]
        }
    }

    if (-not $merged['POSTGRES_DB']) { $merged['POSTGRES_DB'] = 'serveone' }
    if (-not $merged['POSTGRES_USER']) { $merged['POSTGRES_USER'] = 'serveone' }

    if (-not $merged['POSTGRES_PASSWORD'] -or $merged['POSTGRES_PASSWORD'] -like 'CHANGE_ME*') {
        $merged['POSTGRES_PASSWORD'] = New-RandomSecret -Bytes 24
        Write-ServerLog 'Сгенерирован новый POSTGRES_PASSWORD для .env.server.' 'INFO' $LogFile
    }

    if (-not $merged['JWT_SECRET'] -or $merged['JWT_SECRET'] -like 'CHANGE_ME*') {
        $merged['JWT_SECRET'] = New-RandomSecret -Bytes 48
        Write-ServerLog 'Сгенерирован новый JWT_SECRET для .env.server.' 'INFO' $LogFile
    }

    if (-not $merged['FIRST_CREATOR_LOGIN']) { $merged['FIRST_CREATOR_LOGIN'] = 'Nikki394t' }
    if (-not $merged['FIRST_CREATOR_PASSWORD'] -or $merged['FIRST_CREATOR_PASSWORD'] -like 'CHANGE_ME*') {
        $merged['FIRST_CREATOR_PASSWORD'] = 'Tfz+3940'
        Write-ServerLog 'Используется пароль создателя по текущему проекту. После первого входа его лучше сменить.' 'WARN' $LogFile
    }
    if (-not $merged['FIRST_CREATOR_FULL_NAME']) { $merged['FIRST_CREATOR_FULL_NAME'] = 'Creator' }

    $corsOrigins = New-Object System.Collections.Generic.List[string]
    foreach ($origin in @(
        ("http://localhost:{0}" -f $Port),
        ("http://127.0.0.1:{0}" -f $Port),
        ("http://{0}:{1}" -f $LocalIp, $Port)
    )) {
        if (-not $corsOrigins.Contains($origin)) {
            $corsOrigins.Add($origin)
        }
    }
    if ($ExternalIp) {
        $wanOrigin = "http://{0}:{1}" -f $ExternalIp, $ExternalPort
        if (-not $corsOrigins.Contains($wanOrigin)) {
            $corsOrigins.Add($wanOrigin)
        }
    }

    $merged['DATABASE_URL'] = "postgresql+psycopg://{0}:{1}@db:5432/{2}" -f $merged['POSTGRES_USER'], $merged['POSTGRES_PASSWORD'], $merged['POSTGRES_DB']
    $merged['BACKEND_CORS_ORIGINS'] = ($corsOrigins -join ',')
    $merged['FRONTEND_APP_URL'] = "http://{0}:{1}" -f $LocalIp, $Port
    $merged['AUTH_COOKIE_SECURE'] = 'false'
    $merged['AUTH_COOKIE_SAMESITE'] = 'lax'
    $merged['NEXT_PUBLIC_APP_NAME'] = 'ServeOne'
    if (-not $merged.Contains('NEXT_PUBLIC_API_BASE_URL')) { $merged['NEXT_PUBLIC_API_BASE_URL'] = '' }
    if (-not $merged.Contains('NEXT_PUBLIC_BASE_PATH')) { $merged['NEXT_PUBLIC_BASE_PATH'] = '' }
    $merged['BACKEND_INTERNAL_URL'] = 'http://backend:8000/api/v1'
    $merged['PROXY_PORT'] = [string]$Port
    $merged['COMPOSE_PROJECT_NAME'] = 'serveone_server'

    return $merged
}

function Write-DiagnosticsFiles {
    param(
        [Parameter(Mandatory = $true)][object]$Diagnostic,
        [string]$LogFile
    )

    $paths = Get-ServerPaths
    $config = Get-ServerConfig
    Save-JsonFile -InputObject $Diagnostic -Path $paths.DiagnosticsJsonPath

    $lines = @(
        'ServeOne Windows Server: итоговая диагностика',
        ('Сформировано: {0}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')),
        '',
        ('Локальный URL: {0}' -f $Diagnostic.Urls.LocalUrl),
        ('LAN URL: {0}' -f $Diagnostic.Urls.LanUrl),
        ('Возможный WAN URL: {0}' -f $(if ($Diagnostic.Urls.WanUrl) { $Diagnostic.Urls.WanUrl } else { 'не определён' })),
        ('Интерфейс: {0}' -f $Diagnostic.Network.InterfaceAlias),
        ('Локальный IP: {0}' -f $Diagnostic.Network.LocalIp),
        ('Шлюз: {0}' -f $(if ($Diagnostic.Network.Gateway) { $Diagnostic.Network.Gateway } else { 'не определён' })),
        ('Внешний IP: {0}' -f $(if ($Diagnostic.Network.ExternalIp) { $Diagnostic.Network.ExternalIp } else { 'не определён' })),
        ('IP роутера: {0}' -f $(if ($Diagnostic.Network.RouterIp) { $Diagnostic.Network.RouterIp } else { 'не указан' })),
        ('Порт приложения: {0}' -f $Diagnostic.Port),
        ('Внешний порт: {0}' -f $(if ($Diagnostic.Network.ExternalPort) { $Diagnostic.Network.ExternalPort } else { $Diagnostic.Port })),
        ('Firewall: {0}' -f $(if ($Diagnostic.Firewall.Exists) { 'правило создано' } else { 'правило не найдено' })),
        ('UPnP: {0}' -f $Diagnostic.Upnp.Message),
        ('Проверка WAN порта: {0}' -f $Diagnostic.WanProbe.Message),
        '',
        'Что ещё может понадобиться вручную:',
        '- если внешний доступ не появился, открой порт вручную в роутере;',
        '- если у провайдера серый IP / CGNAT, входящий доступ из интернета может быть невозможен;',
        '- без домена и HTTPS приложение будет работать по обычному HTTP.'
    )
    Set-Content -Path $paths.DiagnosticsTextPath -Value $lines -Encoding UTF8

    $manual = @(
        'ServeOne: ручной проброс порта в роутере',
        '',
        ('Имя правила/сервиса: {0}' -f $(if ($config.portForwardServiceName) { $config.portForwardServiceName } else { 'ServeOne' })),
        ('IP роутера: {0}' -f $(if ($config.routerIp) { $config.routerIp } else { 'не указан' })),
        ('Внутренний IP сервера: {0}' -f $Diagnostic.Network.LocalIp),
        ('Внутренний порт: {0}' -f $Diagnostic.Port),
        ('Внешний порт: {0}' -f $(if ($Diagnostic.Network.ExternalPort) { $Diagnostic.Network.ExternalPort } else { $Diagnostic.Port })),
        ('Протокол: {0}' -f $(if ($config.portForwardProtocol) { $config.portForwardProtocol } else { 'TCP' })),
        '',
        'Обычно нужный раздел в роутере называется так:',
        '- Port Forwarding',
        '- Virtual Server',
        '- NAT',
        '- Перенаправление портов',
        '',
        'После добавления правила проверь URL:',
        ('- LAN: {0}' -f $Diagnostic.Urls.LanUrl),
        ('- WAN: {0}' -f $(if ($Diagnostic.Urls.WanUrl) { $Diagnostic.Urls.WanUrl } else { 'не определён' })),
        '',
        'Если внешний доступ всё равно не работает, возможные причины:',
        '- UPnP выключен на роутере;',
        '- порт не проброшен вручную;',
        '- провайдер использует серый IP / CGNAT;',
        '- роутер не поддерживает NAT loopback, поэтому проверка с этого же ПК может быть ложной.'
    )
    Set-Content -Path $paths.ManualPortForwardPath -Value $manual -Encoding UTF8

    Write-ServerLog ("Диагностика сохранена: {0}" -f $paths.DiagnosticsTextPath) 'INFO' $LogFile
}
