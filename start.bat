@echo off
setlocal
cd /d "%~dp0"

echo.
echo [Print-Platform] starting...
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" %*
set "ERR=%ERRORLEVEL%"

if not "%ERR%"=="0" (
  echo.
  echo [Print-Platform] failed with exit code %ERR%.
  echo Please copy the error text above and check:
  echo   - Python 3.11+ installed from python.org ^(Add to PATH^)
  echo   - Node.js 22+ installed
  echo   - Delete backend\.venv if copied from another PC, then rerun
  echo.
  pause
  exit /b %ERR%
)

endlocal
