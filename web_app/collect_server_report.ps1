[CmdletBinding()]
param(
    [int]$Tail = 120,
    [switch]$OpenFolder
)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

function ConvertTo-ReportText {
    param([object]$Value)

    if ($null -eq $Value) {
        return ''
    }

    if ($Value -is [string]) {
        return ([string]$Value).TrimEnd()
    }

    return (($Value | Out-String -Width 240).TrimEnd())
}

function Mask-SensitiveText {
    param([string]$Text)

    if ([string]::IsNullOrWhiteSpace($Text)) {
        return $Text
    }

    $masked = [string]$Text
    $patterns = @(
        @{ Pattern = '(?im)^(POSTGRES_PASSWORD\s*=\s*).*$'; Replacement = '$1***REDACTED***' },
        @{ Pattern = '(?im)^(JWT_SECRET\s*=\s*).*$'; Replacement = '$1***REDACTED***' },
        @{ Pattern = '(?im)^(FIRST_CREATOR_PASSWORD\s*=\s*).*$'; Replacement = '$1***REDACTED***' },
        @{ Pattern = '(?im)^(VAPID_PRIVATE_KEY\s*=\s*).*$'; Replacement = '$1***REDACTED***' },
        @{ Pattern = '(?im)^(DATABASE_URL\s*=\s*postgresql\+psycopg://[^:\r\n]+:)[^@\r\n]+(@.*)$'; Replacement = '$1***REDACTED***$2' },
        @{ Pattern = '(?i)(postgresql\+psycopg://[^:\s]+:)[^@\s]+(@)'; Replacement = '$1***REDACTED***$2' },
        @{ Pattern = '(?im)("POSTGRES_PASSWORD"\s*:\s*").+?(")'; Replacement = '$1***REDACTED***$2' },
        @{ Pattern = '(?im)("JWT_SECRET"\s*:\s*").+?(")'; Replacement = '$1***REDACTED***$2' },
        @{ Pattern = '(?im)("FIRST_CREATOR_PASSWORD"\s*:\s*").+?(")'; Replacement = '$1***REDACTED***$2' },
        @{ Pattern = '(?im)("VAPID_PRIVATE_KEY"\s*:\s*").+?(")'; Replacement = '$1***REDACTED***$2' }
    )

    foreach ($entry in $patterns) {
        $masked = [regex]::Replace($masked, $entry.Pattern, $entry.Replacement)
    }

    return $masked
}

function Add-ReportSection {
    param(
        [Parameter(Mandatory = $true)][string]$Title,
        [string]$Content
    )

    [void]$script:ReportBuilder.AppendLine(("===== {0} =====" -f $Title))
    if ([string]::IsNullOrWhiteSpace($Content)) {
        [void]$script:ReportBuilder.AppendLine('(empty)')
    }
    else {
        [void]$script:ReportBuilder.AppendLine((Mask-SensitiveText -Text $Content))
    }
    [void]$script:ReportBuilder.AppendLine('')
}

function Invoke-NativeCapture {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments
    )

    $tempStdOut = [System.IO.Path]::GetTempFileName()
    $tempStdErr = [System.IO.Path]::GetTempFileName()
    try {
        $process = Start-Process -FilePath $FilePath -ArgumentList $Arguments -NoNewWindow -Wait -PassThru -RedirectStandardOutput $tempStdOut -RedirectStandardError $tempStdErr -ErrorAction Stop
        $chunks = @()

        if (Test-Path $tempStdOut) {
            $stdout = (Get-Content -Path $tempStdOut -ErrorAction SilentlyContinue | Out-String).TrimEnd()
            if (-not [string]::IsNullOrWhiteSpace($stdout)) {
                $chunks += $stdout
            }
        }

        if (Test-Path $tempStdErr) {
            $stderr = (Get-Content -Path $tempStdErr -ErrorAction SilentlyContinue | Out-String).TrimEnd()
            if (-not [string]::IsNullOrWhiteSpace($stderr)) {
                $chunks += ('--- stderr ---' + [Environment]::NewLine + $stderr)
            }
        }

        if ($process.ExitCode -ne 0) {
            $chunks += ("ExitCode: {0}" -f $process.ExitCode)
        }

        return (($chunks -join ([Environment]::NewLine + [Environment]::NewLine)).TrimEnd())
    }
    catch {
        return ("ERROR: {0}" -f $_.Exception.Message)
    }
    finally {
        foreach ($tempFile in @($tempStdOut, $tempStdErr)) {
            if (Test-Path $tempFile) {
                Remove-Item -Path $tempFile -Force -ErrorAction SilentlyContinue
            }
        }
    }
}

