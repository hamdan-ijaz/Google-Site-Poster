@echo off
cd /d "%~dp0"
echo Make sure launch_real_chrome.bat is already running and logged in to Google.
echo.
python app.py
pause
