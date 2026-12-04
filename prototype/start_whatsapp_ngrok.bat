@echo off
rem Billbo on WhatsApp through ngrok's free fixed domain. The address never changes,
rem so Meta's callback URL only has to be set once.
rem Needs two lines in .env:  NGROK_AUTHTOKEN=...   NGROK_DOMAIN=xxxx.ngrok-free.dev
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py

set NGROK_AUTHTOKEN=
set NGROK_DOMAIN=
for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
  if /i "%%A"=="NGROK_AUTHTOKEN" set "NGROK_AUTHTOKEN=%%B"
  if /i "%%A"=="NGROK_DOMAIN" set "NGROK_DOMAIN=%%B"
)
if "%NGROK_AUTHTOKEN%"=="" (
  echo NGROK_AUTHTOKEN is empty in prototype\.env
  echo Copy it from https://dashboard.ngrok.com/get-started/your-authtoken
  echo and paste it right after NGROK_AUTHTOKEN=
  pause
  exit /b 1
)
if "%NGROK_DOMAIN%"=="" (
  echo NGROK_DOMAIN is empty in prototype\.env - see https://dashboard.ngrok.com/domains
  pause
  exit /b 1
)

set "NGROK=ngrok"
if exist "%~dp0ngrok.exe" set "NGROK=%~dp0ngrok.exe"
if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ngrok.exe" set "NGROK=%LOCALAPPDATA%\Microsoft\WinGet\Links\ngrok.exe"
"%NGROK%" version >nul 2>nul
if errorlevel 1 (
  echo Installing ngrok with winget...
  winget install -e --id ngrok.ngrok --accept-source-agreements --accept-package-agreements
  if exist "%LOCALAPPDATA%\Microsoft\WinGet\Links\ngrok.exe" set "NGROK=%LOCALAPPDATA%\Microsoft\WinGet\Links\ngrok.exe"
)
"%NGROK%" version >nul 2>nul
if errorlevel 1 (
  echo ngrok is not installed. Get ngrok.exe from https://ngrok.com/download,
  echo put it in this prototype folder and run me again.
  pause
  exit /b 1
)

netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting Billbo in a second window...
  start "Billbo" cmd /k %PY% run.py
  timeout /t 3 >nul
) else (
  echo Billbo is already running on port 8000.
)

echo.
echo Meta callback URL:  https://%NGROK_DOMAIN%/webhook/whatsapp
echo Keep this window open. Ctrl+C stops the tunnel.
echo.
"%NGROK%" http --url=%NGROK_DOMAIN% 127.0.0.1:8000 --authtoken %NGROK_AUTHTOKEN%
pause