function Invoke-ScriptCapture {
    param([Parameter(Mandatory = $true)][scriptblock]$ScriptBlock)

    try {
        return (ConvertTo-ReportText -Value (& $ScriptBlock))
    }
    catch {
        return ("ERROR: {0}" -f $_.Exception.Message)
    }
}

function Get-TailText {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [int]$Tail = 80
    )

    if (-not (Test-Path $Path)) {
        return '(file not found)'
    }

    try {
        return ((Get-Content -Path $Path -Tail $Tail -ErrorAction Stop | Out-String).TrimEnd())
    }
    catch {
        return ("ERROR: {0}" -f $_.Exception.Message)
    }
}

function Format-SafeEnvFile {
    param([string]$Path)

    if (-not (Test-Path $Path)) {
        return '(file not found)'
    }

    $lines = Get-Content -Path $Path -Encoding UTF8
    return (($lines -join [Environment]::NewLine).TrimEnd())
}

Assert-Windows
Initialize-ServerDirectories
$logFile = New-ServerLogFile -Prefix 'collect'
$paths = Get-ServerPaths
$config = Get-ServerConfig
$setupState = Get-SetupState
$runtimeState = Get-RuntimeState
$timestamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$reportPath = Join-Path $paths.LogDir ("server-report-{0}.txt" -f $timestamp)
$script:ReportBuilder = New-Object System.Text.StringBuilder

Write-ServerLog 'Собираю расширенный отчёт по серверу.' 'INFO' $logFile

$port = $null
$externalPort = $null
$urls = $null
$localProbe = $null
$lanProbe = $null
$healthProbe = $null
$wanPortProbe = $null
$firewall = $null
$upnp = $null
$portOwners = @()
$composePs = @()
$preferredIp = ''
if ($config.PSObject.Properties.Name -contains 'preferredLocalIp') {
    $preferredIp = [string]$config.preferredLocalIp
}

if ($setupState) {
    $port = [int]$setupState.Port
    $externalPort = if ($setupState.ExternalPort) { [int]$setupState.ExternalPort } elseif ($setupState.Network.ExternalPort) { [int]$setupState.Network.ExternalPort } else { $port }
    $urls = Get-LocalUrls -LocalIp $setupState.Network.LocalIp -Port $port -ExternalIp $setupState.Network.ExternalIp -ExternalPort $externalPort
    $localProbe = Test-HttpEndpoint -Url ($urls.LocalUrl + $config.loginPath)
    $lanProbe = Test-HttpEndpoint -Url ($urls.LanUrl + $config.loginPath)
    $healthProbe = Test-HttpEndpoint -Url ($urls.LocalUrl + $config.healthPath)
    $wanPortProbe = Test-WanPort -ExternalIp $setupState.Network.ExternalIp -Port $externalPort
    $firewall = Get-FirewallStatus -Port $port
    $upnp = Get-UpnpMappingStatus -Port $port -Description $config.upnpDescription
    $portOwners = @(Get-PortOwner -Port $port)
}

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

if ($dockerReady) {
    $composePs = @(Get-ComposePs -LogFile $logFile)
}

