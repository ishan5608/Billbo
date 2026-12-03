@echo off
rem Billbo voice notes, free and offline.
rem Installs faster-whisper (open source, github.com/SYSTRAN/faster-whisper) and downloads Hugging Face's
rem Whisper "small" model once (about 500 MB). After that, voice notes are written down on this laptop,
rem with no key, no account, no cost and no internet. Then it runs a test voice note.
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py
echo Billbo voice setup %date% %time% > voice_setup.log
echo === 1. Installing faster-whisper (a few minutes the first time) === >> voice_setup.log
echo Installing faster-whisper, please wait...
%PY% -m pip install --upgrade faster-whisper >> voice_setup.log 2>&1
echo === 2. Downloading the Whisper small model (about 500 MB, once) === >> voice_setup.log
echo Downloading the Whisper model (about 500 MB, only the first time)...
%PY% -c "from faster_whisper import WhisperModel; WhisperModel('small', device='cpu', compute_type='int8'); print('Whisper small model ready')" >> voice_setup.log 2>&1
echo === 3. Test: Windows speaks a voice note, Whisper writes it down === >> voice_setup.log
powershell -NoProfile -Command "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile('..\docs\samples\voice_test.wav'); $s.Speak('Tomorrow, goods worth two lakh rupees are going to Ram Traders in Goa.'); $s.Dispose()" >> voice_setup.log 2>&1
%PY% -m billbo.media ..\docs\samples\voice_test.wav >> voice_setup.log 2>&1
echo === done === >> voice_setup.log
type voice_setup.log | findstr /v /c:"Requirement already satisfied"
echo.
echo Saved to prototype\voice_setup.log
timeout /t 30
