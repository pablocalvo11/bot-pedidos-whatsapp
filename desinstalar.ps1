# Desinstala el bot de pedidos de este ordenador.
$ErrorActionPreference = 'Continue'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$negocio = 'Carniceria'
try { $negocio = (Get-Content (Join-Path $dir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json).negocio } catch {}
$nombreAcceso = "Pedidos $negocio"
$escritorio = [Environment]::GetFolderPath('Desktop')
$inicio = [Environment]::GetFolderPath('Startup')
$perfil = Join-Path $env:LOCALAPPDATA 'PedidosCarniceria'

Write-Host ""
Write-Host "  DESINSTALAR EL BOT DE PEDIDOS - $negocio" -ForegroundColor Yellow
Write-Host ""
$r = Read-Host "  ¿Seguro que quieres desinstalarlo de este ordenador? (S/N)"
if ($r -notmatch '^[sS]') { Write-Host "  Cancelado. No se ha tocado nada."; exit 0 }

# 1. Parar el bot y cerrar la ventana del panel
$procesos = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -and ($_.CommandLine -like '*bot.py*' -or $_.CommandLine -like '*PedidosCarniceria*' -or $_.CommandLine -like '*avisador.ps1*' -or
                   ($_.Name -like 'ngrok*' -and $_.CommandLine -like '*http*')) }
foreach ($p in $procesos) { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue }
if ($procesos) { Write-Host "  OK: bot y panel cerrados." -ForegroundColor Green }
Start-Sleep -Seconds 1

# 2. Quitar los accesos directos
foreach ($ruta in @((Join-Path $escritorio "$nombreAcceso.lnk"), (Join-Path $inicio "Bot de pedidos.lnk"), (Join-Path $inicio "$nombreAcceso.lnk"), (Join-Path $inicio "Avisos de pedidos.lnk"))) {
    if (Test-Path $ruta) { Remove-Item $ruta -Force; Write-Host "  OK: quitado $(Split-Path -Leaf $ruta)" -ForegroundColor Green }
}

# 2b. Quitar la aplicación instalada del menú Inicio y de la barra de tareas
$sitios = @((Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'),
            (Join-Path $env:APPDATA 'Microsoft\Internet Explorer\Quick Launch\User Pinned\TaskBar'),
            $escritorio)
foreach ($s in $sitios) {
    Get-ChildItem $s -Filter "$nombreAcceso*.lnk" -Recurse -ErrorAction SilentlyContinue | ForEach-Object {
        Remove-Item $_.FullName -Force -ErrorAction SilentlyContinue
        Write-Host "  OK: quitado $($_.Name)" -ForegroundColor Green
    }
}

# 3. Borrar los datos de la ventana del panel (avisos, sesión)
if (Test-Path $perfil) { Remove-Item $perfil -Recurse -Force -ErrorAction SilentlyContinue; Write-Host "  OK: datos del panel borrados." -ForegroundColor Green }

# 3b. Quitar el permiso de avisos que puso la instalación
$puerto = 8080
try { $c = Get-Content (Join-Path $dir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json; if ($c.puerto) { $puerto = $c.puerto } } catch {}
foreach ($nombre in 'NotificationsAllowedForUrls', 'AutoplayAllowlist') {
    $clave = "HKCU:\SOFTWARE\Policies\Microsoft\Edge\$nombre"
    if (Test-Path $clave) {
        $props = Get-ItemProperty $clave
        (Get-Item $clave).Property | Where-Object { $props.$_ -match "^http://[^/]+:$puerto$" } |
            ForEach-Object { Remove-ItemProperty -Path $clave -Name $_ -ErrorAction SilentlyContinue }
        if (-not (Get-Item $clave).Property) { Remove-Item $clave -Force -ErrorAction SilentlyContinue }
    }
}

# 4. ¿Borrar también el programa y los pedidos?
Write-Host ""
$hayPedidos = Test-Path (Join-Path $dir 'pedidos.db')
if ($hayPedidos) {
    $r = Read-Host "  ¿Borrar también la carpeta del programa y TODOS LOS PEDIDOS? Antes se guardará una copia en el escritorio. (S/N)"
} else {
    $r = Read-Host "  ¿Borrar también la carpeta del programa? (S/N)"
}
if ($r -match '^[sS]') {
    if ($hayPedidos) {
        $copia = Join-Path $escritorio ("copia-pedidos-" + (Get-Date -Format 'yyyy-MM-dd') + ".db")
        Copy-Item (Join-Path $dir 'pedidos.db') $copia -Force
        Write-Host "  OK: copia de los pedidos guardada en el escritorio: $(Split-Path -Leaf $copia)" -ForegroundColor Green
    }
    Write-Host "  La carpeta se borrará al cerrar esta ventana."
    exit 99
}
Write-Host ""
Write-Host "  Listo. La carpeta del programa y los pedidos se han quedado donde estaban."
Write-Host "  Si no usas Python para nada más, puedes quitarlo en Configuración de Windows > Aplicaciones."
exit 0
