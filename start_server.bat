@echo off
:: ============================================================
:: SENTINEL - Start Flask Server
:: ============================================================
echo [*] SENTINEL - Starting Flask Server...
echo.

cd /d "%~dp0"
cd backend

python run_sentinel.py

echo.
echo [*] Server stopped.
pause
