# Bot de pedidos por WhatsApp — Carnicería

## Qué hace

- **Recoge los pedidos** que llegan por WhatsApp. Si al cliente le falta el **nombre**, el **día de recogida** o el **pedido**, se lo pide. Antes de apuntar el pedido le enseña un resumen para que lo confirme.
- **Contesta el horario** cuando alguien lo pregunta, y avisa si eligen un día en que está cerrado (domingos, festivos).
- Si el cliente escribe *"añade 2 chorizos"* después de pedir, se lo suma a su último pedido.
- El cliente puede **anular** su pedido (*"anula el pedido"*, *"ya no lo quiero"*), con confirmación, o **cambiar el día** (*"cámbialo al viernes"*). Otros cambios (*"quita el conejo"*) quedan **apuntados en el pedido** con ⚠. La tienda se entera de todo en **Mensajes**.
- Si escriben con la tienda **cerrada**, el bot les dice cuándo se les contestará (*"mañana a partir de las 8:00"*).
- Se acuerda del nombre de cada cliente para la próxima vez.
- Tiene un botón **"Hablar con nosotros"** que le da al cliente el teléfono de la tienda.
- Cuando empiezas a preparar un pedido, lo **confirmas desde el panel y el cliente recibe un aviso** por WhatsApp.
- **Panel de pedidos** en el navegador: lista por día de recogida, editar, marcar como preparado o entregado, añadir pedidos que te hacen por teléfono e **imprimir todos de una vez** (dos por hoja, o uno por hoja para la zona de empaquetado).

---

## 1. Instalarlo en los ordenadores de la oficina

El bot funciona en **un ordenador (el principal)**. Los demás solo abren el panel, que se conecta al principal por la red de la oficina.

### En el ordenador principal
1. Instala Python desde **python.org** (botón "Download", instalador "Python Install Manager"). Si pregunta cosas en una ventana negra, contesta `y`.
2. Copia esta carpeta a un sitio fijo, por ejemplo `C:\Pedidos` o `Documentos\carniceria-bot`. No la muevas después, porque los accesos directos apuntan ahí.
3. Doble clic en **`instalar.bat`**, elige **1** y apunta el **nombre del ordenador** que te enseña al final.
4. En el escritorio aparece el icono **"Pedidos" + el nombre de tu negocio**. Al abrirlo, arranca el bot (sin ventanas negras) y abre el panel.
5. **Último paso del instalador: instalar el panel como aplicación.** Se abre Edge con el panel: pulsa el botón amarillo **"📌 Instalar como aplicación"** (arriba a la derecha) o el icono de instalar de la barra de direcciones, y luego **Instalar**. A partir de ahí el panel es una aplicación con tu logo: con ella abierta, clic derecho en su icono de la barra de tareas → **Anclar a la barra de tareas**. Así se ve la **bolita roja con el número** en el propio icono de la barra.
6. La primera vez, Windows preguntará si permites a Python usar la red: marca **Redes privadas** y pulsa **Permitir**.

### En cada uno de los otros ordenadores
1. Copia la carpeta (o al menos `instalar.bat`, `instalar.ps1`, `config.json` e `icono.ico`). En estos no hace falta Python.
2. Doble clic en **`instalar.bat`**, elige **2** y escribe el nombre del ordenador principal.
3. Ya tienes el icono **"Pedidos" + el nombre de tu negocio** en el escritorio.
4. Igual que en el principal, al final se abre Edge para **instalar el panel como aplicación** y anclarlo a la barra de tareas.

**Importante:** no ancles a la barra de tareas la ventana del panel *antes* de instalarla como aplicación, porque Windows la tomaría por Edge y le pondría su icono. Si ya lo hiciste, desancla ese icono e instala la aplicación.

Si en algún ordenador no conecta con el nombre, prueba con la IP que te enseñó la instalación del principal. En ese caso, conviene pedir al técnico (o hacer en el router) que esa IP sea fija.

### ✅ Comprobaciones después de instalar (no te las saltes)
Hazlas una vez, con los 3 ordenadores instalados y encendidos:

