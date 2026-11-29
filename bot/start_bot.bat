@echo off
chcp 65001 >nul
title Music Search Telegram Bot (@dimaiblan_bot)
cd /d "%~dp0"

echo ============================================
echo   Music Search Telegram Bot
echo ============================================
echo.

python -c "import aiogram, aiohttp_socks, dotenv" 2>nul
if errorlevel 1 (
    echo Installing dependencies...
    pip install -r requirements.txt
)

:loop
echo [%time%] Starting bot...
python bot.py
echo.
echo [%time%] Bot stopped (exit code %errorlevel%). Restarting in 5 seconds...
timeout /t 5 /nobreak >nul
goto loop
