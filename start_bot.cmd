@echo off
setlocal
for /f "delims=" %%i in ('wsl wslpath "%~dp0."') do set "WSL_DIR=%%i"
wsl bash -lc "cd \"%WSL_DIR%\"; chmod +x scripts/*.sh; ./scripts/start_bot.sh"
echo.
echo Bot logs: logs\bot.log
pause