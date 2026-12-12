@echo off
rem Points the 360dialog WhatsApp Sandbox at Billbo (one time, and again if NGROK_DOMAIN changes).
rem Before: put D360_API_KEY in .env (send START on WhatsApp to +55 11 4673 3492 to get it),
rem and have start_whatsapp_ngrok.bat running in another window.
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py
%PY% -m billbo.dialog360 setup
pause
