@echo off
cd /d "%~dp0"
echo Arrancando el bot de pedidos...

where py >nul 2>nul
if %errorlevel%==0 (
    py bot.py
    goto fin
)

python --version >nul 2>nul
if %errorlevel%==0 (
    python bot.py
    goto fin
)

echo.
echo  *** No encuentro Python en este ordenador. ***
echo.
echo  1. Entra en https://www.python.org/downloads/ y pulsa "Download Python".
echo  2. Al instalar, MARCA la casilla "Add python.exe to PATH" (abajo del todo).
echo  3. Cuando termine, cierra esta ventana y vuelve a abrir arrancar.bat
echo.

:fin
pause