$primaryNetwork = Invoke-ScriptCapture { Get-PrimaryNetworkInfo -PreferredLocalIp $preferredIp }
$liveExternalIp = Invoke-ScriptCapture { Get-ExternalIp }
$summaryLines = @(
    ("GeneratedAt: {0}" -f (Get-Date).ToString('s')),
    ("ComputerName: {0}" -f $env:COMPUTERNAME),
    ("UserName: {0}" -f $env:USERNAME),
    ("ProjectRoot: {0}" -f $paths.Root),
    ("ComposeFile: {0}" -f $paths.ComposeFile),
    ("EnvFile: {0}" -f $paths.EnvFile),
    ("DockerInstalled: {0}" -f $dockerInstalled),
    ("DockerReady: {0}" -f $dockerReady),
    ("SetupStateExists: {0}" -f [bool]$setupState),
    ("RuntimeStateExists: {0}" -f [bool]$runtimeState)
)
if ($setupState) {
    $summaryLines += ("Port: {0}" -f $port)
    $summaryLines += ("ExternalPort: {0}" -f $externalPort)
    $summaryLines += ("LocalUrl: {0}" -f $urls.LocalUrl)
    $summaryLines += ("LanUrl: {0}" -f $urls.LanUrl)
    $summaryLines += ("WanUrl: {0}" -f $(if ($urls.WanUrl) { $urls.WanUrl } else { 'n/a' }))
    $summaryLines += ("LocalhostLogin: {0}" -f $(if ($localProbe.Ok) { 'ok' } else { 'fail' }))
    $summaryLines += ("LanLogin: {0}" -f $(if ($lanProbe.Ok) { 'ok' } else { 'fail' }))
    $summaryLines += ("HealthApi: {0}" -f $(if ($healthProbe.Ok) { 'ok' } else { 'fail' }))
    $summaryLines += ("WanPortProbe: {0}" -f $wanPortProbe.Message)
    $summaryLines += ("FirewallRuleExists: {0}" -f $firewall.Exists)
    $summaryLines += ("UpnpStatus: {0}" -f $upnp.Message)
}
Add-ReportSection -Title 'Summary' -Content (($summaryLines -join [Environment]::NewLine).TrimEnd())

Add-ReportSection -Title 'server_config.json' -Content (Get-Content -Path (Join-Path $paths.Root 'server_config.json') -Raw -Encoding UTF8)
Add-ReportSection -Title '.env.server (sanitized)' -Content (Format-SafeEnvFile -Path $paths.EnvFile)
Add-ReportSection -Title 'setup-state.json' -Content (Invoke-ScriptCapture { if (Test-Path $paths.SetupStatePath) { Get-Content -Path $paths.SetupStatePath -Raw -Encoding UTF8 } else { '(file not found)' } })
Add-ReportSection -Title 'runtime-state.json' -Content (Invoke-ScriptCapture { if (Test-Path $paths.RuntimeStatePath) { Get-Content -Path $paths.RuntimeStatePath -Raw -Encoding UTF8 } else { '(file not found)' } })
Add-ReportSection -Title 'diagnostics.txt' -Content (Invoke-ScriptCapture { if (Test-Path $paths.DiagnosticsTextPath) { Get-Content -Path $paths.DiagnosticsTextPath -Raw -Encoding UTF8 } else { '(file not found)' } })
Add-ReportSection -Title 'Primary network info' -Content $primaryNetwork
Add-ReportSection -Title 'Detected external IP now' -Content $liveExternalIp
Add-ReportSection -Title 'Get-NetIPConfiguration' -Content (Invoke-ScriptCapture { Get-NetIPConfiguration | Format-List InterfaceAlias,InterfaceIndex,NetProfile.Name,IPv4Address,IPv4DefaultGateway,DnsServer })
Add-ReportSection -Title 'Get-NetIPAddress IPv4' -Content (Invoke-ScriptCapture { Get-NetIPAddress -AddressFamily IPv4 | Sort-Object InterfaceIndex,IPAddress | Format-Table InterfaceAlias,InterfaceIndex,IPAddress,PrefixLength,AddressState -AutoSize })
Add-ReportSection -Title 'Get-NetRoute default IPv4' -Content (Invoke-ScriptCapture { Get-NetRoute -DestinationPrefix '0.0.0.0/0' -AddressFamily IPv4 | Sort-Object RouteMetric,InterfaceMetric | Format-Table ifIndex,InterfaceAlias,NextHop,RouteMetric,InterfaceMetric -AutoSize })
Add-ReportSection -Title 'ipconfig /all' -Content (Invoke-NativeCapture -FilePath 'ipconfig.exe' -Arguments @('/all'))
Add-ReportSection -Title 'route print -4' -Content (Invoke-NativeCapture -FilePath 'route.exe' -Arguments @('print', '-4'))
Add-ReportSection -Title 'arp -a' -Content (Invoke-NativeCapture -FilePath 'arp.exe' -Arguments @('-a'))

