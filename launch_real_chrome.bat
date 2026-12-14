@echo off
cd /d "%~dp0"
set PROFILE_DIR=%~dp0chrome-profile
if not exist "%PROFILE_DIR%" mkdir "%PROFILE_DIR%"

echo Launching your real Chrome with remote debugging enabled.
echo A normal Chrome window will open - log in to Google in it exactly like you always do.
echo Leave this window open in the background while you use the tool.
echo.

"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%PROFILE_DIR%"
