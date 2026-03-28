[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

. "$PSScriptRoot\scripts\windows\ServeOne.Server.Common.ps1"

Assert-Windows
$startupFolder = [Environment]::GetFolderPath('Startup')
$shortcutPath = Join-Path $startupFolder 'ServeOne Server.lnk'
$targetPath = Join-Path $PSScriptRoot 'start_server.bat'

$wshShell = New-Object -ComObject WScript.Shell
$shortcut = $wshShell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $targetPath
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = '%SystemRoot%\System32\SHELL32.dll,176'
$shortcut.Description = 'Автозапуск ServeOne при входе пользователя в Windows.'
$shortcut.Save()

Write-Host ("Автозапуск включён. Ярлык создан: {0}" -f $shortcutPath)
Write-Host 'Важно: это запуск при входе пользователя в Windows, а не полноценная служба до логина.'
