[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows
Initialize-ServerDirectories
$paths = Get-ServerPaths

Write-Host "Папка логов: $($paths.LogDir)"
Get-ChildItem -Path $paths.LogDir -File -ErrorAction SilentlyContinue |
    Sort-Object LastWriteTime -Descending |
    Select-Object -First 15 Name, LastWriteTime, Length |
    Format-Table -AutoSize

Start-Process explorer.exe $paths.LogDir | Out-Null
