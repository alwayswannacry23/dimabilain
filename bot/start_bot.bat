@echo off
chcp 65001 >nul
title Дима Билайн — Music Bot (@dimaiblan_bot)
cd /d "%~dp0"

echo ============================================
echo   Дима Билайн — Full-Track Music Bot
echo ============================================
echo.

python -c "import aiogram, aiohttp_socks, dotenv, ytmusicapi, yt_dlp" 2>nul
if errorlevel 1 (
    echo Installing dependencies...
    pip install -r requirements.txt
)

:loop
echo [%time%] Starting bot...
python -u bot.py
echo.
echo [%time%] Bot stopped (exit code %errorlevel%). Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop
