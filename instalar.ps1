# Crea los accesos directos del bot de pedidos en este ordenador.
$ErrorActionPreference = 'Stop'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
if (-not (Test-Path (Join-Path $dir 'config.json'))) {
    Copy-Item (Join-Path $dir 'config.ejemplo.json') (Join-Path $dir 'config.json')
    Write-Host "  Creado config.json a partir de config.ejemplo.json: revisa tus datos (teléfono, contraseña...)." -ForegroundColor Yellow
}
$cfg = Get-Content (Join-Path $dir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$puerto = if ($cfg.puerto) { $cfg.puerto } else { 8080 }
$nombreAcceso = "Pedidos " + $cfg.negocio
$escritorio = [Environment]::GetFolderPath('Desktop')
$inicio = [Environment]::GetFolderPath('Startup')
$perfil = Join-Path $env:LOCALAPPDATA 'PedidosCarniceria'
New-Item -ItemType Directory -Force -Path $perfil | Out-Null
$icono = Join-Path $perfil 'icono.ico'
Copy-Item (Join-Path $dir 'icono.ico') $icono -Force
Copy-Item (Join-Path $dir 'logo.png') (Join-Path $perfil 'logo.png') -Force
$avisador = '"' + (Join-Path $dir 'avisador.ps1') + '"'
function Arrancar-Avisador($servidor) {
    Start-Process powershell -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $avisador -Servidor $servidor"
}
function Probar-Avisos {
    & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir 'avisador.ps1') -Probar
    Write-Host "  Debería haber salido un aviso de prueba abajo a la derecha de la pantalla." -ForegroundColor Yellow
}
$shell = New-Object -ComObject WScript.Shell

function Crear-Acceso($ruta, $programa, $argumentos) {
    $acceso = $shell.CreateShortcut($ruta)
    $acceso.TargetPath = $programa
    $acceso.Arguments = $argumentos
    $acceso.WorkingDirectory = $dir
    $acceso.IconLocation = $icono
    $acceso.Save()
}

Write-Host ""
Write-Host "  INSTALAR ACCESOS DIRECTOS - $($cfg.negocio)" -ForegroundColor Yellow
Write-Host ""
Write-Host "  1) Este es el ORDENADOR PRINCIPAL (el que tiene el bot funcionando)"
Write-Host "  2) Este es OTRO ordenador de la oficina (solo para ver el panel)"
Write-Host ""
$opcion = Read-Host "  Elige 1 o 2"

if ($opcion -eq '1') {
    $pyw = $null
    foreach ($c in 'pythonw', 'pyw') {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd) { $pyw = $cmd.Source; break }
    }
    if (-not $pyw) {
        Write-Host ""
        Write-Host "  No encuentro Python en este ordenador. Instálalo desde python.org y vuelve a ejecutar instalar.bat" -ForegroundColor Red
        exit 1
    }
    $bot = '"' + (Join-Path $dir 'bot.py') + '"'
    Crear-Acceso (Join-Path $escritorio "$nombreAcceso.lnk") $pyw "$bot --abrir"
    Write-Host ""
    Write-Host "  OK: acceso directo '$nombreAcceso' creado en el escritorio." -ForegroundColor Green

    $r = Read-Host "  ¿Quieres que el bot arranque solo al encender el ordenador? (S/N)"
    if ($r -match '^[sS]') {
        Crear-Acceso (Join-Path $inicio "Bot de pedidos.lnk") $pyw "$bot --abrir"
        Write-Host "  OK: el bot arrancará solo al encender (y abrirá el panel)." -ForegroundColor Green
    }

    $ips = @()
    try {
        $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
            Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
            Select-Object -ExpandProperty IPAddress
    } catch {}
    Arrancar-Avisador 'localhost'
    Probar-Avisos

    Write-Host ""
    Write-Host "  APUNTA ESTO para instalar los otros ordenadores:" -ForegroundColor Yellow
    Write-Host "     Nombre de este ordenador:  $env:COMPUTERNAME"
    if ($ips) { Write-Host "     IP de este ordenador:      $($ips -join ', ')" }
    Write-Host ""
    Write-Host "  La primera vez que arranque el bot, Windows preguntará si permites el acceso a la red." -ForegroundColor Yellow
    Write-Host "  Marca 'Redes privadas' y pulsa 'Permitir', o los otros ordenadores no podrán entrar." -ForegroundColor Yellow
}
elseif ($opcion -eq '2') {
    Write-Host ""
    $servidor = Read-Host "  Escribe el NOMBRE (o la IP) del ordenador principal"
    $servidor = $servidor.Trim()
    $origen = "http://${servidor}:$puerto"
    $lanzador = '"' + (Join-Path $dir 'abrir_panel.ps1') + '"'
    $argumentos = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $lanzador -Servidor $servidor"
    $edge = "powershell.exe"
    Crear-Acceso (Join-Path $escritorio "$nombreAcceso.lnk") $edge $argumentos
    # Avisos de pedidos: arrancan solos al encender este ordenador
    Crear-Acceso (Join-Path $inicio "Avisos de pedidos.lnk") "powershell.exe" "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $avisador -Servidor $servidor"
    Arrancar-Avisador $servidor
    Write-Host ""
    Write-Host "  OK: acceso directo '$nombreAcceso' creado en el escritorio y avisos de pedidos activados." -ForegroundColor Green
    Probar-Avisos
    Write-Host "  Ábrelo y comprueba que sale el panel (el ordenador principal tiene que estar encendido)."
    $r = Read-Host "  ¿Quieres que el panel se abra solo al encender este ordenador? (S/N)"
    if ($r -match '^[sS]') {
        Crear-Acceso (Join-Path $inicio "$nombreAcceso.lnk") $edge $argumentos
        Write-Host "  OK." -ForegroundColor Green
    }
}
else {
    Write-Host "  Opción no válida. Vuelve a ejecutar instalar.bat" -ForegroundColor Red
}
if ($opcion -eq '1' -or $opcion -eq '2') {
    Write-Host ""
    Write-Host "  ÚLTIMO PASO: instalar el panel como aplicación (icono propio en la barra de tareas)." -ForegroundColor Yellow
    Write-Host "  Se abrirá Edge con el panel. Pulsa el botón amarillo 'Instalar como aplicación' de arriba"
    Write-Host "  (o el icono de instalar de la barra de direcciones) y luego 'Instalar'."
    Write-Host "  Después, con la aplicación abierta, clic derecho en su icono de la barra de tareas > 'Anclar a la barra de tareas'."
    Read-Host "  Pulsa Enter para abrir Edge"
    if ($opcion -eq '1') { Start-Process $pyw -ArgumentList "$bot --abrir --instalar-app" }
    else { & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $dir 'abrir_panel.ps1') -Servidor $servidor -Instalar }
}
Write-Host ""
Write-Host "  Si no ha salido el aviso de prueba: Configuración de Windows > Sistema > Notificaciones > activa 'Windows PowerShell' y quita 'No molestar'."