1. **Avisos:** en cada ordenador, doble clic en `probar_avisos.bat`. Tiene que salir un aviso abajo a la derecha.
2. **Red:** en los otros dos ordenadores, abre el icono del escritorio. Tiene que salir el panel. Si no sale, revisa que en el principal permitiste el acceso a la red (Windows → Firewall → Permitir una aplicación → Python, "Privada" marcado).
3. **Pedido de prueba:** desde el **Simulador**, haz un pedido. En los 3 ordenadores tiene que salir el aviso de pedido nuevo y verse en la lista.
4. **Aviso de que el bot se ha caído:** en el ordenador principal, abre el Administrador de tareas (`Ctrl+Mayús+Esc`), busca **Python** y pulsa **Finalizar tarea**. Espera **2–3 minutos**: en los otros ordenadores (y en el principal) tiene que salir el aviso *"El bot de pedidos NO está funcionando"*. Después vuelve a abrir el icono del escritorio en el principal: en menos de un minuto debe salir *"El bot de pedidos vuelve a funcionar"*.
5. **Reinicio:** reinicia el ordenador principal y comprueba que, al iniciar sesión, el bot arranca solo, el panel se abre y el indicador de arriba a la derecha no está en rojo.

Si alguna falla, apunta cuál y en qué ordenador, y mira el archivo `bot.log` de la carpeta del programa.

### Avisos de pedidos nuevos
Los avisos los lanza un pequeño programa, el **avisador**, que funciona escondido en cada ordenador y no depende del navegador. `instalar.bat` lo deja puesto para que arranque solo al encender. Al terminar la instalación sale un **aviso de prueba**.

Cuando entra un pedido por WhatsApp:
- sale un **aviso de Windows con sonido** (con el nombre, el día y lo que pide), que se queda en pantalla hasta que pulsas **"Entendido"**. Sale aunque el panel esté cerrado,
- si el panel está abierto, su icono (en la barra de Windows y en la pestaña) muestra una **bolita roja con el número** de pedidos sin ver, aparece un **banner amarillo** y el pedido sale **resaltado** en la lista.

La bolita y el banner se quitan al pinchar en el pedido o al pulsar **"✔ Marcar como vistos"**.

Para comprobar los avisos cuando quieras: doble clic en **`probar_avisos.bat`**. Si no sale nada, ve a **Configuración de Windows → Sistema → Notificaciones**, activa las notificaciones y **Windows PowerShell** (es quien firma los avisos), y quita **"No molestar"**.

### Mensajes (lo que no son pedidos)
En la barra de arriba, **Mensajes** muestra todas las conversaciones con los clientes, como un WhatsApp dentro del panel.
- Cuando un cliente escribe algo que no es un pedido (una pregunta, un audio, una foto, o pulsa "Hablar con nosotros"), el bot le dice que la consulta está recibida, y a ti te sale un **aviso de Windows**. En la barra aparece **Mensajes** con un número rojo.
- Abre la conversación, escribe tu respuesta y pulsa **Enviar**: al cliente le llega en su WhatsApp. Pon **tu nombre** en la casilla de al lado: el cliente verá *"**Lucía:** …"* y sabrá quién le atiende. Cada ordenador recuerda el nombre (si no quieres firmar, pon `"firmar_respuestas": false` en `config.json`). Mientras hablas tú, el bot se calla con ese cliente durante 2 h (o pulsa **Reactivar el bot**).
- **Peticiones de llamada:** si el cliente escribe *"¿me podéis llamar?"*, *"llamadme"*…, el bot le dice que le llamaréis y la conversación sale **la primera de la lista con 📞**, con su teléfono en grande (y un aviso de Windows *"📞 Carmen quiere que le llaméis"*). Cuando le hayáis llamado, pulsa **✔ Ya le hemos llamado**.
- Si no hace falta contestar, pulsa **✔ Marcar como atendida**.
- **+ Apuntar como pedido** abre un pedido nuevo con el nombre y el teléfono ya puestos (útil si te lo piden por audio).
- **Límite de WhatsApp:** solo puedes escribir gratis a un cliente si te ha escrito en las **últimas 24 horas**. Si ha pasado más tiempo, el panel te lo indica: llámale, o espera a que vuelva a escribir.
- Desde la lista de pedidos, el icono **💬** junto al teléfono abre la conversación de ese cliente.

### ¿Está funcionando? (indicador de estado)
Arriba a la derecha del panel verás:
- **🟢 Funcionando**: todo bien.
- **🟠 Revisar**: falta algo de configuración (por ejemplo, WhatsApp todavía en modo pruebas).
- **🔴 Problema**: los mensajes no están entrando o WhatsApp está rechazando envíos (por ejemplo, el token ha caducado). Sale también un recuadro rojo que explica qué pasa y qué hacer.

