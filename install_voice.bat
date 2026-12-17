@echo off
title JARVIS - Installation de la voix
cd /d "%~dp0"
echo [JARVIS] Installation des modules vocaux optionnels...
python -m pip install --upgrade pip
python -m pip install SpeechRecognition pyttsx3 pyaudio
echo.
echo [JARVIS] Termine. Relancez start.bat pour profiter de la voix.
pause
