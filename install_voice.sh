#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
echo "[JARVIS] Installation des modules vocaux optionnels..."
python3 -m pip install --upgrade pip
python3 -m pip install SpeechRecognition pyttsx3 pyaudio
echo "[JARVIS] Termine. Relancez ./start.sh pour profiter de la voix."