Cada 5 minutos el bot comprueba por internet que Meta puede llegar hasta él, y si ngrok se ha cerrado lo vuelve a abrir. Además, el **avisador** de cada ordenador lanza un aviso de Windows:
- si hay un problema con WhatsApp,
- si el **ordenador principal deja de responder** durante más de 2 minutos (apagado, colgado, sin red…),
- y otro aviso cuando todo vuelve a funcionar.

### Protección de datos
- La **primera vez** que un cliente escribe, el bot le explica qué datos se guardan y que puede pedir que se borren escribiendo *BORRAR MIS DATOS*. El texto está en `config.json` (`mensajes → privacidad`).
- Si lo pide, te llega a **Mensajes**. En la conversación, pulsa **🗑 Borrar datos**: se borra la conversación y su nombre y teléfono de los pedidos, y el bot le confirma el borrado si han pasado menos de 24 h.
- Las conversaciones de más de un año se borran solas (se puede cambiar en `config.json`).
- Esto es una ayuda para cumplir la normativa, no asesoramiento legal: conviene que tu gestoría revise el texto.

### Probar sin WhatsApp
En el panel, arriba, entra en **Simulador**: escribe como si fueras un cliente y verás llegar el pedido y su aviso.

## 2. Ponerlo a tu gusto: `config.json`

La primera vez que arrancas el bot (o ejecutas `instalar.bat`) se crea `config.json` copiando `config.ejemplo.json`. Tus datos van en `config.json`, que **no se sube a GitHub** (está en `.gitignore`).

Ábrelo con el Bloc de notas. Respeta las comillas y las comas, y reinicia el bot cuando lo cambies.

| Dato | Para qué sirve |
|---|---|
| `negocio` | El nombre que dice el bot ("Carnicería Pablo", por ejemplo) |
| `horario` | El texto del horario. `\n` es un salto de línea |
| `dias_cerrado` | Días de la semana en que no se recogen pedidos |
| `fechas_cerrado` | Festivos sueltos, en formato `AAAA-MM-DD` |
| `telefono_tienda` | El teléfono que se da al cliente que pulsa "Hablar con nosotros". **Rellénalo** |
| `mensajes` | Los textos que manda el bot: "hablar con nosotros", "pedido recibido", "pedido listo" (con y sin importe), "pedido en curso", "fuera de horario", "privacidad"… Puedes usar los huecos `{telefono_tienda}`, `{numero}`, `{fecha}`, `{nombre}` e `{importe}`. Para un salto de línea, escribe `\n` |
| `panel_clave` | **Cámbiala**: es la contraseña del panel |
| `panel_solo_local` | `true` = el panel solo se abre desde la red de la tienda (recomendado) |
| `horario_atencion` | Horas de apertura de cada día (para el aviso de "ahora estamos cerrados"). Formato: `"8:00-14:00, 15:30-19:00"` |
| `borrar_conversaciones_tras_dias` | Las conversaciones más antiguas que esto se borran solas (365 = un año). `0` = no borrar nunca |
| `borrar_datos_pedidos_tras_dias` | Si pones un número (por ejemplo 730), a los pedidos entregados o anulados más antiguos se les borra el nombre y el teléfono. `0` = nunca |

El resto de textos que dice el bot están en `bot.py` (busca `PREGUNTA`, `PLANTILLA` o el mensaje que quieras cambiar). Se pueden cambiar sin miedo, siempre que no borres las comillas.

## 3. Usar el panel

