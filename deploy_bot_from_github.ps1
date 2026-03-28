[CmdletBinding()]
param(
    [string]$ProjectPath = 'D:\bot_mediaSD',
    [string]$StagePath,
    [switch]$Rebuild
)

$ErrorActionPreference = 'Stop'

function Invoke-DockerCompose {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    Write-Host (">>> docker {0}" -f ($Arguments -join ' '))
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw ("docker {0} exited with code {1}" -f ($Arguments -join ' '), $LASTEXITCODE)
    }
}

function Copy-FileFromStage {
    param(
        [Parameter(Mandatory = $true)][string]$RelativePath
    )

    $source = Join-Path $resolvedStagePath $RelativePath
    $target = Join-Path $resolvedProjectPath $RelativePath

    if (-not (Test-Path $source)) {
        throw ("Missing file in deploy archive: {0}" -f $source)
    }

    $targetDir = Split-Path -Parent $target
    if ($targetDir) {
        New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
    }

    Copy-Item -Path $source -Destination $target -Force
}

if (-not $StagePath) {
    throw 'StagePath is required.'
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker CLI is not installed or not available in PATH.'
}

& docker info | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw 'Docker daemon is not available.'
}

$resolvedStagePath = (Resolve-Path $StagePath).Path
if (-not (Test-Path $ProjectPath)) {
    New-Item -ItemType Directory -Force -Path $ProjectPath | Out-Null
}
$resolvedProjectPath = (Resolve-Path $ProjectPath).Path

Set-Location $resolvedProjectPath

$filesToSync = @(
    '.dockerignore',
    'Dockerfile',
    'docker-compose.yml',
    'README.md',
    'bot.py',
    'requirements.txt',
    'redeploy.sh',
    '.env.example'
)

foreach ($file in $filesToSync) {
    Copy-FileFromStage -RelativePath $file
}

$projectConfigPath = Join-Path $resolvedProjectPath 'config'
$stageConfigPath = Join-Path $resolvedStagePath 'config'
if (-not (Test-Path $projectConfigPath)) {
    if (-not (Test-Path $stageConfigPath)) {
        throw ("Missing config directory in deploy archive: {0}" -f $stageConfigPath)
    }

    Copy-Item -Path $stageConfigPath -Destination $projectConfigPath -Recurse -Force
    Write-Host 'Config directory bootstrapped from deploy archive.'
}
else {
    Write-Host 'Config directory preserved on server.'
}

$projectDataPath = Join-Path $resolvedProjectPath 'data'
if (-not (Test-Path $projectDataPath)) {
    New-Item -ItemType Directory -Force -Path $projectDataPath | Out-Null
}

$envFile = Join-Path $resolvedProjectPath '.env'
if (-not (Test-Path $envFile)) {
    throw ("Missing {0}. Create it once on the server before running GitHub deploy." -f $envFile)
}

$composeFile = Join-Path $resolvedProjectPath 'docker-compose.yml'
$composeBaseArgs = @('compose', '--env-file', $envFile, '-f', $composeFile)

try {
    $upArgs = @()
    if ($Rebuild) {
        $upArgs = @('up', '-d', '--build', '--force-recreate')
    }
    else {
        $upArgs = @('up', '-d')
    }

    Invoke-DockerCompose -Arguments ($composeBaseArgs + $upArgs)
    Invoke-DockerCompose -Arguments ($composeBaseArgs + @('ps'))
    Invoke-DockerCompose -Arguments ($composeBaseArgs + @('logs', '--tail', '60', 'media-bot'))
}
catch {
    try {
        Invoke-DockerCompose -Arguments ($composeBaseArgs + @('logs', '--tail', '120', 'media-bot'))
    }
    catch {
        Write-Host ("Failed to fetch bot logs: {0}" -f $_.Exception.Message)
    }

    throw
}
