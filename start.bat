@echo off
title J.A.R.V.I.S.
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [JARVIS] Python est introuvable. Installez Python 3.10+ avec "Add to PATH".
    pause
    exit /b 1
)

python jarvis.py
if errorlevel 1 pause
