# Avisador de pedidos nuevos: lanza notificaciones de Windows sin depender del navegador.
# Funciona en segundo plano. Uso:  avisador.ps1 [-Servidor NOMBRE] [-Probar]
param([string]$Servidor = "localhost", [switch]$Probar)
$ErrorActionPreference = 'SilentlyContinue'
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$cfg = Get-Content (Join-Path $dir 'config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$puerto = if ($cfg.puerto) { $cfg.puerto } else { 8080 }
$base = "http://${Servidor}:$puerto"
$auth = 'Basic ' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("$($cfg.panel_usuario):$($cfg.panel_clave)"))
$datos = Join-Path $env:LOCALAPPDATA 'PedidosCarniceria'
New-Item -ItemType Directory -Force -Path $datos | Out-Null
$logo = Join-Path $dir 'logo.png'
if (-not (Test-Path $logo)) { $logo = Join-Path $datos 'logo.png' }

[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
$appId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'

function Avisar([string]$titulo, [string]$texto) {
    $t = [Security.SecurityElement]::Escape($titulo)
    $c = [Security.SecurityElement]::Escape($texto)
    $img = ''
    if (Test-Path $logo) { $img = "<image placement=""appLogoOverride"" hint-crop=""circle"" src=""file:///$($logo -replace '\\','/')""/>" }
    $xml = @"
<toast scenario="reminder">
  <visual><binding template="ToastGeneric"><text>$t</text><text>$c</text>$img</binding></visual>
  <actions><action content="Entendido" arguments="dismiss" activationType="system"/></actions>
  <audio src="ms-winsoundevent:Notification.Reminder"/>
</toast>
"@
    $doc = New-Object Windows.Data.Xml.Dom.XmlDocument
    $doc.LoadXml($xml)
    [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($appId).Show([Windows.UI.Notifications.ToastNotification]::new($doc))
}

if ($Probar) {
    Avisar "Avisos de pedidos funcionando" "Así te avisaremos cuando entre un pedido por WhatsApp."
    exit 0
}

# Solo un avisador a la vez en cada ordenador
$creado = $false
$mutex = New-Object System.Threading.Mutex($true, 'Local\AvisadorPedidosCarniceria', [ref]$creado)
if (-not $creado) { exit 0 }

$cliente = New-Object Net.WebClient
$cliente.Encoding = [Text.Encoding]::UTF8
$archivoVisto = Join-Path $datos 'avisador_visto.txt'
$visto = 0
$inicializado = Test-Path $archivoVisto
if ($inicializado) { $visto = [int](Get-Content $archivoVisto -Raw) }
$archivoVistoMsg = Join-Path $datos 'avisador_visto_mensajes.txt'
$vistoMsg = 0
$inicializadoMsg = Test-Path $archivoVistoMsg
if ($inicializadoMsg) { $vistoMsg = [int](Get-Content $archivoVistoMsg -Raw) }

$fallos = 0
$avisadoCaida = $false
$ultimoEstado = 'ok'

while ($true) {
    try {
        $cliente.Headers['Authorization'] = $auth
        $r = $cliente.DownloadString("$base/api/nuevos?desde=$visto&desde_msg=$vistoMsg") | ConvertFrom-Json
        if (-not $inicializado -or [int]$r.ultimo -lt $visto) {
            $visto = [int]$r.ultimo                     # primera vez (o base de datos nueva): no avisar de lo antiguo
            $inicializado = $true
        } else {
            foreach ($p in $r.nuevos) {
                if ([int]$p.id -gt $visto) {
                    Avisar "Nuevo pedido Nº $($p.id) — $($p.nombre)" "$($p.cuando)`n$($p.pedido)"
                }
            }
            if ([int]$r.ultimo -gt $visto) { $visto = [int]$r.ultimo }
        }
        Set-Content -Path $archivoVisto -Value $visto

        # Consultas (mensajes que no son pedidos): un aviso por cliente
        if (-not $inicializadoMsg -or [int]$r.ultimo_msg -lt $vistoMsg) {
            $vistoMsg = [int]$r.ultimo_msg
            $inicializadoMsg = $true
        } else {
            $porCliente = @{}
            foreach ($m in $r.consultas) {
                if ([int]$m.id -gt $vistoMsg) { $porCliente[$m.telefono] = $m }
            }
            foreach ($m in $porCliente.Values) {
                if ($m.llamar) { Avisar "📞 $($m.nombre) quiere que le llaméis" "Teléfono: $($m.tel)`n$($m.texto)" }
                else { Avisar "Nueva consulta de $($m.nombre)" "$($m.texto)" }
            }
            if ([int]$r.ultimo_msg -gt $vistoMsg) { $vistoMsg = [int]$r.ultimo_msg }
        }
        Set-Content -Path $archivoVistoMsg -Value $vistoMsg

        # El ordenador principal responde otra vez
        if ($avisadoCaida) { Avisar "El bot de pedidos vuelve a funcionar" "Se ha recuperado la conexión con el ordenador principal." }
        $fallos = 0; $avisadoCaida = $false

        # Problemas con WhatsApp (token caducado, sin internet...)
        if ($r.estado -eq 'error' -and $ultimoEstado -ne 'error') {
            Avisar "⚠️ Problema con el bot de pedidos" (($r.problemas -join "`n"))
        } elseif ($r.estado -ne 'error' -and $ultimoEstado -eq 'error') {
            Avisar "El bot de pedidos vuelve a funcionar" "El problema con WhatsApp se ha solucionado."
        }
        $ultimoEstado = $r.estado
    } catch {
        # No responde el ordenador principal: avisar si dura más de 2 minutos (8 intentos)
        $fallos++
        if ($fallos -ge 8 -and -not $avisadoCaida) {
            Avisar "⚠️ El bot de pedidos NO está funcionando" "No responde el ordenador principal ($Servidor). Comprueba que está encendido y que el bot está abierto: los pedidos no están entrando."
            $avisadoCaida = $true
        }
    }
    Start-Sleep -Seconds 15
}
