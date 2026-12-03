@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0desinstalar.ps1"
if errorlevel 99 goto borrar
echo.
pause
exit /b

:borrar
echo.
pause
set "CARPETA=%~dp0"
cd /d "%TEMP%"
start "" /min cmd /c "timeout /t 2 /nobreak >nul & rmdir /s /q "%CARPETA%""
exit
