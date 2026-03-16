@echo off
setlocal
cd /d "%~dp0"

set "CONTAINER_NAME=media_bot_windows2"
set "VERSIONS_DIR=%~dp0versions"
if not exist "%VERSIONS_DIR%" (
  echo versions directory not found: %VERSIONS_DIR%
  exit /b 1
)

set "VERSION=%~1"
if "%VERSION%"=="" (
  echo Доступные версии:
  dir /b /ad "%VERSIONS_DIR%"
  echo.
  set /p VERSION=Введите версию из списка: 
)

set "TARGET=%VERSIONS_DIR%\%VERSION%"
if not exist "%TARGET%" (
  echo Версия не найдена: %VERSION%
  exit /b 1
)

for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%i"
set "SAFETY_DIR=%VERSIONS_DIR%\rollback_pre_%TS%"
mkdir "%SAFETY_DIR%"

if exist "%~dp0app" xcopy /E /I /Y "%~dp0app" "%SAFETY_DIR%\app" >nul
if exist "%~dp0config" xcopy /E /I /Y "%~dp0config" "%SAFETY_DIR%\config" >nul
if exist "%~dp0data" xcopy /E /I /Y "%~dp0data" "%SAFETY_DIR%\data" >nul
if exist "%~dp0Dockerfile" copy /Y "%~dp0Dockerfile" "%SAFETY_DIR%\Dockerfile" >nul
if exist "%~dp0docker-compose.yml" copy /Y "%~dp0docker-compose.yml" "%SAFETY_DIR%\docker-compose.yml" >nul
if exist "%~dp0.env" copy /Y "%~dp0.env" "%SAFETY_DIR%\.env" >nul
if exist "%~dp0.env.example" copy /Y "%~dp0.env.example" "%SAFETY_DIR%\.env.example" >nul

if exist "%TARGET%\app" (
  if exist "%~dp0app" rmdir /s /q "%~dp0app"
  xcopy /E /I /Y "%TARGET%\app" "%~dp0app" >nul
) else (
  echo В версии нет папки app
  exit /b 1
)

if exist "%TARGET%\config" (
  if exist "%~dp0config" rmdir /s /q "%~dp0config"
  xcopy /E /I /Y "%TARGET%\config" "%~dp0config" >nul
) else (
  if exist "%TARGET%\container_config" (
    if exist "%~dp0config" rmdir /s /q "%~dp0config"
    xcopy /E /I /Y "%TARGET%\container_config" "%~dp0config" >nul
  )
)

if exist "%TARGET%\data" (
  if exist "%~dp0data" rmdir /s /q "%~dp0data"
  xcopy /E /I /Y "%TARGET%\data" "%~dp0data" >nul
) else (
  if exist "%TARGET%\container_data" (
    if exist "%~dp0data" rmdir /s /q "%~dp0data"
    xcopy /E /I /Y "%TARGET%\container_data" "%~dp0data" >nul
  )
)

if exist "%TARGET%\Dockerfile" copy /Y "%TARGET%\Dockerfile" "%~dp0Dockerfile" >nul
if exist "%TARGET%\docker-compose.yml" copy /Y "%TARGET%\docker-compose.yml" "%~dp0docker-compose.yml" >nul
if exist "%TARGET%\.env" copy /Y "%TARGET%\.env" "%~dp0.env" >nul
if exist "%TARGET%\.env.example" copy /Y "%TARGET%\.env.example" "%~dp0.env.example" >nul

if not exist "%~dp0data\bot.db" (
  echo ERROR: После rollback не найден файл базы данных "%~dp0data\bot.db"
  exit /b 1
)

docker compose version >nul 2>&1
if errorlevel 1 (
  set "DC=docker-compose"
) else (
  set "DC=docker compose"
)

%DC% up -d --force-recreate --build
if errorlevel 1 exit /b 1

set "STATUS="
for /f %%s in ('docker inspect --format "{{.State.Status}}" %CONTAINER_NAME% 2^>nul') do set "STATUS=%%s"
if /I not "%STATUS%"=="running" (
  echo ERROR: Контейнер %CONTAINER_NAME% не в статусе running после rollback
  exit /b 1
)

docker exec %CONTAINER_NAME% python -c "from pathlib import Path; import sqlite3; assert Path('/data/bot.db').exists(); assert Path('/app/config').exists(); sqlite3.connect('/data/bot.db').execute('select 1'); print('health-ok')" >nul 2>&1
if errorlevel 1 (
  echo ERROR: Проверка целостности после rollback не прошла
  exit /b 1
)

%DC% ps
endlocal