- **Hoy / Mañana** en la barra de arriba: los pedidos para ese día. Arriba de todo salen siempre los pedidos **⚠ Sin fecha** (cuando el cliente escribió un día que el bot no entendió) para que no se pierdan.
- **🖨️ Imprimir todos** imprime lo que estás viendo. También puedes marcar casillas e **imprimir marcados**. Si eliges **"Un pedido por hoja"**, cada pedido sale en una hoja con letra grande.
- **✔ Listo**: cuando el pedido está preparado, escribe el **importe** en la casilla de al lado (por ejemplo `23,45`) y pulsa **✔ Listo**. Si el cliente escribió en las últimas 24 h, el bot le avisa enseguida (*"Tu pedido ya está listo. Importe: 23,45 €"*). Si no, no se le manda nada (sería de pago) y en la lista pone **⏳ se le dirá cuando pregunte**: en cuanto el cliente pregunte *"¿está listo?"* (o escriba cualquier cosa), el bot le dice que está listo y el importe. Si te equivocas de importe, corrígelo y pulsa **✔ Listo** otra vez.
- **Entregado**, cuando lo recojan.
- Por defecto la lista enseña los pedidos **sin preparar**. Con el filtro de estado puedes ver los listos, los entregados, los anulados o todos.
- **+ Nuevo pedido** sirve para apuntar pedidos que te hacen por teléfono o en la tienda.
- La lista se actualiza sola cada minuto.
- Desde otro ordenador, móvil o tablet **conectado al wifi de la tienda**, abre `http://IP-DEL-ORDENADOR:8080`. La IP la ves en Windows con el comando `ipconfig` (algo tipo `192.168.1.35`).

## 4. Conectarlo a WhatsApp

### 4.1 El número

El número de WhatsApp de la carnicería pasa a ser **solo del bot**: los clientes siguen escribiendo al mismo número de siempre, pero ese número **deja de estar en el móvil**. Todo se atiende desde el panel: los pedidos en **Pedidos** y el resto de mensajes en **Mensajes**.

Antes del cambio:
1. **Exporta los chats** que quieras guardar: en WhatsApp, entra en el chat → ⋮ → Más → Exportar chat.
2. En el móvil, **elimina la cuenta de WhatsApp** de ese número: Ajustes → Cuenta → Eliminar cuenta. Meta no deja conectar a la API un número que sigue en la app.
3. Deja la **SIM en un teléfono**: Meta enviará un SMS o hará una llamada con un código para verificar el número. Las **llamadas normales de teléfono** siguen llegando a esa SIM como siempre. Las llamadas **por WhatsApp** ya no.

### 4.2 Alta en Meta (gratis)

1. Entra en **developers.facebook.com** con tu cuenta de Facebook y pulsa **"Crear app"**, tipo **Empresa** (Business).
2. Añade el producto **WhatsApp**. Meta te da un **número de prueba** gratis para empezar.
3. En **WhatsApp → Configuración de la API** copia:
   - el **Identificador del número de teléfono** → `phone_number_id`
   - el **Token de acceso** → `token`. El token temporal caduca a las 24 h. Para uno permanente: **business.facebook.com → Configuración → Usuarios del sistema**, crea uno, dale acceso a la app y genera un token con los permisos `whatsapp_business_messaging` y `whatsapp_business_management`.
4. En **Configuración de la app → Básica** copia la **Clave secreta de la app** → `app_secret`.
5. Pégalo todo en `config.json`, en el apartado `whatsapp`, e inventa una palabra para `verify_token`.

### 4.3 Hacer que Meta llegue a tu ordenador

Meta necesita una dirección de internet que llegue a tu ordenador. La forma gratuita más sencilla es **ngrok**:

1. Crea una cuenta en **ngrok.com**, instálalo y reclama tu **dominio fijo gratuito** (sección *Domains*).
2. Con el bot arrancado, abre otra ventana y ejecuta:
   `ngrok http --url=TU-DOMINIO.ngrok-free.app 8080`

Si tienes un dominio propio, **Cloudflare Tunnel** también es gratis y muy estable.

### 4.4 Configurar el webhook en Meta

En tu app, ve a **WhatsApp → Configuración → Webhook**:

- **URL de devolución de llamada:** `https://TU-DOMINIO.ngrok-free.app/webhook`
- **Token de verificación:** la palabra que pusiste en `verify_token`
- Pulsa **Verificar y guardar**. Luego, en **Campos del webhook**, suscríbete a **messages**. Si usas coexistencia, suscríbete también a **smb_message_echoes**.

Reinicia el bot y escribe al número desde tu móvil. Con el número de prueba, primero tienes que añadir tu móvil como destinatario permitido en esa misma página.

### 4.5 El aviso de "pedido listo" y la regla de las 24 horas

