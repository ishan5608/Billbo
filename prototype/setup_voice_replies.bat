@echo off
rem Billbo voice replies: checks which voice Billbo will answer with, and saves a test clip per language
rem (English, Hindi, Kannada) to docs\samples\voice_reply_test_*. Uses the keys in prototype\.env
rem (SARVAM_API_KEY or GOOGLE_TTS_API_KEY). With no key: put BILLBO_TTS=local in .env to use espeak-ng
rem (free, offline, has Hindi and Kannada) or the voices that come with Windows (English).
rem Optional, for real voice notes (OGG/Opus) from MP3/WAV voices: ffmpeg on the PATH, or setup_voice.bat
rem (it installs PyAV together with faster-whisper).
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=python
where python >nul 2>nul || set PY=py
echo Billbo voice replies check %date% %time% > voice_replies.log
%PY% -m billbo.voice --samples >> voice_replies.log 2>&1
echo === done === >> voice_replies.log
type voice_replies.log
echo.
echo Saved to prototype\voice_replies.log. Play the clips in docs\samples to hear them.
timeout /t 30
