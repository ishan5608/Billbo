@echo off
rem Backup tunnel for Billbo on WhatsApp, if start_whatsapp.bat's Cloudflare tunnel hangs
rem (some college or office networks block it). Uses localhost.run over Windows' built-in SSH:
rem no install, no account. Prints an https://....lhr.life address in this window.
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py

netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo Starting Billbo in a second window...
  start "Billbo" cmd /k %PY% run.py
  timeout /t 3 >nul
) else (
  echo Billbo is already running on port 8000.
)

echo.
echo Opening the tunnel. After the welcome text, a line like
echo     abc123.lhr.life tunneled with tls termination, https://abc123.lhr.life
echo appears. Meta's webhook address is that https address + /webhook/whatsapp
echo.
rem ssh runs straight in this console (localhost.run prints the address only to a real terminal)
ssh -t -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30 -R 80:127.0.0.1:8000 nokey@localhost.run
pause
