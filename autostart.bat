@echo off
:: Adds Claude Usage Bar to Windows startup
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
set APP_DIR=%~dp0

echo Creating startup shortcut...

:: Create a VBS script to make a proper shortcut
set VBSCRIPT=%TEMP%\create_shortcut.vbs
echo Set oWS = WScript.CreateObject("WScript.Shell") > "%VBSCRIPT%"
echo sLinkFile = "%STARTUP%\Claude Usage Bar.lnk" >> "%VBSCRIPT%"
echo Set oLink = oWS.CreateShortcut(sLinkFile) >> "%VBSCRIPT%"
echo oLink.TargetPath = "pythonw.exe" >> "%VBSCRIPT%"
echo oLink.Arguments = """%APP_DIR%claude_usage_bar.py""" >> "%VBSCRIPT%"
echo oLink.WorkingDirectory = "%APP_DIR%" >> "%VBSCRIPT%"
echo oLink.Description = "Claude Usage Bar" >> "%VBSCRIPT%"
echo oLink.Save >> "%VBSCRIPT%"
cscript //nologo "%VBSCRIPT%"
del "%VBSCRIPT%"

echo.
echo Done! Claude Usage Bar will now start automatically with Windows.
echo (Shortcut added to: %STARTUP%)
pause
