@echo off
setlocal
for /f "delims=" %%i in ('wsl wslpath "%~dp0."') do set "WSL_DIR=%%i"
wsl bash -lc "cd \"%WSL_DIR%\"; chmod +x scripts/*.sh; ./scripts/start_all.sh"
timeout /t 2 >nul
start http://localhost:8501
echo.
echo Bot logs: logs\bot.log
echo Manager logs: logs\manager.log
pause