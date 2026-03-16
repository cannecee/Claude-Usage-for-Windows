@echo off
echo Installing Claude Usage Bar dependencies...
pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ERROR: pip install failed. Make sure Python 3.8+ is installed.
    pause
    exit /b 1
)
echo.
echo Done! Run "run.bat" to start the app.
pause