WhatsApp solo deja que el bot escriba gratis a un cliente durante las **24 horas siguientes a su último mensaje**. Por eso el sistema funciona así, **sin pagar nunca**:
- Al confirmar el pedido, el bot le dice al cliente que el día de recogida escriba **¿ESTÁ LISTO?**, y le deja un botón **📦 ¿Está listo?**.
- Cuando pulsas **✔ Listo** con el importe: si el cliente escribió hace menos de 24 h, se le avisa en el momento. Si no, se espera a que pregunte o escriba, y entonces el bot se lo dice al instante, gratis.
- El bot entiende *"¿está listo?"*, *"¿cuánto es?"*, *"¿puedo pasar ya?"*… Si todavía no está, contesta que se está preparando.

**Si algún día prefieres que el aviso salga siempre en el momento** (pagando unos 2 céntimos por aviso cuando han pasado más de 24 h):
1. Entra en **business.facebook.com → WhatsApp Manager → Plantillas de mensajes → Crear plantilla**.
2. Categoría: **Utilidad**. Nombre: `pedido_listo`. Idioma: **Español**.
3. Texto, con los 4 huecos en este orden (nombre, número de pedido, fecha, importe):
   `Hola {{1}}, tu pedido Nº {{2}} ya está listo para recoger el {{3}}. Importe: {{4}} €. ¡Te esperamos en la tienda!`
4. Cuando Meta la apruebe, en `config.json` pon `"usar_plantilla_si_pasan_24h": true` y `"nombre": "pedido_listo"` en `plantilla_listo`.

### 4.6 Pasar a tu número real

En **WhatsApp → Configuración de la API → Añadir número de teléfono**, sigue los pasos. Meta te pedirá verificar la empresa en el Business Manager. Cuando termines, cambia el `phone_number_id` en `config.json`.

## 5. Dejarlo funcionando cada día

- **El ordenador principal tiene que estar encendido** para que el bot conteste y entren los pedidos. Si en `instalar.bat` dijiste que sí a "arrancar solo al encender", no tienes que hacer nada más.
- **ngrok** también arranca solo si pones tu dominio en `config.json`, en `"ngrok": {"dominio": "tu-dominio.ngrok-free.app"}`. El programa `ngrok.exe` tiene que estar instalado, o copiado en esta carpeta.
- **Si el ordenador principal está apagado:** los mensajes no se pierden. Meta los reintenta durante un máximo de 7 días, pero con reintentos cada vez más espaciados. Al encender, pueden tardar en entrar desde minutos hasta horas, y mientras tanto el cliente no recibe respuesta. Por eso conviene dejarlo encendido en horario de tienda, o pasar más adelante a un servidor en internet (unos 4–5 €/mes).
- **Para parar el bot del todo:** abre el Administrador de tareas (`Ctrl+Mayús+Esc`) y finaliza "Python". Si quieres verlo funcionar con ventana, como antes, usa `arrancar.bat`.
- Si algo falla, mira el archivo **`bot.log`** de la carpeta: ahí apunta lo que va pasando.
- **Copia de seguridad:** todos los pedidos están en el archivo `pedidos.db`. Cópialo de vez en cuando a un USB o a la nube.

### Desinstalar
Doble clic en **`desinstalar.bat`**, en cada ordenador donde lo instalaste. Para el bot, cierra el panel y quita los accesos directos y el arranque automático. Luego te pregunta si quieres borrar también la carpeta con los pedidos. Si dices que sí, antes guarda una copia de los pedidos en el escritorio.

## 6. Cuánto cuesta

- El programa, ngrok (dominio gratuito) y todas las respuestas del bot: **0 €**. El aviso de "pedido listo" también es gratis, porque solo se manda dentro de las 24 h o cuando el cliente pregunta.
- Solo pagarías (unos 2 céntimos por aviso) si activas `usar_plantilla_si_pasan_24h`.
- Coste opcional: una SIM si usas número nuevo y la luz del ordenador.

## 7. Limitaciones

- **No entiende audios ni fotos:** pide amablemente al cliente que lo escriba.
- Las fechas las entiende escritas como *sábado*, *mañana*, *pasado mañana*, *28/11*, *3 de diciembre* o *el finde*. Si no entiende el día, lo pregunta una vez más, y si sigue sin entenderlo apunta lo que escribió el cliente y el pedido sale como **⚠ Sin fecha** en el panel.
- Al bot le da igual lo que pidan: no comprueba si hay género. Eso lo decides tú al preparar.
