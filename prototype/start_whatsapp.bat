@echo off
rem Billbo on real WhatsApp: starts Billbo, then a free Cloudflare tunnel so Meta can reach this laptop.
rem Leave both windows open during the demo. The tunnel address changes each time: see docs\WHATSAPP_SETUP.md.
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py

set CF=cloudflared
where cloudflared >nul 2>nul || (
  if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" (set CF="%ProgramFiles(x86)%\cloudflared\cloudflared.exe") else if exist "%ProgramFiles%\cloudflared\cloudflared.exe" (set CF="%ProgramFiles%\cloudflared\cloudflared.exe") else (
    echo cloudflared is not installed. Installing it with winget, one time only...
    winget install --id Cloudflare.cloudflared -e
    set CF="%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
  )
)

echo Starting Billbo in a second window...
start "Billbo" cmd /k %PY% run.py
timeout /t 3 >nul

echo.
echo Starting the tunnel. Look for a line with https://....trycloudflare.com
echo Meta's webhook address is that + /webhook/whatsapp   (also saved in prototype\tunnel.log)
echo.
if exist tunnel.log del tunnel.log
%CF% tunnel --no-autoupdate --url http://127.0.0.1:8000 --logfile tunnel.log
pause
