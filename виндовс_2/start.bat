@echo off
setlocal
cd /d "%~dp0"
set"VERSIONS_DIR=%~dp0versions"
if not exist "%VERSIONS_DIR%" mkdir "%VERSIONS_DIR%"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set"TS=%%i"
set"BACKUP_DIR=%VERSIONS_DIR%\%TS%"
mkdir "%BACKUP_DIR%"
if exist "%~dp0app" xcopy /E /I /Y "%~dp0app" "%BACKUP_DIR%\app" >nul
if exist "%~dp0config" xcopy /E /I /Y "%~dp0config" "%BACKUP_DIR%\config" >nul
if exist "%~dp0data" xcopy /E /I /Y "%~dp0data" "%BACKUP_DIR%\data" >nul
set"HAS_CONTAINER="
for /f %%c in ('docker ps -a --format "{{.Names}}" 2^>nul') do if /I "%%c"=="media_bot" set"HAS_CONTAINER=1"
docker compose version >nul 2>&1
if errorlevel 1 (set"DC=docker-compose") else (set"DC=docker compose")
if defined HAS_CONTAINER (
  if not exist "%~dp0data" mkdir "%~dp0data"
  if not exist "%~dp0config" mkdir "%~dp0config"
  for /f %%f in ('dir /b "%~dp0data" 2^>nul') do set HAS_DATA=1
  for /f %%f in ('dir /b "%~dp0config" 2^>nul') do set HAS_CFG=1
  if not defined HAS_DATA docker cp media_bot:/data "%~dp0data" >nul 2>&1
  if not defined HAS_CFG docker cp media_bot:/app/config "%~dp0config" >nul 2>&1
)
%DC% down
%DC% build --no-cache
if errorlevel 1 exit /b 1
%DC% up -d --force-recreate --build
if errorlevel 1 exit /b 1
%DC% ps
endlocal
































