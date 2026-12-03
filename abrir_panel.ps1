# Abre el panel de pedidos (en los ordenadores que no son el principal).
# Si el panel está instalado como aplicación, abre la aplicación (con su icono propio).
param([string]$Servidor = "localhost", [switch]$Instalar)
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$puerto = 8080
try { $c = Get-Content (Join-Path $dir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json; if ($c.puerto) { $puerto = $c.puerto } } catch {}
$origen = "http://${Servidor}:$puerto"
$perfil = Join-Path $env:LOCALAPPDATA 'PedidosCarniceria'
$comunes = @("--user-data-dir=`"$perfil`"", "--unsafely-treat-insecure-origin-as-secure=$origen", "--no-first-run")

if ($Instalar) {
    # Ventana normal de Edge para poder pulsar "Instalar"
    Start-Process msedge -ArgumentList ($comunes + "$origen/pedidos")
    exit 0
}

# Identificador de la aplicación instalada (mismo cálculo que hace Edge)
$sha = [Security.Cryptography.SHA256]::Create()
$bytes = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes("$origen/pedidos"))
$hex = -join ($bytes[0..15] | ForEach-Object { $_.ToString('x2') })
$app = -join ($hex.ToCharArray() | ForEach-Object { [char]([int][char]'a' + [Convert]::ToInt32([string]$_, 16)) })

if (Test-Path (Join-Path $perfil "Default\Web Applications\Manifest Resources\$app")) {
    Start-Process msedge -ArgumentList ($comunes + "--profile-directory=Default", "--app-id=$app")
} else {
    Start-Process msedge -ArgumentList ($comunes + "--app=$origen/pedidos", "--autoplay-policy=no-user-gesture-required")
}
