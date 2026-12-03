@echo off
rem Billbo live check: double-click to test the real services (Lyzr photo reading, Whisper voice, Lyzr text agents).
rem Writes prototype\live_check.log (git-ignored). Uses the keys in prototype\.env.
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py
echo Billbo live check %date% %time% > live_check.log
echo. >> live_check.log
echo === 1. Photo: upload to Lyzr + Billbo Photo Reader === >> live_check.log
%PY% -m billbo.lyzr ..\docs\samples\kaveri_bill.jpg >> live_check.log 2>&1
echo. >> live_check.log
echo === 2. Voice: Windows speaks a test note, Whisper writes it down === >> live_check.log
powershell -NoProfile -Command "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile('..\docs\samples\voice_test.wav'); $s.Speak('Tomorrow, goods worth two lakh rupees are going to Ram Traders in Goa.'); $s.Dispose()" >> live_check.log 2>&1
%PY% -m billbo.media ..\docs\samples\voice_test.wav >> live_check.log 2>&1
echo. >> live_check.log
echo === 3. Lyzr text agents === >> live_check.log
%PY% -m billbo.lyzr >> live_check.log 2>&1
echo. >> live_check.log
echo === done === >> live_check.log
type live_check.log
echo.
echo Saved to prototype\live_check.log
timeout /t 20
