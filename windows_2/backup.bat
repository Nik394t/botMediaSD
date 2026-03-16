@echo off
setlocal
cd /d "%~dp0"

set "CONTAINER_NAME=media_bot_windows2"
set "LOG_DIR=%~dp0logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd_HHmmss"') do set "TS=%%i"
set "LOG=%LOG_DIR%\backup_%TS%.log"

echo =========================================
echo Экспорт данных. Лог: %LOG%
echo =========================================

call :MAIN > "%LOG%" 2>&1
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo =========================================
echo Готово. Код завершения: %EXIT_CODE%
echo Лог сохранен: %LOG%
echo =========================================
echo.
type "%LOG%"
echo.
pause
exit /b %EXIT_CODE%

:MAIN
set "VERSIONS_DIR=%~dp0versions"
if not exist "%VERSIONS_DIR%" mkdir "%VERSIONS_DIR%"
set "BACKUP_DIR=%VERSIONS_DIR%\%TS%"
mkdir "%BACKUP_DIR%"

set "HAS_CONTAINER="
for /f %%c in ('docker ps -a --format "{{.Names}}" 2^>nul') do if /I "%%c"=="%CONTAINER_NAME%" set "HAS_CONTAINER=1"
if not defined HAS_CONTAINER (
  echo ERROR: Контейнер %CONTAINER_NAME% не найден
  exit /b 1
)

if not exist "%~dp0data" mkdir "%~dp0data"
if not exist "%~dp0config" mkdir "%~dp0config"

docker cp %CONTAINER_NAME%:/data "%BACKUP_DIR%\container_data" >nul 2>&1
docker cp %CONTAINER_NAME%:/app/config "%BACKUP_DIR%\container_config" >nul 2>&1
docker cp %CONTAINER_NAME%:/data/. "%~dp0data" >nul 2>&1
if not exist "%~dp0data\bot.db" docker cp %CONTAINER_NAME%:/app/data/. "%~dp0data" >nul 2>&1
docker cp %CONTAINER_NAME%:/app/config/. "%~dp0config" >nul 2>&1

if not exist "%~dp0data\bot.db" (
  echo ERROR: Не удалось выгрузить файл базы данных "%~dp0data\bot.db"
  exit /b 1
)

if exist "%~dp0app" xcopy /E /I /Y "%~dp0app" "%BACKUP_DIR%\app" >nul
if exist "%~dp0config" xcopy /E /I /Y "%~dp0config" "%BACKUP_DIR%\config" >nul
if exist "%~dp0data" xcopy /E /I /Y "%~dp0data" "%BACKUP_DIR%\data" >nul
if exist "%~dp0Dockerfile" copy /Y "%~dp0Dockerfile" "%BACKUP_DIR%\Dockerfile" >nul
if exist "%~dp0docker-compose.yml" copy /Y "%~dp0docker-compose.yml" "%BACKUP_DIR%\docker-compose.yml" >nul
if exist "%~dp0.env" copy /Y "%~dp0.env" "%BACKUP_DIR%\.env" >nul
if exist "%~dp0.env.example" copy /Y "%~dp0.env.example" "%BACKUP_DIR%\.env.example" >nul

> "%BACKUP_DIR%\manifest.json" (
  echo {
  echo   "createdAt": "%TS%",
  echo   "mode": "backup-only",
  echo   "containerName": "%CONTAINER_NAME%",
  echo   "dbFile": "data\\bot.db",
  echo   "configDir": "config",
  echo   "envFile": ".env"
  echo }
)

echo backup-ok > "%BACKUP_DIR%\health.txt"
echo Резервная копия создана: %BACKUP_DIR%
exit /b 0
