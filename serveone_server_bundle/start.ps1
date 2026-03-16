$ErrorActionPreference = "Stop"

function Write-Section([string]$Text) {
    Write-Host ""
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}

function Get-PythonCommand {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return @{ Command = "py"; Args = @("-3") }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return @{ Command = "python"; Args = @() }
    }
    throw "Python not found. Install Python 3.11+ and rerun start.cmd."
}

function Wait-Backend([int]$Port, [int]$MaxAttempts = 40) {
    $url = "http://127.0.0.1:$Port/v1/health"
    for ($i = 0; $i -lt $MaxAttempts; $i++) {
        Start-Sleep -Milliseconds 500
        try {
            $resp = Invoke-RestMethod -Uri $url -TimeoutSec 2
            if ($resp.status -eq "ok") {
                return $true
            }
        } catch {
        }
    }
    return $false
}

function Read-TunnelUrl([string]$LogPath, [int]$TimeoutSeconds = 60) {
    for ($i = 0; $i -lt $TimeoutSeconds; $i++) {
        Start-Sleep -Seconds 1
        if (Test-Path $LogPath) {
            $raw = Get-Content -Path $LogPath -Raw -ErrorAction SilentlyContinue
            if ($raw) {
                $match = [regex]::Match($raw, "https://[-a-z0-9]+\.trycloudflare\.com")
                if ($match.Success) {
                    return $match.Value
                }
            }
        }
    }
    return ""
}

$BundleDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Resolve-Path (Join-Path $BundleDir "..")
$BackendDir = Join-Path $ProjectRoot "applicatinBot\backend"
$ConfigPath = Join-Path $BundleDir "server_config.json"
$ConfigExamplePath = Join-Path $BundleDir "server_config.example.json"
$StatePath = Join-Path $BundleDir "run_state.json"
$LogsDir = Join-Path $BundleDir "logs"
New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null

if (-not (Test-Path $BackendDir)) {
    throw "Backend folder not found: $BackendDir"
}

if (-not (Test-Path $ConfigPath)) {
    Copy-Item $ConfigExamplePath $ConfigPath -Force
    Write-Host "Created config file: $ConfigPath" -ForegroundColor Yellow
    Write-Host "Fill values and run start.cmd again." -ForegroundColor Yellow
    Start-Process notepad.exe $ConfigPath | Out-Null
    exit 1
}

$config = Get-Content $ConfigPath -Raw | ConvertFrom-Json

$required = @("apiPort", "firebaseProjectId", "firebaseCredentialsPath", "backendApiKey", "authSessionDays", "cloudflaredPath")
foreach ($key in $required) {
    if (-not $config.PSObject.Properties.Name.Contains($key)) {
        throw "Missing '$key' in $ConfigPath"
    }
}

if (-not (Test-Path $config.firebaseCredentialsPath)) {
    throw "Firebase credentials file not found: $($config.firebaseCredentialsPath)"
}

if (Test-Path $StatePath) {
    try {
        $oldState = Get-Content $StatePath -Raw | ConvertFrom-Json
        foreach ($processId in @($oldState.backendPid, $oldState.tunnelPid)) {
            if ($processId -and $processId -gt 0) {
                try {
                    Stop-Process -Id $processId -Force -ErrorAction Stop
                } catch {
                }
            }
        }
    } catch {
    }
    Remove-Item $StatePath -Force -ErrorAction SilentlyContinue
}

$python = Get-PythonCommand

Push-Location $BackendDir
$backendProc = $null
$tunnelProc = $null
try {
    Write-Section "Python environment"
    $venvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        & $python.Command @($python.Args + @("-m", "venv", ".venv"))
    }
    if (-not (Test-Path $venvPython)) {
        throw "Failed to create virtual environment."
    }

    & $venvPython -m pip install --upgrade pip
    & $venvPython -m pip install -r requirements.txt

    Write-Section "Backend .env"
    $envFile = Join-Path $BackendDir ".env"
    $envData = @"
APP_NAME=serveone-api
APP_ENV=development
API_HOST=0.0.0.0
API_PORT=$($config.apiPort)

FIREBASE_PROJECT_ID=$($config.firebaseProjectId)
GOOGLE_APPLICATION_CREDENTIALS=$($config.firebaseCredentialsPath)

BACKEND_API_KEY=$($config.backendApiKey)
AUTH_SESSION_DAYS=$($config.authSessionDays)
"@
    Set-Content -Path $envFile -Value $envData -Encoding UTF8

    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $backendOut = Join-Path $LogsDir "backend_$stamp.out.log"
    $backendErr = Join-Path $LogsDir "backend_$stamp.err.log"
    $tunnelOut = Join-Path $LogsDir "tunnel_$stamp.out.log"
    $tunnelErr = Join-Path $LogsDir "tunnel_$stamp.err.log"

    Write-Section "Start backend"
    $backendProc = Start-Process `
        -FilePath $venvPython `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "$($config.apiPort)") `
        -WorkingDirectory $BackendDir `
        -WindowStyle Hidden `
        -PassThru `
        -RedirectStandardOutput $backendOut `
        -RedirectStandardError $backendErr

    if (-not (Wait-Backend -Port ([int]$config.apiPort))) {
        throw "Backend did not become healthy. Check log: $backendErr"
    }

    Write-Section "Start cloudflared tunnel"
    $tunnelProc = Start-Process `
        -FilePath $config.cloudflaredPath `
        -ArgumentList @("tunnel", "--url", "http://127.0.0.1:$($config.apiPort)", "--logfile", $tunnelOut, "--loglevel", "info") `
        -WorkingDirectory $BundleDir `
        -WindowStyle Hidden `
        -PassThru `
        -RedirectStandardError $tunnelErr

    $publicUrl = Read-TunnelUrl -LogPath $tunnelOut

    $state = [ordered]@{
        startedAt      = (Get-Date).ToString("s")
        backendPid     = $backendProc.Id
        tunnelPid      = $tunnelProc.Id
        apiPort        = [int]$config.apiPort
        publicUrl      = $publicUrl
        backendOutLog  = $backendOut
        backendErrLog  = $backendErr
        tunnelOutLog   = $tunnelOut
        tunnelErrLog   = $tunnelErr
    }
    $state | ConvertTo-Json | Set-Content -Path $StatePath -Encoding UTF8

    Write-Section "READY"
    Write-Host "Backend PID: $($backendProc.Id)"
    Write-Host "Tunnel PID : $($tunnelProc.Id)"
    if ($publicUrl) {
        Write-Host "Public URL : $publicUrl" -ForegroundColor Green
    } else {
        Write-Host "Public URL not detected yet. Open log: $tunnelOut" -ForegroundColor Yellow
    }
    Write-Host "Stop command: $BundleDir\stop.cmd"
} catch {
    if ($tunnelProc -and -not $tunnelProc.HasExited) {
        try {
            Stop-Process -Id $tunnelProc.Id -Force -ErrorAction Stop
        } catch {
        }
    }
    if ($backendProc -and -not $backendProc.HasExited) {
        try {
            Stop-Process -Id $backendProc.Id -Force -ErrorAction Stop
        } catch {
        }
    }
    throw
} finally {
    Pop-Location
}
