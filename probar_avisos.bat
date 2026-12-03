@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0avisador.ps1" -Probar
echo Si no ha salido un aviso abajo a la derecha, revisa Configuracion - Sistema - Notificaciones.
pause