if ($setupState) {
    $ruleName = Get-FirewallRuleName -Port $port
    Add-ReportSection -Title 'Firewall status object' -Content (ConvertTo-ReportText -Value $firewall)
    Add-ReportSection -Title 'Firewall rule details' -Content (Invoke-ScriptCapture { Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Format-List * })
    Add-ReportSection -Title 'Firewall port filter details' -Content (Invoke-ScriptCapture { Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Get-NetFirewallPortFilter | Format-List * })
    Add-ReportSection -Title 'HTTP probes' -Content ((@(
        ("Local login: {0}" -f (ConvertTo-ReportText -Value $localProbe)),
        ("LAN login: {0}" -f (ConvertTo-ReportText -Value $lanProbe)),
        ("Health API: {0}" -f (ConvertTo-ReportText -Value $healthProbe)),
        ("WAN port probe: {0}" -f (ConvertTo-ReportText -Value $wanPortProbe))
    ) -join [Environment]::NewLine).TrimEnd())
    Add-ReportSection -Title 'Port owners' -Content (ConvertTo-ReportText -Value $portOwners)
    Add-ReportSection -Title 'Get-NetTCPConnection listeners' -Content (Invoke-ScriptCapture { Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in @($port, 80, 3000, 8000, 5432) } | Sort-Object LocalPort,OwningProcess | Format-Table LocalAddress,LocalPort,State,OwningProcess -AutoSize })
}

Add-ReportSection -Title 'docker version' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('version'))
Add-ReportSection -Title 'docker compose version' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('compose', 'version'))
if ($dockerReady) {
    Add-ReportSection -Title 'docker compose ps --format json' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('compose', '--env-file', $paths.EnvFile, '-f', $paths.ComposeFile, 'ps', '--format', 'json'))
    Add-ReportSection -Title 'docker compose ps' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('compose', '--env-file', $paths.EnvFile, '-f', $paths.ComposeFile, 'ps'))
    Add-ReportSection -Title 'docker ps -a (serveone)' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('ps', '-a', '--filter', 'name=serveone_', '--format', 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'))
    Add-ReportSection -Title 'docker compose logs' -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('compose', '--env-file', $paths.EnvFile, '-f', $paths.ComposeFile, 'logs', '--tail', [string]$Tail, 'backend', 'db', 'frontend', 'proxy'))
    foreach ($container in @($config.backendContainerName, $config.dbContainerName, $config.frontendContainerName, $config.proxyContainerName)) {
        Add-ReportSection -Title ("docker inspect state {0}" -f $container) -Content (Invoke-NativeCapture -FilePath 'docker.exe' -Arguments @('inspect', '-f', '{{json .State}}', $container))
    }
}
else {
    Add-ReportSection -Title 'docker compose ps' -Content 'Docker daemon недоступен во время сбора отчёта.'
}

Add-ReportSection -Title 'nginx serveone.conf' -Content (Invoke-ScriptCapture { Get-Content -Path (Join-Path $paths.Root 'infra\nginx\serveone.conf') -Raw -Encoding UTF8 })

$latestLogs = Get-ChildItem -Path $paths.LogDir -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 20 Name, LastWriteTime, Length
Add-ReportSection -Title 'Latest files in logs' -Content (ConvertTo-ReportText -Value $latestLogs)

foreach ($pattern in @('setup-*.log', 'start-*.log', 'status-*.log', 'reset-*.log', 'collect-*.log')) {
    $latest = Get-ChildItem -Path $paths.LogDir -Filter $pattern -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($latest) {
        Add-ReportSection -Title ("Tail {0}" -f $latest.Name) -Content (Get-TailText -Path $latest.FullName -Tail 120)
    }
}

foreach ($runtimeName in @('proxy-current.log', 'frontend-current.log', 'backend-current.log', 'db-current.log')) {
    $runtimePath = Join-Path $paths.LogDir $runtimeName
    Add-ReportSection -Title ("Tail {0}" -f $runtimeName) -Content (Get-TailText -Path $runtimePath -Tail 120)
}

$encoding = New-Object System.Text.UTF8Encoding($true)
[System.IO.File]::WriteAllText($reportPath, $script:ReportBuilder.ToString(), $encoding)

Write-ServerLog ("Расширенный отчёт сохранён: {0}" -f $reportPath) 'INFO' $logFile
Write-Host ''
Write-Host 'Готово.'
Write-Host ("Файл отчёта: {0}" -f $reportPath)
Write-Host 'Пришли этот файл целиком.'

if ($OpenFolder) {
    Start-Process explorer.exe $paths.LogDir | Out-Null
}
