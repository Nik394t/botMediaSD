param(
    [Parameter(Mandatory = $true)]
    [string]$ContainerName,

    [Parameter(Mandatory = $true)]
    [string]$OutputPath
)

$ErrorActionPreference = 'Continue'

$logDir = Split-Path -Parent $OutputPath
if ($logDir) {
    New-Item -ItemType Directory -Force -Path $logDir | Out-Null
}

function Write-Line {
    param([string]$Message)

    $timestamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -Path $OutputPath -Value ("[{0}] {1}" -f $timestamp, $Message) -Encoding UTF8
}

Write-Line "Начато зеркалирование docker logs для контейнера $ContainerName"

try {
    & docker logs -f --timestamps $ContainerName 2>&1 | ForEach-Object {
        Add-Content -Path $OutputPath -Value $_ -Encoding UTF8
    }
}
catch {
    Write-Line ("Ошибка чтения логов контейнера {0}: {1}" -f $ContainerName, $_.Exception.Message)
}
finally {
    Write-Line "Завершено зеркалирование docker logs для контейнера $ContainerName"
}
