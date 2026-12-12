@echo off
rem Billbo with its Telegram bot. No tunnel needed: Billbo fetches new messages from Telegram itself.
rem Needs TELEGRAM_BOT_TOKEN (and TELEGRAM_CHATS) in .env: see docs\TELEGRAM_SETUP.md
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py
%PY% run.py
pause
