@echo off
setlocal
cd /d "%~dp0"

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

if exist "%TARGET%\app" (
  if exist "%~dp0app" rmdir /s /q "%~dp0app"
  xcopy /E /I /Y "%TARGET%\app" "%~dp0app" >nul
) else (
  echo В версии нет папки app
  exit /b 1
)

if exist "%TARGET%\Dockerfile" copy /Y "%TARGET%\Dockerfile" "%~dp0Dockerfile" >nul
if exist "%TARGET%\docker-compose.yml" copy /Y "%TARGET%\docker-compose.yml" "%~dp0docker-compose.yml" >nul
if exist "%TARGET%\.env.example" copy /Y "%TARGET%\.env.example" "%~dp0.env.example" >nul

docker compose version >nul 2>&1
if errorlevel 1 (
  set "DC=docker-compose"
) else (
  set "DC=docker compose"
)

%DC% build --no-cache
if errorlevel 1 exit /b 1

%DC% up -d --force-recreate --build
if errorlevel 1 exit /b 1

%DC% ps
endlocal
