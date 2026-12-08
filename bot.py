#!/usr/bin/env python3
"""
Bot de pedidos por WhatsApp para la carnicería + panel de pedidos.

- Contesta el horario cuando lo preguntan.
- Recoge pedidos y se asegura de que traigan NOMBRE, DÍA DE RECOGIDA y PEDIDO.
- Guarda los pedidos en una lista (pedidos.db) que se ve, edita e imprime
  desde el navegador: http://localhost:8080/pedidos
- Trae un simulador para probarlo sin WhatsApp: http://localhost:8080/simulador

Solo usa Python 3 (3.9 o más nuevo). No hay que instalar nada más.
Arrancar con ventana:       py bot.py
Arrancar oculto y abrir el panel (lo que hace el acceso directo del escritorio):   pyw bot.py --abrir
"""

import base64
import hashlib
import hmac
import html
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import traceback
import unicodedata
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE, "config.json")
DB_PATH = os.path.join(BASE, "pedidos.db")

if not os.path.exists(CONFIG_PATH) and os.path.exists(os.path.join(BASE, "config.ejemplo.json")):
    import shutil
    shutil.copyfile(os.path.join(BASE, "config.ejemplo.json"), CONFIG_PATH)   # primera vez: se parte del ejemplo

with open(CONFIG_PATH, encoding="utf-8") as f:
    CFG = json.load(f)

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_N = ["lunes", "martes", "miercoles", "jueves", "viernes", "sabado", "domingo"]
MESES_N = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
           "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
ESTADOS = ["pendiente", "confirmado", "preparado", "entregado", "anulado"]
ACTIVOS = ("pendiente", "confirmado")


# ---------------------------------------------------------------- utilidades

def norm(s):
    """Minúsculas y sin tildes, letra a letra (mantiene la longitud)."""
    return "".join(unicodedata.normalize("NFD", c)[0].lower() for c in (s or ""))


def ahora():
    return datetime.now().isoformat(timespec="seconds")


def fecha_bonita(iso):
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return f"{DIAS[d.weekday()]} {d.day}/{d.month}"


def esc(s):
    return html.escape(str(s if s is not None else ""))


class _Huecos(dict):
    def __missing__(self, k):
        return ""


TEXTOS_POR_DEFECTO = {
    "hablar_con_nosotros": "Si quieres que te atendamos en persona, ponte en contacto con nosotros en nuestro teléfono: {telefono_tienda}.",
    "pedido_recibido": "✅ Hemos recibido tu pedido Nº {numero} para el {fecha}.\n\nEl día de recogida, escríbenos *¿ESTÁ LISTO?* (o pulsa el botón) y te diremos si tu pedido está preparado y el importe.",
    "pedido_listo": "✅ ¡Hola {nombre}! Tu pedido Nº {numero} ya está listo para recoger el {fecha}. Importe: {importe} €. ¡Te esperamos en la tienda!",
    "pedido_listo_sin_importe": "✅ ¡Hola {nombre}! Tu pedido Nº {numero} ya está listo para recoger el {fecha}. ¡Te esperamos en la tienda!",
    "pedido_en_curso": "⏳ Tu pedido Nº {numero} para el {fecha} todavía se está preparando. Vuelve a preguntarnos en un rato.",
    "sin_pedidos": "No encuentro ningún pedido pendiente con este número. Si crees que es un error, escríbenos y lo miramos.",
    "pedido_en_preparacion": "Hola {nombre}, ya estamos preparando tu pedido Nº {numero} para el {fecha}.",
    "privacidad": "ℹ️ Para gestionar tus pedidos, {negocio} guarda tu nombre, tu teléfono y los mensajes que nos envías. Si quieres que borremos tus datos, escribe *BORRAR MIS DATOS*.",
    "borrar_datos_recibido": "Hemos recibido tu petición. Borraremos tus datos en los próximos días.",
    "datos_borrados": "✅ Hemos borrado tus datos de nuestro sistema. Si vuelves a escribirnos, empezaremos de cero.",
    "fuera_de_horario": "🌙 Ahora mismo la tienda está cerrada. Te contestaremos {cuando}.",
    "llamada_pedida": "📞 De acuerdo, te llamaremos en cuanto podamos al número desde el que nos escribes. Ten en cuenta que los días de mayor demanda de trabajo podemos tardar un poco. ¡Gracias!",
    "consulta_recibida": "👋 {saludo} Soy el asistente de {negocio}.\n\n📩 Si es una consulta, ya la hemos recibido y te contestamos por aquí en cuanto podamos.\n\nPara hacer un pedido o ver el horario, pulsa un botón:",
}


def texto_cfg(clave, **datos):
    """Coge un mensaje de config.json ("mensajes") y rellena los {huecos}."""
    plantilla = CFG.get("mensajes", {}).get(clave) or TEXTOS_POR_DEFECTO[clave]
    datos.setdefault("telefono_tienda", CFG.get("telefono_tienda", ""))
    datos.setdefault("negocio", CFG.get("negocio", ""))
    texto = plantilla.format_map(_Huecos(datos))
    return re.sub(r"[ \t]+([!?,.])", r"\1", texto)   # "¡Hola !" -> "¡Hola!" si falta el nombre


def tel_completo(tel):
    """Deja el teléfono como lo quiere WhatsApp: solo números y con prefijo (34 por defecto)."""
    t = re.sub(r"\D", "", tel or "")
    if t.startswith("00"):
        t = t[2:]
    if len(t) == 9:
        t = CFG.get("prefijo_pais", "34") + t
    return t


# ---------------------------------------------------------------- base de datos

def db():
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def q(sql, params=(), uno=False):
    con = db()
    try:
        cur = con.execute(sql, params)
        return cur.fetchone() if uno else cur.fetchall()
    finally:
        con.close()


def ex(sql, params=()):
    con = db()
    try:
        cur = con.execute(sql, params)
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def init_db():
    con = db()
    con.executescript("""
    CREATE TABLE IF NOT EXISTS pedidos(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        telefono TEXT DEFAULT '', nombre TEXT DEFAULT '',
        fecha TEXT DEFAULT '', dia_texto TEXT DEFAULT '',
        pedido TEXT DEFAULT '', notas TEXT DEFAULT '',
        estado TEXT DEFAULT 'pendiente', origen TEXT DEFAULT 'whatsapp',
        creado TEXT, modificado TEXT);
    CREATE TABLE IF NOT EXISTS conversaciones(
        telefono TEXT PRIMARY KEY, estado TEXT DEFAULT 'libre',
        borrador TEXT DEFAULT '{}', esperando TEXT DEFAULT '',
        pausa_hasta TEXT DEFAULT '', ultimo_nombre TEXT DEFAULT '',
        actualizado TEXT);
    CREATE TABLE IF NOT EXISTS procesados(id TEXT PRIMARY KEY, creado TEXT);
    CREATE TABLE IF NOT EXISTS mensajes(
        id INTEGER PRIMARY KEY AUTOINCREMENT, telefono TEXT, nombre TEXT DEFAULT '',
        quien TEXT, texto TEXT, consulta INTEGER DEFAULT 0, resuelto INTEGER DEFAULT 0, creado TEXT);
    CREATE INDEX IF NOT EXISTS mensajes_tel ON mensajes(telefono, id);
    CREATE TABLE IF NOT EXISTS sim_salida(id INTEGER PRIMARY KEY AUTOINCREMENT, telefono TEXT, texto TEXT, leido INTEGER DEFAULT 0);
    """)
    # Columnas nuevas (para bases de datos creadas con la versión anterior)
    for tabla, col in (("pedidos", "avisado TEXT DEFAULT ''"), ("pedidos", "mensaje TEXT DEFAULT ''"),
                       ("pedidos", "importe TEXT DEFAULT ''"),
                       ("conversaciones", "ultimo_cliente TEXT DEFAULT ''"),
                       ("conversaciones", "privacidad TEXT DEFAULT ''"),
                       ("conversaciones", "llamar TEXT DEFAULT ''")):
        try:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    con.commit()
    con.close()


def cargar_conv(tel):
    r = q("SELECT * FROM conversaciones WHERE telefono=?", (tel,), uno=True)
    if not r:
        return {"telefono": tel, "estado": "libre", "borrador": {}, "esperando": "",
                "pausa_hasta": "", "ultimo_nombre": "", "actualizado": ahora()}
    c = dict(r)
    c["borrador"] = json.loads(c["borrador"] or "{}")
    return c


def guardar_conv(c):
    ex("""INSERT INTO conversaciones(telefono,estado,borrador,esperando,pausa_hasta,ultimo_nombre,actualizado)
          VALUES(?,?,?,?,?,?,?)
          ON CONFLICT(telefono) DO UPDATE SET estado=excluded.estado, borrador=excluded.borrador,
          esperando=excluded.esperando, pausa_hasta=excluded.pausa_hasta,
          ultimo_nombre=excluded.ultimo_nombre, actualizado=excluded.actualizado""",
       (c["telefono"], c["estado"], json.dumps(c["borrador"], ensure_ascii=False),
        c["esperando"], c["pausa_hasta"], c["ultimo_nombre"], ahora()))


def marcar_mensaje_cliente(tel):
    """Apunta cuándo escribió el cliente por última vez (para la ventana de 24 h de WhatsApp)."""
    ex("""INSERT INTO conversaciones(telefono, ultimo_cliente, actualizado) VALUES(?,?,?)
          ON CONFLICT(telefono) DO UPDATE SET ultimo_cliente=excluded.ultimo_cliente""", (tel, ahora(), ahora()))


def registrar(tel, quien, texto, nombre=""):
    """Guarda un mensaje de la conversación. quien = 'cliente', 'bot' o 'tienda'."""
    return ex("INSERT INTO mensajes(telefono,nombre,quien,texto,creado) VALUES(?,?,?,?,?)",
              (tel, nombre or "", quien, texto or "", ahora()))


MSG_ACTUAL = {"id": None}      # mensaje del cliente que se está procesando (siempre dentro de LOCK)


def marcar_consulta():
    """El mensaje actual no es un pedido: que lo vea la tienda en 'Mensajes'."""
    if MSG_ACTUAL["id"]:
        ex("UPDATE mensajes SET consulta=1, resuelto=0 WHERE id=?", (MSG_ACTUAL["id"],))


def nombre_cliente(tel):
    c = q("SELECT ultimo_nombre FROM conversaciones WHERE telefono=?", (tel,), uno=True)
    if c and c["ultimo_nombre"]:
        return c["ultimo_nombre"]
    m = q("SELECT nombre FROM mensajes WHERE telefono=? AND nombre!='' ORDER BY id DESC LIMIT 1", (tel,), uno=True)
    return m["nombre"] if m else ""


def pausar(tel, horas):
    c = cargar_conv(tel)
    c["pausa_hasta"] = (datetime.now() + timedelta(hours=horas)).isoformat(timespec="seconds")
    guardar_conv(c)


# ---------------------------------------------------------------- entender fechas

def parse_fecha(texto, hoy=None):
    """Saca una fecha de cosas como 'sábado', 'mañana', '28/11', 'el 3 de diciembre'."""
    hoy = hoy or date.today()
    n = norm(texto)

    m = re.search(r"(?<!las )(?<!la )(?<!sobre )\b(\d{1,2})\s*[/\-.]\s*(\d{1,2})(?:\s*[/\-.]\s*(\d{2,4}))?\b"
                  r"(?!\s*(?:kg|kilo|k\b|g\b|gr|h\b|horas))", n)
    if m:
        d, mes = int(m.group(1)), int(m.group(2))
        anio = int(m.group(3)) if m.group(3) else hoy.year
        if anio < 100:
            anio += 2000
        try:
            f = date(anio, mes, d)
            if not m.group(3) and f < hoy - timedelta(days=7):
                f = date(anio + 1, mes, d)
            return f
        except ValueError:
            pass

    m = re.search(r"\b(\d{1,2})\s+de\s+(" + "|".join(MESES_N) + r")\b", n)
    if m:
        d, mes = int(m.group(1)), MESES_N.index(m.group(2)) + 1
        try:
            f = date(hoy.year, mes, d)
            return f if f >= hoy - timedelta(days=7) else date(hoy.year + 1, mes, d)
        except ValueError:
            pass

    m = re.search(r"\b(" + "|".join(DIAS_N) + r")\b", n)
    if m:
        objetivo = DIAS_N.index(m.group(1))
        return hoy + timedelta(days=(objetivo - hoy.weekday()) % 7)

    if re.search(r"\b(finde|fin de semana)\b", n):
        return hoy + timedelta(days=(5 - hoy.weekday()) % 7)
    if re.search(r"\bpasado\s+manana\b", n):
        return hoy + timedelta(days=2)
    sin_franja = re.sub(r"\b(por|de|a|en|esta)\s+la\s+manana\b|\besta\s+manana\b", " ", n)
    if re.search(r"\bmanana\b", sin_franja):
        return hoy + timedelta(days=1)
    if re.search(r"\bhoy\b", n):
        return hoy

    m = re.search(r"\bdia\s+(\d{1,2})\b", n)
    if m:
        d = int(m.group(1))
        for extra in (0, 1):
            mes = (hoy.month - 1 + extra) % 12 + 1
            anio = hoy.year + ((hoy.month - 1 + extra) // 12)
            try:
                f = date(anio, mes, d)
                if f >= hoy:
                    return f
            except ValueError:
                continue
    return None


# ---------------------------------------------------------------- entender mensajes

ETIQUETAS = re.compile(
    r"^\s*[*\-•_]*\s*(a nombre de|nombre|dia de recogida|dia recogida|fecha de recogida|"
    r"dia|fecha|recogida|recoger|pedido)\s*[*_]*\s*[:=\-]\s*")
CAMPO_DE = {"a nombre de": "nombre", "nombre": "nombre", "pedido": "pedido"}


def sacar_etiquetas(texto):
    """Lee mensajes tipo 'Nombre: Juan / Día: sábado / Pedido: ...'."""
    campos, actual = {}, None
    for linea in texto.splitlines():
        m = ETIQUETAS.match(norm(linea))
        if m:
            actual = CAMPO_DE.get(m.group(1), "dia")
            valor = linea[m.end():].strip()
            campos[actual] = (campos.get(actual, "") + "\n" + valor).strip()
        elif actual and linea.strip():
            campos[actual] = (campos.get(actual, "") + "\n" + linea.strip()).strip()
    return {k: v.strip(" *_") for k, v in campos.items()}


def pregunta_horario(n):
    return re.search(r"\bhorarios?\b|\bhoras?\b.*\b(abr|cerr)|\babr(e|en|is|ir|ireis)\b|"
                     r"\babiert[oa]s?\b|\bcerr(ais|ado|ados|ar|is|areis)\b|\bque hora\b", n)


def parece_pedido(n, texto):
    # Quitamos antes el día ("para el viernes a las 11") para que sus números no confundan.
    n = re.sub(r"\s+", " ", quitar_tramos(n, [m.span() for m in DIA_FRASE.finditer(n)]))
    if re.search(r"\b(\d+(?:[.,]\d+)?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|doce|media docena|"
                 r"una docena)\s+(?:de\s+)?(?!horas?\b|minutos?\b|dias?\b|de\b|las?\b|y\b|o\b|personas?\b|comensales\b|"
                 r"anos?\b|euros?\b|semanas?\b|meses\b|veces\b|km\b|kilometros\b)[a-z]{3,}", n):
        return True
    if re.search(r"\d+\s*(kg|kilo|kilos|g|gr|grs|gramos|ud|uds|unidades|filetes|piezas|"
                 r"docenas?|bandejas?|paquetes?|lonchas|chuletas|pechugas|muslos)\b", n):
        return True
    if re.search(r"\b(medio|media|un cuarto de|cuarto)\s+(kg|kilo)|\b1/2\b|\b(quiero|querria|"
                 r"quisiera|ponme|ponedme|preparame|preparadme|me preparas|me preparais|"
                 r"encargar|encargo|apartame|apartadme|guardame|guardadme)\b", n):
        return True
    return texto.count("\n") >= 2 and len(texto) > 25


def pedido_claro(n):
    """Cantidades con unidad de peso o piezas: casi seguro que es un pedido."""
    return re.search(r"\d+\s*(kg|kilo|kilos|g|gr|grs|gramos|ud|uds|unidades|filetes|piezas|docenas?|bandejas?|"
                     r"paquetes?|lonchas|chuletas|pechugas|muslos)\b|\b(medio|media|un cuarto de|cuarto)\s+(kg|kilo)", n)


def acuse_consulta(tel, salida, saludo="¡Hola!"):
    """Marca la consulta y le dice al cliente que la hemos recibido (sin repetirlo si ya se lo dijimos hace poco)."""
    marcar_consulta()
    hace_poco = (datetime.now() - timedelta(minutes=30)).isoformat(timespec="seconds")
    ya = q("""SELECT 1 FROM mensajes WHERE telefono=? AND quien='bot' AND creado>=?
              AND texto LIKE '%📩%' LIMIT 1""", (tel, hace_poco), uno=True)
    if not ya:
        cerrado = aviso_fuera_de_horario()
        if cerrado:
            salida.append(cerrado)
        salida.append(msg(texto_cfg("consulta_recibida", saludo=saludo), MENU))


LLAMAR_RE = re.compile(
    r"\b(llamame|llamadme|llameme|llamenme|llamarme|me llamas|me llamais|me llamais|me llaman|"
    r"me (puedes|podeis|puede|pueden|podrias|podriais|podrian) llamar|"
    r"que me llamen|que me llameis|que me llames|prefiero (una )?llamada|"
    r"(me|nos) (dais|das|dan|da) (un toque|una llamada))\b")


def marcar_llamada(tel, valor=None):
    """Apunta (o quita, con valor='') que el cliente quiere que le llamen."""
    valor = ahora() if valor is None else valor
    ex("""INSERT INTO conversaciones(telefono, llamar, actualizado) VALUES(?,?,?)
          ON CONFLICT(telefono) DO UPDATE SET llamar=excluded.llamar""", (tel, valor, ahora()))


def quiere_llamada(tel):
    r = q("SELECT llamar FROM conversaciones WHERE telefono=?", (tel,), uno=True)
    return bool(r and r["llamar"])


def tel_legible(tel):
    """34611000005 -> 611 000 005"""
    t = re.sub(r"\D", "", tel or "")
    pref = CFG.get("prefijo_pais", "34")
    if t.startswith(pref) and len(t) == len(pref) + 9:
        t = t[len(pref):]
    return " ".join([t[i:i + 3] for i in range(0, len(t), 3)]) if len(t) == 9 else t


def consulta_reciente(tel, minutos=30):
    desde = (datetime.now() - timedelta(minutes=minutos)).isoformat(timespec="seconds")
    return q("""SELECT 1 FROM mensajes WHERE telefono=? AND consulta=1 AND resuelto=0 AND creado>=?
                AND id != COALESCE(?, -1) LIMIT 1""", (tel, desde, MSG_ACTUAL["id"]), uno=True)


def solo_saluda(texto):
    """'Hola, soy Pepe' -> True (no hay nada más que el saludo y el nombre)."""
    n = norm(texto)
    tramos = [m.span() for m in NOMBRE_FRASE.finditer(n)] + [m.span() for m in re.finditer(FRASES_RELLENO[0], n)]
    resto = re.sub(r"[\s,.!¡?¿]+", " ", quitar_tramos(n, tramos)).strip()
    return len(resto) < 3 or bool(es_saludo(resto))


def es_si(n):
    return re.fullmatch(r"(si|sii+|vale|ok|okey|okay|correcto|perfecto|confirmo|confirmar|"
                        r"todo bien|esta bien|asi es|de acuerdo|genial|👍|👌|✅)[\s.!]*", n)


def es_no(n):
    return re.fullmatch(r"(no|cambiar|corregir|cambiar algo|esta mal|no es correcto)[\s.!]*", n)


def es_saludo(n):
    return re.fullmatch(r"(hola+|buenas|buenos dias|buenas tardes|buenas noches|hey|ey|"
                        r"hola buenas|hola buenos dias|hola buenas tardes)[\s.!,]*", n)


ANADIR = re.compile(r"^\s*(y\s+)?(anade|anadir|anademe|anadidme|tambien|ademas|"
                    r"se me (ha )?olvidado|se me olvido|me falto|me faltaba|pon(me)? tambien)\b")


# ---------------------------------------------------------------- textos del bot

def msg(texto, botones=None):
    return {"texto": texto, "botones": botones or []}


def franjas(d):
    """Horas de apertura de un día: [(inicio, fin), ...] o [] si está cerrado."""
    if d.isoformat() in CFG.get("fechas_cerrado", []) or DIAS_N[d.weekday()] in [norm(x) for x in CFG.get("dias_cerrado", [])]:
        return []
    horario = {norm(k): v for k, v in CFG.get("horario_atencion", {}).items()}
    texto = horario.get(DIAS_N[d.weekday()], "")
    base = datetime.combine(d, datetime.min.time())
    salida = []
    for h1, m1, h2, m2 in re.findall(r"(\d{1,2})[:.](\d{2})\s*-\s*(\d{1,2})[:.](\d{2})", texto):
        salida.append((base.replace(hour=int(h1), minute=int(m1)), base.replace(hour=int(h2), minute=int(m2))))
    return salida


def abierto_ahora(ahora_=None):
    ahora_ = ahora_ or datetime.now()
    if not CFG.get("horario_atencion"):
        return True                                   # sin horario configurado: no decimos nada
    return any(a <= ahora_ < b for a, b in franjas(ahora_.date()))


def proxima_apertura(ahora_=None):
    ahora_ = ahora_ or datetime.now()
    for extra in range(15):
        for a, _ in franjas(ahora_.date() + timedelta(days=extra)):
            if a > ahora_:
                return a
    return None


def cuando_contestamos(ahora_=None):
    ahora_ = ahora_ or datetime.now()
    a = proxima_apertura(ahora_)
    if not a:
        return "en cuanto volvamos a abrir"
    hora = f"{a.hour}:{a.minute:02d}"
    dias = (a.date() - ahora_.date()).days
    if dias == 0:
        return f"hoy a partir de las {hora}"
    if dias == 1:
        return f"mañana a partir de las {hora}"
    if dias < 7:
        return f"el {DIAS[a.weekday()]} a partir de las {hora}"
    return f"el {fecha_bonita(a.date().isoformat())} a partir de las {hora}"


def aviso_fuera_de_horario():
    """Mensaje extra si escriben con la tienda cerrada (o None si está abierta)."""
    if abierto_ahora():
        return None
    return msg(texto_cfg("fuera_de_horario", cuando=cuando_contestamos()))


def txt_horario():
    return f"🕘 *Nuestro horario:*\n{CFG['horario']}"


PLANTILLA = "Nombre: \nDía de recogida: \nPedido: "

PREGUNTA = {
    "nombre": "👤 ¿A nombre de quién hacemos el pedido?",
    "dia": "📅 ¿Qué día vas a pasar a recogerlo?",
    "pedido": "🥩 ¿Qué te preparamos? Escríbelo con cantidades, por ejemplo:\n1 kg de filetes de ternera\n6 chuletas de cordero",
}
NOMBRE_CAMPO = {"nombre": "el *nombre*", "dia": "el *día de recogida*", "pedido": "el *pedido*"}

MENU = [("PEDIDO", "Hacer un pedido"), ("HORARIO", "Ver horario"), ("HUMANO", "Hablar con nosotros")]
BOTONES_CONFIRMAR = [("CONFIRMAR", "✅ Confirmar"), ("CAMBIAR", "✏️ Cambiar algo")]
BOTONES_ANULAR = [("ANULAR_SI", "Sí, anularlo"), ("ANULAR_NO", "No, mantenerlo")]
BOTON_ESTADO = [("ESTADO", "📦 ¿Está listo?")]


def extra_dia(dia):
    """Devuelve solo lo que el cliente añadió al día (p. ej. 'por la tarde', 'a las 11')."""
    dia = dia or ""
    n = norm(dia)
    patron = (r"(?<!por la )(?<!a la )\b(el|para|este|esta|proximo|dia|del|hoy|pasado|(?<!la )manana|"
              + "|".join(DIAS_N + MESES_N) + r")\b|\bde\s+(?=" + "|".join(MESES_N) + r")"
              r"|(?<!las )(?<!sobre )\b\d{1,2}\s*[/\-.]\s*\d{1,2}([/\-.]\d{2,4})?|(?<![:.])\b\d{1,2}\b(?!\s*[:.h]|\s*horas)(?<!las \d)(?<!las \d\d)")
    resto = quitar_tramos(dia, [m.span() for m in re.finditer(patron, n)])
    resto = re.sub(r"\s+", " ", resto).strip(" ,.;:")
    return resto if len(resto) > 2 else ""


def linea_recogida(fecha, dia):
    f = fecha_bonita(fecha)
    if not f:
        return dia or ""
    extra = extra_dia(dia)
    return f"{f} ({extra})" if extra else f


def resumen(b):
    linea_dia = linea_recogida(b.get("fecha"), b.get("dia", ""))
    return (f"📋 *Resumen de tu pedido*\n\n"
            f"👤 *Nombre:* {b.get('nombre', '')}\n"
            f"📅 *Recogida:* {linea_dia}\n"
            f"🥩 *Pedido:*\n{b.get('pedido', '')}\n\n"
            f"¿Está todo bien?")


# ---------------------------------------------------------------- cerebro del bot

LOCK = threading.Lock()


def responder(tel, texto, perfil="", tipo="text"):
    """Recibe un mensaje de un cliente y devuelve la lista de respuestas."""
    with LOCK:
        texto = (texto or "").strip()
        visible = texto
        if texto.startswith("#"):
            visible = "[Botón] " + dict(MENU + BOTONES_CONFIRMAR + BOTONES_ANULAR + BOTON_ESTADO).get(texto[1:], texto[1:])
        elif tipo == "audio":
            visible = "🎤 [Ha enviado un audio]"
        elif tipo not in ("text", "interactive", "button"):
            visible = f"📎 [Ha enviado: {tipo}]"
        MSG_ACTUAL["id"] = registrar(tel, "cliente", visible, perfil)
        try:
            salida = _responder(tel, texto, perfil, tipo)
        except Exception:
            traceback.print_exc()
            salida = [msg("Perdona, he tenido un problema. Escríbenos de nuevo en un momento, por favor.")]
        MSG_ACTUAL["id"] = None
        try:
            for p in pedidos_activos(tel):
                if p["estado"] == "preparado" and not p["avisado"]:
                    salida.append(msg(texto_listo(p)))
                    ex("UPDATE pedidos SET avisado=? WHERE id=?", (ahora(), p["id"]))
        except Exception:
            traceback.print_exc()
        if salida and texto_cfg("privacidad").strip():
            fila = q("SELECT privacidad FROM conversaciones WHERE telefono=?", (tel,), uno=True)
            if not (fila and fila["privacidad"]):
                salida.insert(0, msg(texto_cfg("privacidad")))      # solo la primera vez que nos escribe
                ex("""INSERT INTO conversaciones(telefono, privacidad, actualizado) VALUES(?,?,?)
                      ON CONFLICT(telefono) DO UPDATE SET privacidad=excluded.privacidad""", (tel, ahora(), ahora()))
        for m in salida:
            registrar(tel, "bot", m["texto"])
        return salida


def _responder(tel, texto, perfil, tipo):
    c = cargar_conv(tel)
    b = c["borrador"]

    # Si el cliente pidió hablar con una persona (o le has contestado tú), el bot se calla un rato.
    if c["pausa_hasta"] and c["pausa_hasta"] > ahora():
        if (texto or "").startswith("#") and texto[1:] in ("PEDIDO", "HORARIO", "CONFIRMAR", "CAMBIAR", "ESTADO"):
            c["pausa_hasta"] = ""                # pulsó un botón: el bot vuelve a atenderle
        else:
            marcar_consulta()
            if LLAMAR_RE.search(norm(texto or "")):
                marcar_llamada(tel)
            return []
    if c["estado"] == "humano":
        c["estado"] = "libre"

    # Un pedido a medias de hace más de 2 días se olvida.
    if c["estado"] != "libre" and c["actualizado"] < (datetime.now() - timedelta(days=2)).isoformat():
        c.update(estado="libre", borrador={}, esperando="")
        b = c["borrador"]

    if tipo not in ("text", "interactive", "button"):
        marcar_consulta()           # audios, fotos...: que los vea la tienda
    if tipo == "audio":
        return [msg("🎤 Perdona, de momento no puedo escuchar audios. ¿Me lo escribes? Así no se nos escapa nada.")]
    if tipo not in ("text", "interactive", "button"):
        return [msg("He recibido tu mensaje, pero solo entiendo texto 🙏. Si es un pedido, escríbelo por favor.")]
    if not texto:
        return []

    n = norm(texto)
    corto = n.strip(" .!¡?¿,")
    boton = texto[1:] if texto.startswith("#") else ""
    salida = []

    def fin():
        guardar_conv(c)
        return salida

    # --- Hablar con una persona
    if boton == "HUMANO" or re.search(r"\bhablar con\b|\buna persona\b|\bpersona real\b", n):
        c.update(estado="libre", borrador={}, esperando="")
        marcar_consulta()
        horas = CFG.get("horas_pausa_hablar_con_persona", 0)
        if horas:
            c["estado"] = "humano"
            c["pausa_hasta"] = (datetime.now() + timedelta(hours=horas)).isoformat(timespec="seconds")
        salida.append(msg(texto_cfg("hablar_con_nosotros")))
        cerrado = aviso_fuera_de_horario()
        if cerrado:
            salida.append(cerrado)
        return fin()

    # --- Petición de borrar sus datos (la tienda lo hace desde "Mensajes")
    if re.search(r"\b(borra[rd]?|elimina[rd]?|suprimi[rd]?|quita[rd]?)\b.{0,15}\b(mis|todos mis|los)\s+datos\b", n):
        marcar_consulta()
        salida.append(msg(texto_cfg("borrar_datos_recibido")))
        return fin()

    # --- "¿Me podéis llamar?": se marca con 📞 en Mensajes
    if LLAMAR_RE.search(n):
        marcar_consulta()
        marcar_llamada(tel)
        salida.append(msg(texto_cfg("llamada_pedida")))
        cerrado = aviso_fuera_de_horario()
        if cerrado:
            salida.append(cerrado)
        return fin()

    # --- "¿Está listo?" / "¿Cuánto es?": contestamos con el estado y el importe (gratis: ha escrito él)
    if boton == "ESTADO" or (c["estado"] == "libre" and ESTADO_RE.search(n)):
        activos = pedidos_activos(tel)
        if not activos:
            salida.append(msg(texto_cfg("sin_pedidos")))
            return fin()
        for p in activos[:3]:
            if p["estado"] == "preparado":
                salida.append(msg(texto_listo(p)))
                ex("UPDATE pedidos SET avisado=? WHERE id=?", (ahora(), p["id"]))
            else:
                salida.append(msg(texto_cfg("pedido_en_curso", numero=p["id"],
                                            fecha=linea_recogida(p["fecha"], p["dia_texto"]))))
        return fin()

    # --- Anular o cambiar un pedido ya hecho
    r = gestionar_anular_cambiar(c, tel, texto, n, corto, boton, salida)
    if r is not None:
        return fin()

    # --- Cancelar un pedido a medias
    if c["estado"] != "libre" and (boton == "CANCELAR" or re.fullmatch(r"(cancelar|cancela|anular|anula|olvidalo|dejalo|da igual)", corto)):
        c.update(estado="libre", borrador={}, esperando="")
        salida.append(msg("De acuerdo, he anulado el pedido. Si quieres hacer otro, escríbeme cuando quieras."))
        return fin()

    etiquetas = sacar_etiquetas(texto)
    pedido_en_texto = parece_pedido(n, texto)

    # --- Horario
    if boton == "HORARIO" or pregunta_horario(n):
        salida.append(msg(txt_horario()))
        if not etiquetas and not pedido_en_texto:
            if c["estado"] == "pedido" and c["esperando"]:
                salida.append(msg(PREGUNTA[c["esperando"]]))
            elif c["estado"] == "confirmar":
                salida.append(msg(resumen(b), [("CONFIRMAR", "✅ Confirmar"), ("CAMBIAR", "✏️ Cambiar algo")]))
            return fin()

    # --- Empezar un pedido con el botón o diciendo "quiero hacer un pedido"
    if boton == "PEDIDO" or re.fullmatch(r"(hola,? )?(quiero |queria |quisiera )?(hacer|haceros|realizar) (un )?(pedido|encargo)|pedido|encargo|quiero encargar( algo)?", corto):
        c.update(estado="pedido", borrador={}, esperando="nombre")
        b = c["borrador"]
        if c["ultimo_nombre"]:
            b["nombre"] = c["ultimo_nombre"]
            c["esperando"] = "dia"
        salida.append(msg("📝 ¡Perfecto! Para preparar tu pedido necesitamos 3 datos: *nombre*, *día de recogida* y *pedido*.\n\nCopia el mensaje de abajo, rellénalo y envíanoslo:"))
        salida.append(msg(PLANTILLA))
        return fin()

    # --- Estamos esperando que confirme el resumen
    if c["estado"] == "confirmar":
        if boton == "CONFIRMAR" or (not etiquetas and es_si(corto)):
            return guardar_pedido(c, salida)
        if boton == "CAMBIAR" or (not etiquetas and es_no(corto)):
            c["esperando"] = "cambio"
            salida.append(msg("✏️ Dime qué cambio. Por ejemplo:\n*Día:* viernes\n*Nombre:* Ana López\n*Pedido:* 2 kg de pollo\n\nO escribe lo que quieras añadir al pedido."))
            return fin()
        if etiquetas:
            b.update(limpiar_etiquetas(etiquetas))
        else:
            f = parse_fecha(texto)
            if f and len(texto) < 40 and not pedido_en_texto:
                b["dia"] = texto
            else:
                extra = re.sub(r"^\s*(y\s+)?(tambien|ademas|anade|anadir|anademe)\s*:?\s*", "", n)
                extra = texto[len(texto) - len(extra):].strip() if extra != n else texto
                b["pedido"] = (b.get("pedido", "") + "\n" + extra).strip()
        return revisar_borrador(c, salida)

    # --- Mensaje con etiquetas (Nombre: / Día: / Pedido:)
    if etiquetas:
        if c["estado"] == "libre":
            c["estado"], c["borrador"] = "pedido", {}
            b = c["borrador"]
        b["mensaje"] = (b.get("mensaje", "") + "\n" + texto).strip()
        b.update(limpiar_etiquetas(etiquetas))
        return revisar_borrador(c, salida)

    # --- Estamos rellenando un pedido y falta un dato concreto
    if c["estado"] == "pedido" and c["esperando"]:
        if es_saludo(corto) or es_si(corto) or re.fullmatch(r"(gracias|ok|vale)", corto):
            salida.append(msg(PREGUNTA[c["esperando"]]))
            return fin()
        campo = c["esperando"]
        f = parse_fecha(texto)
        parece_nombre = (re.fullmatch(r"[a-zn ]{2,40}", corto) and len(corto.split()) <= 4
                         and not f and not pedido_en_texto)
        if campo != "pedido" and pedido_en_texto:
            completar_desde_texto_libre(b, texto)
        elif campo == "nombre" and f and not b.get("dia") and len(texto) < 40:
            b["dia"] = texto          # contestó el día cuando le pedíamos el nombre
        elif campo == "dia" and not f and parece_nombre and not b.get("nombre"):
            b["nombre"] = texto       # contestó el nombre cuando le pedíamos el día
        elif campo == "pedido":
            b["mensaje"] = (b.get("mensaje", "") + "\n" + texto).strip()
            b["pedido"] = (b.get("pedido", "") + "\n" + extraer_pedido(texto)).strip()
        elif campo == "nombre":
            b["nombre"] = sacar_nombre(texto) or poner_nombre_bonito(re.sub(r"^(soy|me llamo)\s+", "", texto.strip(), flags=re.I))[:60]
        else:
            b[campo] = sacar_dia(texto) or texto[:300]
        return revisar_borrador(c, salida)

    # --- Añadir algo a un pedido que ya hizo hoy
    if c["estado"] == "libre" and ANADIR.search(n):
        activos = [p for p in pedidos_activos(tel) if p["estado"] in ("pendiente", "confirmado")]
        ultimo = max(activos, key=lambda p: p["id"]) if activos else None
        if ultimo:
            if ultimo["estado"] == "confirmado":
                marcar_consulta()           # ya se está preparando: que la tienda lo vea
            añadido = texto[ANADIR.search(n).end():].strip(" :,.") or texto
            nuevo = (ultimo["pedido"] + "\n+ " + añadido).strip()
            ex("UPDATE pedidos SET pedido=?, notas=TRIM(notas || ' (añadido por WhatsApp)'), modificado=? WHERE id=?",
               (nuevo, ahora(), ultimo["id"]))
            salida.append(msg(f"✅ Añadido a tu pedido Nº {ultimo['id']}:\n\n{nuevo}"))
            return fin()

    # --- Sigue contando su consulta ("sería para 8 personas"): no lo tomamos por un pedido
    if c["estado"] == "libre" and consulta_reciente(tel) and not pedido_claro(n) and not etiquetas:
        acuse_consulta(tel, salida)
        return fin()

    # --- Mensaje suelto que parece un pedido
    if c["estado"] == "libre" and pedido_en_texto:
        c["estado"], c["borrador"] = "pedido", {}
        b = c["borrador"]
        completar_desde_texto_libre(b, texto)
        return revisar_borrador(c, salida)

    # --- Saludos, gracias y demás
    if c["estado"] == "libre":
        if re.search(r"\bgracias\b", n) and len(n) < 40:
            salida.append(msg("¡Gracias a ti! 😊"))
        elif re.fullmatch(r"(ok|vale|perfecto|genial|👍|👌|de acuerdo|hasta luego|adios|un saludo)", corto):
            pass
        else:
            nombre = CFG.get("negocio", "la carnicería")
            cliente = sacar_nombre(texto)
            if cliente and not c["ultimo_nombre"]:
                c["ultimo_nombre"] = cliente       # "Hola, soy Pepe": nos quedamos con el nombre
            saludo = f"¡Hola {cliente.split()[0]}!" if cliente else "¡Hola!"
            solo_saludo = es_saludo(corto) or solo_saluda(texto)
            if solo_saludo:
                salida.append(msg(f"👋 {saludo} Soy el asistente de {nombre}. ¿En qué te ayudo?", MENU))
            else:
                # Una consulta: la ve la tienda en "Mensajes"
                acuse_consulta(tel, salida, saludo)
        return fin()

    salida.append(msg(PREGUNTA.get(c["esperando"], "¿En qué te ayudo?"), [] if c["esperando"] else MENU))
    return fin()


# --- Piezas para entender mensajes escritos "a su manera"

MESES_RE = "|".join(MESES_N)
DIA_PALABRA = (r"(?:hoy|pasado\s+manana|(?<!la )manana|finde|fin de semana|" + "|".join(DIAS_N)
               + r"|(?:el\s+)?dia\s+\d{1,2}(?:\s+de\s+(?:" + MESES_RE + r"))?|\d{1,2}\s+de\s+(?:" + MESES_RE + r")"
               + r"|\d{1,2}\s*/\s*\d{1,2}(?:\s*/\s*\d{2,4})?(?!\s*(?:kg|kilo|k\b)))")
FRANJA = (r"(?:\s+(?:por\s+la\s+(?:manana|tarde|noche)|a\s+primera\s+hora|a\s+ultima\s+hora|"
          r"(?:a|al)\s+mediodia|(?:a|sobre|hacia|para|antes\s+de|despues\s+de)\s+las?\s+\d{1,2}(?:[:.]\d{2})?"
          r"(?:\s*(?:h|horas))?(?:\s+de\s+la\s+(?:manana|tarde))?))*")
DIA_FRASE = re.compile(r"\b(?:para\s+(?:el\s+|este\s+|el\s+proximo\s+|la\s+)?)?" + DIA_PALABRA + r"\b" + FRANJA)

PARADA_NOMBRE = r"(?=\s+(?:y|e|quiero|queria|quisiera|para|que|pedido|os|te|me|necesito|ponme|soy)\b|\s*[,.;:!?\n]|\s*$)"
NOMBRE_FRASE = re.compile(r"\b(?:soy|me llamo|mi nombre es|de parte de|a nombre de)\s+((?!de\b|el\b|la\b|yo\b|un\b|una\b)"
                          r"[a-z]+(?:\s+[a-z]+){0,4}?)" + PARADA_NOMBRE)

FRASES_RELLENO = [
    r"^\s*(?:hola|buenas|buenos dias|buenas tardes|buenas noches|hey)(?:\s+buenas)?[\s,!.]*",
    r"\b(?:y\s+)?(?:quiero|queria|quisiera|me gustaria|voy a|vengo a|os escribo para)\s+(?:hacer(?:os)?|encargar(?:os)?|realizar|dejar(?:os)?)\s+(?:un\s+|el\s+)?(?:pedido|encargo)\b",
    r"\b(?:y\s+)?(?:quiero|querria|quisiera|queria|ponme|ponedme|preparame|preparadme|me preparas|me preparais|"
    r"me pones|me poneis|necesito|me podeis preparar|me puedes preparar|podrias prepararme|apartame|apartadme|"
    r"guardame|guardadme|seria|me apuntas|me apuntais|apuntame|apuntadme|me guardas|me guardais|me apartas|"
    r"me apartais|me haces|me haceis|hazme|me dejas preparado|me dejais preparado)\b\s*:?",
    r"\b(?:encargar(?:os)?|pedir(?:os)?|reservar(?:os)?)\b",
    r"^\s*(?:(?:vale|ok|pues|entonces|bueno|perfecto|genial|de acuerdo)[\s,.!]*)+",
    r"[,\s]*\bmejor\s+(?=(?:para\s+)?(?:el\s+|este\s+)?(?:" + "|".join(DIAS_N) + r"|manana|hoy|pasado|dia\s+\d))",
    r"\bpor favor\b", r"[,.!\s]*(?:muchas\s+)?gracias\b.*$", r"[,.!\s]*un saludo\b.*$", r"\bel pedido es\b\s*:?",
]


def quitar_tramos(texto, tramos):
    """Quita del texto los trozos (inicio, fin) indicados y arregla espacios."""
    juntos = []
    for ini, fin in sorted(t for t in tramos if t[1] > t[0]):
        if juntos and ini <= juntos[-1][1]:
            juntos[-1][1] = max(juntos[-1][1], fin)      # tramos que se solapan se unen
        else:
            juntos.append([ini, fin])
    for ini, fin in reversed(juntos):
        texto = texto[:ini] + " " + texto[fin:]
    return texto


def poner_nombre_bonito(nombre):
    pequenas = {"de", "del", "el", "la", "las", "los", "y", "e"}
    palabras = nombre.split()
    return " ".join(p if (i and p.lower() in pequenas) else p[:1].upper() + p[1:].lower()
                    for i, p in enumerate(palabras))


def sacar_nombre(texto):
    """'soy Charo de Cuenca y quiero...' -> 'Charo de Cuenca'."""
    m = NOMBRE_FRASE.search(norm(texto))
    return poner_nombre_bonito(texto[m.start(1):m.end(1)]) if m else ""


def sacar_dia(texto):
    """'...para mañana por la mañana quiero...' -> 'para mañana por la mañana'."""
    for m in DIA_FRASE.finditer(norm(texto)):
        if parse_fecha(m.group(0)):
            return texto[m.start():m.end()].strip()
    return ""


def extraer_pedido(texto):
    """Deja solo los artículos: quita saludos, nombre, día, 'quiero hacer un pedido', 'gracias'..."""
    lineas = []
    for linea in (texto or "").splitlines():
        n = norm(linea)
        tramos = [m.span() for m in NOMBRE_FRASE.finditer(n)]
        tramos += [m.span() for m in DIA_FRASE.finditer(n) if parse_fecha(m.group(0))]
        for patron in FRASES_RELLENO:
            tramos += [m.span() for m in re.finditer(patron, n)]
        limpia = re.sub(r"\s+", " ", quitar_tramos(linea, tramos)).strip()
        limpia = re.sub(r"^(?:(?:y|e|que|de|para|:|,|-)\s*)+", "", limpia, flags=re.I).strip(" ,.;:-")
        if limpia:
            lineas.extend(lineas_pedido(limpia))
    return "\n".join(lineas) if lineas else (texto or "").strip()


def limpiar_etiquetas(etiquetas):
    e = {k: v for k, v in etiquetas.items() if v}
    if e.get("pedido"):
        e["pedido"] = extraer_pedido(e["pedido"])
    if e.get("nombre"):
        e["nombre"] = poner_nombre_bonito(e["nombre"])[:60]
    return e


DIAS_RE = "|".join(DIAS_N)
ESTADO_RE = re.compile(
    r"\b(ya\s+)?esta(ra)?\s+(ya\s+)?(listo|lista|preparado|preparada|hecho)\b"
    r"|\bcuanto\s+(es|sera|seria|te debo|le debo|os debo|va a ser|sale todo|es todo|cuesta el pedido|cuesta mi pedido|"
    r"vale el pedido|vale mi pedido|es el pedido|es mi pedido|sale el pedido|sale mi pedido)\b"
    r"|\bimporte\b|\bpuedo\s+(pasar|ir|venir)\s+(ya|a recoger|a por)|\bpaso ya\b"
    r"|\b(como|que tal)\s+va\s+(mi |el )?pedido")


def importe_bonito(texto):
    """'23,5' / '23.50 €' -> '23,50'. Devuelve '' si está vacío y None si no es un número."""
    t = re.sub(r"[^\d,.]", "", texto or "")
    if not t:
        return None if (texto or "").strip() else ""
    if "," in t and "." in t:
        t = t.replace(".", "")
    try:
        return f"{float(t.replace(',', '.')):.2f}".replace(".", ",")
    except ValueError:
        return None


def texto_listo(p):
    nombre = (p["nombre"] or "").split()[0] if p["nombre"] else ""
    datos = {"nombre": nombre, "numero": p["id"], "fecha": linea_recogida(p["fecha"], p["dia_texto"]) or "el día acordado",
             "importe": p["importe"] or ""}
    return texto_cfg("pedido_listo" if p["importe"] else "pedido_listo_sin_importe", **datos)


def avisar_listo(p):
    """Avisa de que el pedido está listo. (True, "") / (False, "FUERA_24H") / (False, "motivo")."""
    tel = tel_completo(p["telefono"])
    if not tel:
        return False, "SIN_TELEFONO"
    texto = texto_listo(p)
    if dentro_24h(tel):
        if whatsapp_conectado():
            ok, motivo = enviar_whatsapp(tel, msg(texto))
            if not ok:
                return False, motivo
        else:
            ex("INSERT INTO sim_salida(telefono, texto) VALUES(?,?)", (tel, texto))
        registrar(tel, "bot", texto)
        return True, ""
    pl = CFG.get("whatsapp", {}).get("plantilla_listo", {})
    if whatsapp_conectado() and CFG.get("whatsapp", {}).get("usar_plantilla_si_pasan_24h") and pl.get("nombre"):
        nombre = (p["nombre"] or "").split()[0] if p["nombre"] else "cliente"
        ok, motivo = llamar_api({"to": tel, "type": "template", "template": {
            "name": pl["nombre"], "language": {"code": pl.get("idioma", "es")},
            "components": [{"type": "body", "parameters": [
                {"type": "text", "text": nombre}, {"type": "text", "text": str(p["id"])},
                {"type": "text", "text": linea_recogida(p["fecha"], p["dia_texto"]) or "el día acordado"},
                {"type": "text", "text": p["importe"] or "-"}]}]}})
        if ok:
            registrar(tel, "bot", texto + "  (enviado con plantilla)")
        return ok, motivo
    return False, "FUERA_24H"


def marcar_listo(pid, importe_txt):
    """Botón '✔ Listo' del panel. Devuelve el texto para enseñar en el panel."""
    p = q("SELECT * FROM pedidos WHERE id=?", (pid,), uno=True)
    if not p:
        return "⚠️ No encuentro ese pedido."
    imp = importe_bonito(importe_txt)
    if imp is None:
        return f"⚠️ El importe «{importe_txt}» no es válido. Escríbelo así: 23,45"
    nuevo_importe = imp or p["importe"] or ""
    if p["estado"] == "preparado" and p["avisado"] and nuevo_importe == (p["importe"] or ""):
        return f"✅ Pedido Nº {pid} ya estaba listo y el cliente ya está avisado."
    ex("UPDATE pedidos SET estado='preparado', importe=?, avisado='', modificado=? WHERE id=?", (nuevo_importe, ahora(), pid))
    p = q("SELECT * FROM pedidos WHERE id=?", (pid,), uno=True)
    ok, motivo = avisar_listo(p)
    if ok:
        ex("UPDATE pedidos SET avisado=? WHERE id=?", (ahora(), pid))
        return f"✅ Pedido Nº {pid} listo. Se ha avisado al cliente por WhatsApp."
    if motivo == "FUERA_24H":
        return (f"✅ Pedido Nº {pid} listo. El cliente no ha escrito en las últimas 24 h, así que no se le avisa (sería de pago): "
                f"cuando pregunte «¿está listo?» o vuelva a escribir, el bot le dirá que está listo y el importe.")
    if motivo == "SIN_TELEFONO":
        return f"✅ Pedido Nº {pid} listo. No tiene teléfono: avísale tú si hace falta."
    return f"✅ Pedido Nº {pid} listo, pero ⚠️ no se ha podido avisar al cliente: {motivo}"
ANULAR_RE = re.compile(
    r"\b(anula|anular|anulame|anuladme|anulalo|anuladlo|cancela|cancelar|cancelame|cancelalo|cancelad|canceladlo|"
    r"borralo|borradlo)\b.{0,25}\b(pedido|encargo)\b"
    r"|\b(borra|borrar|elimina|eliminar)\s+(el |mi |mis |los |todo el )?(pedidos?|encargos?)\b"
    r"|\b(anulalo|anuladlo|cancelalo|canceladlo)\b"
    r"|\bya no (lo |la |los |las )?(quiero|necesito)\b|\bno (voy a|puedo) (ir|pasar) a recoger")
CAMBIAR_RE = re.compile(
    r"\b(cambia|cambiar|cambiame|cambiadme|modifica|modificar|pasa|pasar|mueve|mover|retrasa|retrasar|adelanta|"
    r"quita|quitar|quitame|quitadme|borra|borrar|elimina|eliminar|"
    r"adelantar)\b.{0,25}\b(pedido|encargo|dia|fecha|recogida)\b"
    r"|\b(cambialo|cambiadlo|pasalo|pasadlo|retrasalo|retrasadlo|adelantalo|adelantadlo|muevelo|movedlo)\b"
    r"|\bmejor (para )?(el |este |el proximo )?(" + DIAS_RE + r"|manana|pasado manana|hoy|dia \d)")


def pedidos_activos(tel):
    hoy = date.today().isoformat()
    return [p for p in q("""SELECT * FROM pedidos WHERE estado IN ('pendiente','confirmado','preparado')
                            AND (fecha='' OR fecha IS NULL OR fecha>=?) ORDER BY fecha, id""", (hoy,))
            if tel_completo(p["telefono"]) == tel]


def describir(p):
    articulos = ", ".join(lineas_pedido(p["pedido"]))
    return f"Nº {p['id']} ({linea_recogida(p['fecha'], p['dia_texto'])}: {articulos[:80]})"


def anotar(pid, nota):
    p = q("SELECT notas FROM pedidos WHERE id=?", (pid,), uno=True)
    nuevas = ((p["notas"] if p else "") or "") + "\n⚠ " + nota + f" ({datetime.now():%d/%m %H:%M})"
    ex("UPDATE pedidos SET notas=?, modificado=? WHERE id=?", (nuevas.strip(), ahora(), pid))


def gestionar_anular_cambiar(c, tel, texto, n, corto, boton, salida):
    """Devuelve True si el mensaje era para anular/cambiar un pedido (y ya está contestado)."""
    b = c["borrador"]
    # Paso 2: elegir cuál, si tenía varios
    if c["estado"] in ("elegir_anular", "elegir_cambiar"):
        m = re.search(r"\d+", n)
        pid = int(m.group(0)) if m else 0
        if pid in b.get("candidatos", []):
            accion, original = c["estado"].split("_")[1], b.get("texto", "")
            c.update(estado="libre", borrador={})
            p = q("SELECT * FROM pedidos WHERE id=?", (pid,), uno=True)
            return pedir_anular(c, p, salida) if accion == "anular" else cambiar_pedido(c, p, original, salida)
        c.update(estado="libre", borrador={})
        if es_no(corto) or re.fullmatch(r"(nada|ninguno|dejalo|da igual)", corto):
            salida.append(msg("De acuerdo, no cambio nada."))
            return True
        return None                       # no ha elegido: seguimos como un mensaje normal
    # Paso 3: confirmar que lo anula
    if c["estado"] == "confirmar_anular":
        pid = b.get("pedido_id")
        c.update(estado="libre", borrador={})
        if boton == "ANULAR_SI" or (not boton and es_si(corto)):
            p = q("SELECT * FROM pedidos WHERE id=?", (pid,), uno=True)
            marcar_consulta()
            if p and p["estado"] == "preparado":
                anotar(pid, "El cliente quiere ANULARLO, pero ya estaba preparado")
                salida.append(msg(f"Tu pedido Nº {pid} ya está preparado, así que se lo pasamos a la tienda y te contestan en cuanto puedan."))
            elif p:
                ex("UPDATE pedidos SET estado='anulado', modificado=? WHERE id=?", (ahora(), pid))
                anotar(pid, "Anulado por el cliente por WhatsApp")
                salida.append(msg(f"✅ Pedido Nº {pid} anulado. Si quieres hacer otro, escríbenos cuando quieras."))
            return True
        if boton == "ANULAR_NO" or es_no(corto):
            salida.append(msg("De acuerdo, mantenemos tu pedido. 👍"))
            return True
        return None
    if c["estado"] != "libre":
        return None
    # Paso 1: ¿quiere anular o cambiar?
    anular, cambiar = bool(ANULAR_RE.search(n)), bool(CAMBIAR_RE.search(n))
    if cambiar and not anular and pedido_claro(n) and not re.search(r"\b(pedido|encargo)\b", n):
        cambiar = False                     # "2 kg de chuletas, mejor para el sábado": es un pedido nuevo
    if not (anular or cambiar):
        return None
    activos = pedidos_activos(tel)
    if not activos:
        marcar_consulta()
        salida.append(msg("No encuentro ningún pedido pendiente con este número. Se lo pasamos a la tienda y te contestan en cuanto puedan."))
        return True
    m = re.search(r"\b(?:n[ºo°]?\.?|numero|pedido)\s*(\d{1,6})\b", n)
    elegido = [p for p in activos if m and p["id"] == int(m.group(1))]
    if len(activos) == 1 or elegido:
        p = (elegido or activos)[0]
        return pedir_anular(c, p, salida) if anular else cambiar_pedido(c, p, texto, salida)
    c["estado"] = "elegir_anular" if anular else "elegir_cambiar"
    c["borrador"] = {"candidatos": [p["id"] for p in activos], "texto": texto}
    lista = "\n".join("• " + describir(p) for p in activos)
    salida.append(msg(f"Tienes varios pedidos pendientes:\n{lista}\n\n¿Cuál quieres {'anular' if anular else 'cambiar'}? Escribe su número."))
    return True


def pedir_anular(c, p, salida):
    c["estado"], c["borrador"] = "confirmar_anular", {"pedido_id": p["id"]}
    salida.append(msg(f"¿Seguro que quieres anular tu pedido {describir(p)}?", BOTONES_ANULAR))
    return True


def cambiar_pedido(c, p, texto, salida):
    """Cambio de día: se hace solo. Otros cambios: se apuntan en el pedido y se avisa a la tienda."""
    marcar_consulta()                                   # la tienda se entera de cualquier cambio
    dia = sacar_dia(texto)
    f = parse_fecha(dia) if dia else None
    if f:
        cerrado = DIAS_N[f.weekday()] in [norm(d) for d in CFG.get("dias_cerrado", [])] \
            or f.isoformat() in CFG.get("fechas_cerrado", [])
        if f < date.today():
            salida.append(msg("⚠️ Esa fecha ya ha pasado. ¿Para qué día lo quieres?"))
            return True
        if cerrado:
            salida.append(msg(f"⚠️ El {fecha_bonita(f.isoformat())} estamos cerrados.\n\n{txt_horario()}"))
            return True
        antes = linea_recogida(p["fecha"], p["dia_texto"])
        ex("UPDATE pedidos SET fecha=?, dia_texto=?, modificado=? WHERE id=?", (f.isoformat(), dia, ahora(), p["id"]))
        anotar(p["id"], f"Día cambiado por el cliente (antes: {antes})")
        extra = "" if p["estado"] == "pendiente" else "\n\nComo ya lo estábamos preparando, se lo decimos a la tienda."
        salida.append(msg(f"✅ Hecho: tu pedido Nº {p['id']} ahora es para el {linea_recogida(f.isoformat(), dia)}.{extra}"))
        return True
    anotar(p["id"], f"El cliente pide un cambio: «{texto[:200]}»")
    salida.append(msg(f"📝 Hemos apuntado el cambio en tu pedido Nº {p['id']}. La tienda lo revisará y te contestará si hace falta."))
    return True


def completar_desde_texto_libre(b, texto):
    """Cuando escriben el pedido sin etiquetas: separa artículos, día y nombre."""
    b["mensaje"] = (b.get("mensaje", "") + "\n" + texto).strip()
    articulos = extraer_pedido(texto)
    b["pedido"] = (b.get("pedido", "") + "\n" + articulos).strip()
    if not b.get("dia"):
        b["dia"] = sacar_dia(texto)
    if not b.get("nombre"):
        b["nombre"] = sacar_nombre(texto)


def revisar_borrador(c, salida):
    """Mira qué falta del pedido y pregunta, o enseña el resumen para confirmar."""
    b = c["borrador"]
    if not b.get("nombre") and c["ultimo_nombre"]:
        b["nombre"] = c["ultimo_nombre"]

    ya_pregunta = False
    if b.get("dia"):
        f = parse_fecha(b["dia"])
        b["fecha"] = f.isoformat() if f else ""
        if not f and not b.get("_dia_dudoso"):
            # No entendemos la fecha: lo pedimos otra vez (a la segunda se acepta tal cual).
            salida.append(msg("🤔 No he entendido qué día lo recoges. Escríbelo así, por ejemplo: *sábado*, *mañana* o *28/11*."))
            b["dia"], b["_dia_dudoso"], b["_avisado"] = "", True, True
            ya_pregunta = True
        elif f:
            cerrados = [norm(d) for d in CFG.get("dias_cerrado", [])]
            if DIAS_N[f.weekday()] in cerrados:
                salida.append(msg(f"⚠️ El {DIAS[f.weekday()]} estamos cerrados.\n\n{txt_horario()}"))
                b["dia"], b["fecha"] = "", ""
            elif f.isoformat() in CFG.get("fechas_cerrado", []):
                salida.append(msg(f"⚠️ El {fecha_bonita(f.isoformat())} estamos cerrados (festivo). ¿Te viene bien otro día?"))
                b["dia"], b["fecha"] = "", ""
            elif f < date.today():
                salida.append(msg("⚠️ Esa fecha ya ha pasado."))
                b["dia"], b["fecha"] = "", ""

    faltan = [k for k in ("nombre", "dia", "pedido") if not b.get(k)]
    if faltan:
        c["estado"], c["esperando"] = "pedido", faltan[0]
        if len(faltan) > 1 or not b.get("_avisado"):
            lista = ", ".join(NOMBRE_CAMPO[k] for k in faltan[:-1])
            lista = (lista + " y " if lista else "") + NOMBRE_CAMPO[faltan[-1]]
            salida.append(msg(f"¡Gracias! Para preparar el pedido me falta {lista}."))
            b["_avisado"] = True
        if not (ya_pregunta and faltan[0] == "dia"):
            salida.append(msg(PREGUNTA[faltan[0]]))
    else:
        c["estado"], c["esperando"] = "confirmar", ""
        salida.append(msg(resumen(b), [("CONFIRMAR", "✅ Confirmar"), ("CAMBIAR", "✏️ Cambiar algo")]))
    guardar_conv(c)
    return salida


def guardar_pedido(c, salida):
    b = c["borrador"]
    pid = ex("""INSERT INTO pedidos(telefono,nombre,fecha,dia_texto,pedido,mensaje,estado,origen,creado,modificado)
                VALUES(?,?,?,?,?,?,'pendiente','whatsapp',?,?)""",
             (c["telefono"], b.get("nombre", ""), b.get("fecha", ""), b.get("dia", ""),
              b.get("pedido", ""), b.get("mensaje", ""), ahora(), ahora()))
    cuando = fecha_bonita(b.get("fecha")) or b.get("dia", "")
    nombre = b.get("nombre", "").split()[0] if b.get("nombre") else ""
    salida.append(msg(texto_cfg("pedido_recibido", numero=pid, fecha=cuando, nombre=nombre), BOTON_ESTADO))
    c.update(estado="libre", borrador={}, esperando="", ultimo_nombre=b.get("nombre", c["ultimo_nombre"]))
    guardar_conv(c)
    return salida


# ---------------------------------------------------------------- WhatsApp (API de Meta)

def whatsapp_conectado():
    wa = CFG.get("whatsapp", {})
    return bool(wa.get("token") and wa.get("phone_number_id"))


ESTADO = {"error_whatsapp": "", "error_hora": "", "conexion": "", "conexion_hora": "", "comprobado": ""}


def explicar_error(codigo_http, detalle):
    """Traduce los errores de Meta a algo entendible."""
    try:
        err = json.loads(detalle).get("error", {})
    except ValueError:
        err = {}
    cod, msg_meta = err.get("code"), err.get("message", "")
    if cod == 190 or codigo_http == 401:
        return "El token de WhatsApp ha caducado o no es válido. Genera uno nuevo (LEEME, apartado 4.2) y ponlo en config.json."
    if cod == 131047:
        return "Han pasado más de 24 h desde el último mensaje del cliente: WhatsApp no deja escribirle gratis."
    if cod in (131026, 131030):
        return "Ese número no puede recibir mensajes de WhatsApp (no tiene WhatsApp o no está permitido en pruebas)."
    if cod == 132001:
        return "La plantilla del aviso no existe o no está aprobada todavía."
    if cod in (131056, 130429, 80007):
        return "WhatsApp está limitando los envíos por exceso de mensajes. Se arregla solo en un rato."
    return f"WhatsApp ha rechazado un mensaje (error {cod or codigo_http}): {msg_meta[:150]}"


def apuntar_error(texto):
    ESTADO["error_whatsapp"], ESTADO["error_hora"] = texto, ahora()
    print("⚠️ ", texto)


def llamar_api(datos):
    """Manda un mensaje a la API de Meta. Devuelve (True, "") o (False, "motivo")."""
    wa = CFG["whatsapp"]
    url = f"https://graph.facebook.com/{wa.get('api_version', 'v23.0')}/{wa['phone_number_id']}/messages"
    req = urllib.request.Request(url, data=json.dumps({"messaging_product": "whatsapp", **datos}).encode(),
                                 method="POST", headers={"Authorization": f"Bearer {wa['token']}",
                                                         "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=15).read()
        ESTADO["error_whatsapp"] = ""          # ha ido bien: se olvida el último error
        return True, ""
    except urllib.error.HTTPError as e:
        detalle = e.read().decode(errors="replace")
        print("Error enviando a WhatsApp:", e.code, detalle)
        texto = explicar_error(e.code, detalle)
        if "24 h" not in texto:                 # lo de las 24 h no es una avería
            apuntar_error(texto)
        return False, texto
    except Exception as e:
        apuntar_error(f"No se puede conectar con WhatsApp (¿hay internet?): {e}")
        return False, str(e)


def enviar_whatsapp(tel, m):
    if not whatsapp_conectado():
        print(f"[sin conectar a WhatsApp] -> {tel}: {m['texto'][:80]!r}")
        return True, ""
    mensajes = []
    if m["botones"]:
        cuerpo = m["texto"]
        if len(cuerpo) > 1000:
            mensajes.append({"type": "text", "text": {"body": cuerpo[:4000]}})
            cuerpo = "¿Qué hacemos?"
        mensajes.append({"type": "interactive", "interactive": {
            "type": "button", "body": {"text": cuerpo},
            "action": {"buttons": [{"type": "reply", "reply": {"id": i, "title": t[:20]}}
                                   for i, t in m["botones"][:3]]}}})
    else:
        mensajes.append({"type": "text", "text": {"body": m["texto"][:4000]}})
    resultado = (True, "")
    for cuerpo in mensajes:
        resultado = llamar_api({"to": tel, **cuerpo})
        if not resultado[0]:
            break
    return resultado


def datos_aviso(p):
    nombre = (p["nombre"] or "").split()[0] if p["nombre"] else ""
    cuando = fecha_bonita(p["fecha"]) or p["dia_texto"] or "el día acordado"
    return nombre, cuando, texto_cfg("pedido_en_preparacion", nombre=nombre, numero=p["id"], fecha=cuando)


def avisar_en_preparacion(p):
    """Avisa al cliente de que su pedido se empieza a preparar.
    Devuelve (True, ""), (False, "MANUAL") si hay que mandarlo a mano, o (False, "motivo")."""
    tel = tel_completo(p["telefono"])
    if not tel:
        return False, "el pedido no tiene teléfono"
    nombre, cuando, texto = datos_aviso(p)

    # Dentro de las 24 h desde el último mensaje del cliente se puede mandar texto libre (gratis).
    conv = q("SELECT ultimo_cliente FROM conversaciones WHERE telefono=?", (tel,), uno=True)
    limite = (datetime.now() - timedelta(hours=23, minutes=50)).isoformat()
    dentro_24h = bool(conv and (conv["ultimo_cliente"] or "") > limite)

    if not whatsapp_conectado():
        # Sin WhatsApp conectado (pruebas): el aviso aparece en el simulador.
        if not dentro_24h:
            return False, "MANUAL"
        ex("INSERT INTO sim_salida(telefono, texto) VALUES(?,?)", (tel, texto))
        registrar(tel, "bot", texto)
        return True, ""

    if dentro_24h:
        resultado = enviar_whatsapp(tel, msg(texto))
        if resultado[0]:
            registrar(tel, "bot", texto)
        return resultado

    # Fuera de las 24 h, WhatsApp cobra (plantilla). Si no quieres pagar, se queda para mandarlo a mano gratis.
    pl = CFG.get("whatsapp", {}).get("plantilla_en_preparacion", {})
    if not CFG.get("whatsapp", {}).get("usar_plantilla_si_pasan_24h") or not pl.get("nombre"):
        return False, "MANUAL"
    resultado = llamar_api({"to": tel, "type": "template", "template": {
        "name": pl["nombre"], "language": {"code": pl.get("idioma", "es")},
        "components": [{"type": "body", "parameters": [
            {"type": "text", "text": nombre or "cliente"},
            {"type": "text", "text": str(p["id"])},
            {"type": "text", "text": cuando}]}]}})
    if resultado[0]:
        registrar(tel, "bot", texto + "  (enviado con plantilla)")
    return resultado


# ---------------------------------------------------------------- consultas (pantalla "Mensajes")

def dentro_24h(tel):
    conv = q("SELECT ultimo_cliente FROM conversaciones WHERE telefono=?", (tel,), uno=True)
    limite = (datetime.now() - timedelta(hours=23, minutes=50)).isoformat()
    return bool(conv and (conv["ultimo_cliente"] or "") > limite)


def consultas_pendientes():
    return q("SELECT COUNT(DISTINCT telefono) n FROM mensajes WHERE consulta=1 AND resuelto=0", uno=True)["n"]


def responder_desde_tienda(tel, texto, firma=""):
    """La tienda contesta a un cliente desde el panel. Devuelve (True, "") o (False, "motivo").
    Con firma, el mensaje sale como «*Lucía:* texto», para que el cliente sepa quién le atiende."""
    texto = (texto or "").strip()
    if not texto:
        return False, "el mensaje está vacío"
    firma = re.sub(r"[*_~\n]", "", (firma or "")).strip()[:30]
    if firma and CFG.get("firmar_respuestas", True):
        texto = f"*{firma}:*\n{texto}"
    if not dentro_24h(tel):
        return False, ("han pasado más de 24 horas desde el último mensaje de este cliente y WhatsApp no deja "
                       "escribirle gratis. Llámale, o contesta cuando vuelva a escribir")
    if whatsapp_conectado():
        ok, motivo = enviar_whatsapp(tel, msg(texto))
        if not ok:
            return False, motivo
    else:
        ex("INSERT INTO sim_salida(telefono, texto) VALUES(?,?)", (tel, texto))   # pruebas: sale en el simulador
    registrar(tel, "tienda", texto)
    ex("UPDATE mensajes SET resuelto=1 WHERE telefono=? AND consulta=1", (tel,))
    pausar(tel, CFG.get("horas_pausa_si_contestas_tu", 2))       # el bot no se mete mientras hablas tú
    return True, ""


def confirmar_pedidos(ids):
    """Pasa pedidos a 'confirmado' y avisa a cada cliente. Devuelve un texto con el resultado."""
    ok, fallos, a_mano = [], [], []
    for pid in ids:
        p = q("SELECT * FROM pedidos WHERE id=?", (pid,), uno=True)
        if not p:
            continue
        ex("UPDATE pedidos SET estado='confirmado', modificado=? WHERE id=?", (ahora(), pid))
        if p["avisado"]:
            ok.append(pid)
            continue
        bien, motivo = avisar_en_preparacion(p)
        if bien:
            ex("UPDATE pedidos SET avisado=? WHERE id=?", (ahora(), pid))
            ok.append(pid)
        elif motivo == "MANUAL":
            a_mano.append(pid)
        else:
            fallos.append(f"Nº {pid} ({p['nombre']}): {motivo}")
    partes = []
    if ok:
        partes.append(f"✅ Confirmados y avisados: {', '.join('Nº ' + str(i) for i in ok)}")
    if a_mano:
        partes.append(f"📲 Confirmados, pero hay que avisar a mano (han pasado más de 24 h): "
                      f"{', '.join('Nº ' + str(i) for i in a_mano)}. Tienes el mensaje preparado en el recuadro amarillo.")
    if fallos:
        partes.append("⚠️ No se pudo avisar por WhatsApp (llámales o avísales tú): " + " · ".join(fallos))
    return " — ".join(partes)


def procesar_webhook(data):
    for entry in data.get("entry", []):
        for ch in entry.get("changes", []):
            v = ch.get("value", {})
            # Si contestas tú desde la app de WhatsApp Business (coexistencia), el bot se calla con ese cliente.
            if ch.get("field") == "smb_message_echoes":
                for m in v.get("message_echoes", []):
                    if m.get("to"):
                        pausar(m["to"], CFG.get("horas_pausa_si_contestas_tu", 2))
                continue
            perfiles = {x.get("wa_id"): x.get("profile", {}).get("name", "") for x in v.get("contacts", [])}
            for m in v.get("messages", []):
                mid = m.get("id", "")
                if mid and q("SELECT 1 FROM procesados WHERE id=?", (mid,), uno=True):
                    continue
                ex("INSERT OR IGNORE INTO procesados(id,creado) VALUES(?,?)", (mid, ahora()))
                tel, tipo, texto = m.get("from"), m.get("type"), ""
                marcar_mensaje_cliente(tel)
                if tipo == "text":
                    texto = m.get("text", {}).get("body", "")
                elif tipo == "interactive":
                    it = m.get("interactive", {})
                    r = it.get("button_reply") or it.get("list_reply") or {}
                    texto = "#" + r.get("id", "")
                elif tipo == "button":
                    texto = m.get("button", {}).get("text", "")
                for r in responder(tel, texto, perfiles.get(tel, ""), tipo):
                    enviar_whatsapp(tel, r)


# ---------------------------------------------------------------- panel web (HTML)

CSS = """
*{box-sizing:border-box}body{font-family:system-ui,Segoe UI,Arial,sans-serif;margin:0;background:#f4f1ee;color:#222}
header{background:#8b1e1e;color:#fff;padding:10px 16px;display:flex;gap:18px;align-items:center;flex-wrap:wrap}
header a{color:#fff;text-decoration:none;font-weight:600}header b{font-size:20px;margin-right:12px}
.marca{display:flex;align-items:center;gap:8px}.marca img{height:38px;width:38px;background:#fff;border-radius:50%}
#btnavisos{background:#fff3;color:#fff;border:1px solid #fff8;border-radius:6px;padding:6px 10px;font-size:14px;cursor:pointer}
#btnavisos.pedir{background:#ffd54f;color:#000;border-color:#ffd54f;font-weight:700}
#banner{display:none;position:sticky;top:0;z-index:9;background:#ffd54f;color:#000;padding:10px 16px;font-size:18px;
font-weight:700;box-shadow:0 2px 6px #0003;align-items:center;gap:8px}
#banner button{font-size:14px;padding:6px 10px;border:0;border-radius:6px;background:#000;color:#fff;cursor:pointer}
tr.nuevo td{background:#fff3c4 !important}
#instalarapp{background:#ffd54f;color:#000;border:0;border-radius:14px;padding:5px 12px;font-weight:700;cursor:pointer;margin-right:8px}
#estado{background:#fff;color:#222;border-radius:14px;padding:4px 12px;font-size:14px;font-weight:700;cursor:pointer}
#estado.estado-error{background:#ffebee;color:#b00020}
#problemas{padding:10px 16px;font-weight:600}.problemas-error{background:#ffcdd2;color:#7f0000}
.problemas-aviso,.problemas-ok{background:#fff3e0;color:#5d3a00}
.cuenta{display:inline-block;background:#e53935;color:#fff;border-radius:10px;padding:0 7px;font-size:13px;font-weight:700;line-height:20px;min-width:20px;text-align:center}
.mensajes{display:grid;grid-template-columns:320px 1fr;gap:12px;align-items:start}
.convs{background:#fff;border-radius:8px;max-height:72vh;overflow-y:auto}
.conv{display:block;padding:10px 12px;border-bottom:1px solid #eee;color:#222;text-decoration:none}
.conv:hover{background:#faf6f2}.conv.activo{background:#f1e4dc}.conv.pend b{color:#b00020}
.corta{color:#666;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;max-width:240px}
.panelchat{background:#fff;border-radius:8px;padding:12px}
.chat{background:#efe7dd;border-radius:8px;padding:10px;height:52vh;overflow-y:auto;display:flex;flex-direction:column}
.msg{max-width:72%;margin:4px 0;padding:7px 10px;border-radius:8px;white-space:pre-wrap;font-size:15px;box-shadow:0 1px 1px #0001}
.msg.cli{background:#fff;align-self:flex-start}.msg.bot{background:#e1f3fb;align-self:flex-end}
.msg.yo{background:#d9fdd3;align-self:flex-end}.msg.consulta{border-left:4px solid #e53935}
.llamada{display:flex;align-items:center;gap:10px;background:#fff3c4;border:2px solid #e0b400;border-radius:8px;padding:10px 14px;margin-bottom:10px;font-size:17px}
.numtel{font-size:22px;font-weight:800;color:#8b1e1e;text-decoration:none;letter-spacing:1px}
.msg .meta{font-size:11px;color:#777;text-align:right;margin-top:3px}
main{padding:16px;max-width:1200px;margin:auto}
.btn{display:inline-block;background:#8b1e1e;color:#fff;border:0;border-radius:6px;padding:9px 14px;font-size:15px;cursor:pointer;text-decoration:none}
.btn.gris{background:#666}.btn.verde{background:#2e7d32}.btn.peq{padding:5px 9px;font-size:13px}
.filtros{background:#fff;padding:12px;border-radius:8px;display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px}
table{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden}
th,td{padding:8px;border-bottom:1px solid #e5e0db;vertical-align:top;text-align:left}th{background:#efe7e1}
td.pedido{white-space:pre-wrap;font-size:15px;max-width:380px}
.estado{padding:2px 8px;border-radius:10px;font-size:12px;font-weight:700}
.btn.azul{background:#1565c0}.pendiente{background:#ffe9b3}.confirmado{background:#bbdefb}.preparado{background:#c8e6c9}.entregado{background:#ddd}.anulado{background:#ffcdd2;color:#7f0000}
.aviso{color:#b00020;font-weight:700}
form.card{background:#fff;padding:16px;border-radius:8px;max-width:640px}
label{display:block;margin-top:10px;font-weight:600}
input,select,textarea{font-size:16px;padding:7px;width:100%;border:1px solid #bbb;border-radius:6px}
textarea{min-height:160px}.fila{display:flex;gap:6px;flex-wrap:wrap}
.vacio{background:#fff;padding:30px;text-align:center;border-radius:8px}
"""


def pagina(titulo, cuerpo, extra_head="", lista=False):
    cuerpo += formularios_accion(cuerpo)
    negocio = CFG.get('negocio', 'Carnicería')
    pend = consultas_pendientes()
    nivel, problemas = estado_sistema()
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{esc(negocio)} · {esc(titulo)}</title>
<link rel="icon" type="image/png" href="/logo.png">
<link rel="manifest" href="/manifest.webmanifest"><meta name="theme-color" content="#8b1e1e">
<style>{CSS}</style>{extra_head}{script_avisos(lista)}</head><body>
<header><b class="marca"><img src="/logo.png" alt="">{esc(negocio)}</b>
<a href="/pedidos">Pedidos</a><a href="/pedidos?dia=hoy">Hoy</a><a href="/pedidos?dia=manana">Mañana</a>
<a href="/mensajes">Mensajes{f' <span class="cuenta">{pend}</span>' if pend else ''}</a>
<a href="/nuevo">+ Nuevo pedido</a><a href="/simulador">Simulador</a>
<span style="flex:1"></span>
<button id="instalarapp" type="button" style="display:none" onclick="instalarApp()">📌 Instalar como aplicación</button>
<span id="estado" class="estado-{nivel}" title="{esc(' · '.join(problemas) or 'Todo funcionando')}"
onclick="document.getElementById('problemas').style.display='block'">{ {'ok': '🟢 Funcionando', 'aviso': '🟠 Revisar', 'error': '🔴 Problema'}[nivel] }</span>
</header>
<div id="problemas" class="problemas-{nivel}" style="display:{'block' if nivel == 'error' else 'none'}">{'<br>'.join('⚠️ ' + esc(p) for p in problemas)}</div>
<div id="banner"><span id="bannertxt"></span><span style="flex:1"></span>
<button type="button" id="bmensajes" onclick="location.href='/mensajes'">Ver mensajes</button>
<button type="button" id="bvistos" onclick="location.href='/pedidos'">Ver pedidos</button>
<button type="button" onclick="marcarVistos()" id="bmarcar">✔ Pedidos vistos</button></div>
<main>{cuerpo}</main></body></html>"""


def resolver_dia(dia):
    if dia == "hoy":
        return date.today().isoformat()
    if dia == "manana":
        return (date.today() + timedelta(days=1)).isoformat()
    try:
        return date.fromisoformat(dia).isoformat()
    except (TypeError, ValueError):
        return ""


def buscar_pedidos(params):
    dia = resolver_dia(params.get("dia", ""))
    estado = params.get("estado", "activos")
    sql, args = "SELECT * FROM pedidos WHERE 1=1", []
    if estado in ESTADOS:
        sql += " AND estado=?"
        args.append(estado)
    elif estado == "activos":
        sql += " AND estado IN ('pendiente','confirmado')"
    if dia:
        sql += " AND (fecha=? OR fecha='' OR fecha IS NULL)"
        args.append(dia)
    sql += " ORDER BY (fecha='' OR fecha IS NULL) DESC, fecha, id"
    return q(sql, args), dia, estado


NOMBRE_ESTADO = {"pendiente": "pendiente", "confirmado": "pendiente", "preparado": "listo",
                 "entregado": "entregado", "anulado": "anulado"}
ETIQUETA_ESTADO = {"activos": "Sin preparar", "pendiente": "Pendiente",
                   "preparado": "Listo",
                   "entregado": "Entregado", "anulado": "Anulado", "todos": "Todos"}


def html_lista(params):
    filas, dia, estado = buscar_pedidos(params)
    opciones = "".join(f'<option value="{e}" {"selected" if e == estado else ""}>{t}</option>'
                       for e, t in ETIQUETA_ESTADO.items())
    titulo = f"Pedidos para el {fecha_bonita(dia)}" if dia else "Pedidos"
    aviso = ""
    if params.get("aviso"):
        color = "#fdecea" if "⚠" in params["aviso"] else "#e8f5e9"
        aviso = f'<div class="filtros" style="background:{color}">{esc(params["aviso"])}</div>'
    cuerpo = f"""<h2>{esc(titulo)} <small>({len(filas)})</small></h2>
{aviso}
<form class="filtros" method="get" action="/pedidos">
  Día de recogida: <input type="date" name="dia" value="{esc(dia)}" style="width:auto" onchange="this.form.submit()">
  <a class="btn peq gris" href="/pedidos?estado={esc(estado)}">Todos los días</a>
  Estado: <select name="estado" style="width:auto" onchange="this.form.submit()">{opciones}</select>
  <a class="btn gris" href="/pedidos?estado=todos">Ver todo</a>
</form>"""
    if not filas:
        return pagina("Pedidos", cuerpo + '<div class="vacio">No hay pedidos con este filtro.</div>', lista=True)
    cuerpo += f"""<form method="get" action="/imprimir" target="_blank" id="fimp">
<input type="hidden" name="dia" value="{esc(dia)}"><input type="hidden" name="estado" value="{esc(estado)}">
<div class="filtros">
  <button class="btn" name="todos" value="1">🖨️ Imprimir todos ({len(filas)})</button>
  <button class="btn gris">🖨️ Imprimir marcados</button>
  <label style="display:inline;margin:0;font-weight:400"><input type="checkbox" name="hoja" value="1" style="width:auto"> Un pedido por hoja</label>
</div>
<table><tr><th><input type="checkbox" onclick="document.querySelectorAll('.sel').forEach(c=>c.checked=this.checked)" style="width:auto"></th>
<th>Nº</th><th>Recogida</th><th>Nombre</th><th>Pedido</th><th>Notas</th><th>Estado</th><th></th></tr>"""
    for p in filas:
        if p["fecha"]:
            rec = esc(fecha_bonita(p["fecha"]))
            if extra_dia(p["dia_texto"]):
                rec += f'<br><small>{esc(extra_dia(p["dia_texto"]))}</small>'
        else:
            rec = f'<span class="aviso">⚠ Sin fecha</span><br><small>{esc(p["dia_texto"])}</small>'
        importe = f'<br><b>{esc(p["importe"])} €</b>' if p["importe"] else ""
        avisado = ('<br><small>📣 cliente avisado</small>' if p["avisado"] else
                   '<br><small>⏳ se le dirá cuando pregunte</small>') if p["estado"] == "preparado" else ""
        botones = ""
        if p["estado"] in ACTIVOS:
            botones += (f'<input name="importe" form="listo{p["id"]}" placeholder="Importe €" inputmode="decimal" '
                        f'value="{esc(p["importe"])}" style="width:100px;padding:5px;font-size:14px">'
                        f'<button type="submit" class="btn peq verde" form="listo{p["id"]}">✔ Listo</button>')
        if p["estado"] == "preparado":
            botones += boton_accion(p["id"], "entregado", "Entregado", "gris")
        cuerpo += f"""<tr data-id="{p['id']}"><td><input type="checkbox" class="sel" name="id" value="{p['id']}" style="width:auto"></td>
<td><b>{p['id']}</b></td><td>{rec}</td>
<td>{esc(p['nombre'])}<br><small>{esc(p['telefono'])}</small>{f' <a href="/mensajes?tel={esc(tel_completo(p["telefono"]))}" title="Ver conversación" style="text-decoration:none">💬</a>' if p['telefono'] else ''}</td>
<td class="pedido">{esc(p['pedido'])}</td><td class="pedido">{esc(p['notas'])}</td>
<td><span class="estado {esc(p['estado'])}">{esc(NOMBRE_ESTADO.get(p['estado'], p['estado']))}</span>{importe}{avisado}</td>
<td><div class="fila"><a class="btn peq gris" href="/editar?id={p['id']}">Editar</a>{botones}</div></td></tr>"""
    cuerpo += "</table></form>"
    return pagina("Pedidos", cuerpo, lista=True)


def html_avisos_a_mano():
    """Pedidos confirmados cuyo aviso hay que mandar a mano desde WhatsApp (gratis)."""
    filas = q("SELECT * FROM pedidos WHERE estado='confirmado' AND (avisado='' OR avisado IS NULL) ORDER BY fecha, id")
    if not filas:
        return ""
    h = f"""<div style="background:#fff8d6;border:2px solid #e0b400;border-radius:8px;padding:12px;margin-bottom:12px">
<b>📲 Avisos para mandar a mano ({len(filas)})</b><br>
<small>Han pasado más de 24 h desde que estos clientes escribieron, y si lo enviara el bot WhatsApp lo cobraría (unos 2 céntimos).
Puedes <b>llamarles</b>, mandarlo desde <b>otro WhatsApp</b> con <b>Abrir en WhatsApp</b>, o dejar que lo mande el bot pagando esos céntimos (LEEME, apartado 4.5).
Cuando esté avisado, pulsa <b>Ya lo he enviado</b>.</small>"""
    for p in filas:
        _, _, texto = datos_aviso(p)
        tel = tel_completo(p["telefono"])
        enlace = f"https://wa.me/{tel}?text={urllib.parse.quote(texto)}" if tel else ""
        abrir = (f'<a class="btn peq verde" href="{esc(enlace)}" target="_blank">💬 Abrir en WhatsApp</a>' if enlace
                 else '<span class="aviso">Sin teléfono</span>')
        h += f"""<div style="background:#fff;border-radius:6px;padding:8px;margin-top:8px">
<b>Nº {p['id']}</b> · {esc(p['nombre'])} · {esc(p['telefono'])}
<div class="fila" style="margin-top:6px;align-items:center">
<input readonly value="{esc(texto)}" id="av{p['id']}" style="flex:1;min-width:260px;font-size:14px">
<button type="button" class="btn peq gris" onclick="navigator.clipboard.writeText(document.getElementById('av{p['id']}').value);this.textContent='✔ Copiado'">📋 Copiar</button>
{abrir}{boton_accion(p['id'], 'avisado_manual', '✔ Ya lo he enviado', 'azul')}</div></div>"""
    return h + "</div>"


def con_aviso(direccion, texto):
    u = urllib.parse.urlparse(direccion or "/pedidos")
    params = {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items() if k != "aviso"}
    params["aviso"] = texto
    return (u.path or "/pedidos") + "?" + urllib.parse.urlencode(params)


def boton_accion(pid, accion, texto, clase):
    """Botón de acción. Su formulario va aparte (formularios_accion) porque no se pueden anidar formularios."""
    return f'<button type="submit" class="btn peq {clase}" form="acc{pid}{accion}">{texto}</button>'


def formularios_accion(html_con_botones):
    """Crea, fuera de cualquier otro formulario, los formularios ocultos de los botones de acción."""
    vistos = dict.fromkeys(re.findall(r'form="acc(\d+)([a-z_]+)"', html_con_botones))
    listos = dict.fromkeys(re.findall(r'form="listo(\d+)"', html_con_botones))
    return "".join(f'<form id="listo{pid}" method="post" action="/listo" style="display:none">'
                   f'<input type="hidden" name="id" value="{pid}"></form>' for pid in listos) + "".join(f'<form id="acc{pid}{accion}" method="post" action="/accion" style="display:none">'
                   f'<input type="hidden" name="id" value="{pid}"><input type="hidden" name="accion" value="{accion}"></form>'
                   for pid, accion in vistos)


def script_avisos(lista):
    """Avisos de pedidos nuevos en todas las páginas: notificación de Windows, pitido,
    bolita roja con el número en el icono (pestaña / barra de tareas), banner y filas resaltadas."""
    ultimo = q("SELECT COALESCE(MAX(id),0) m FROM pedidos WHERE origen='whatsapp'", uno=True)["m"]
    return ("""<script>
const ES_LISTA = __LISTA__, ES_MENSAJES = location.pathname==='/mensajes', ULTIMO_SERVIDOR = __ULTIMO__;
function guardar(k,v){try{localStorage.setItem(k,v)}catch(e){}}
function leer(k){try{return localStorage.getItem(k)}catch(e){return null}}
let visto = parseInt(leer('ultimoVisto')||'0');
if(!visto){visto=ULTIMO_SERVIDOR;guardar('ultimoVisto',visto)}
let TITULO = document.title;
let CONSULTAS = __CONSULTAS__;
const logo = new Image(); logo.src = '/logo.png';

function pendientes(){try{return JSON.parse(leer('resaltar')||'[]')}catch(e){return []}}
function ponerPendientes(a){guardar('resaltar',JSON.stringify(a.slice(-50)));pintar()}
function marcarVistos(){ponerPendientes([])}

function pintar(){
  const np=pendientes().length, n=np+CONSULTAS;
  document.title=(n?'('+n+') ':'')+TITULO;
  try{if(navigator.setAppBadge){n?navigator.setAppBadge(n):navigator.clearAppBadge()}}catch(e){}
  const dibujar=()=>{try{
    const c=document.createElement('canvas');c.width=c.height=64;const x=c.getContext('2d');
    x.drawImage(logo,0,0,64,64);
    if(n){x.beginPath();x.arc(45,19,19,0,2*Math.PI);x.fillStyle='#e53935';x.fill();
      x.lineWidth=3;x.strokeStyle='#fff';x.stroke();x.fillStyle='#fff';
      x.font='bold '+(n>9?20:28)+'px Arial';x.textAlign='center';x.textBaseline='middle';x.fillText(n>99?'99+':String(n),45,21)}
    document.querySelectorAll('link[rel=icon]').forEach(l=>l.href=c.toDataURL('image/png'));
  }catch(e){}};
  if(logo.complete&&logo.naturalWidth)dibujar();else logo.onload=dibujar;
  const b=document.getElementById('banner');
  if(b){b.style.display=n?'flex':'none';
    const partes=[];
    if(np)partes.push(np==1?'1 pedido nuevo sin ver':np+' pedidos nuevos sin ver');
    if(CONSULTAS)partes.push(CONSULTAS==1?'1 consulta sin atender':CONSULTAS+' consultas sin atender');
    document.getElementById('bannertxt').textContent='🔔 Tienes '+partes.join(' y ');
    document.getElementById('bvistos').style.display=np?'inline-block':'none';
    document.getElementById('bmarcar').style.display=np?'inline-block':'none';
    document.getElementById('bmensajes').style.display=CONSULTAS?'inline-block':'none';}
  const res=pendientes();
  document.querySelectorAll('tr[data-id]').forEach(f=>f.classList.toggle('nuevo',res.includes(parseInt(f.dataset.id))));
}
function ocupado(){
  const a=document.activeElement;
  return document.querySelector('.sel:checked')||(a&&['INPUT','SELECT','TEXTAREA'].includes(a.tagName));
}
async function comprobar(){
  try{
    const r=await fetch('/api/nuevos?desde='+visto,{cache:'no-store'});if(!r.ok)return;
    const d=await r.json();
    const est=document.getElementById('estado');
    if(est&&d.estado){const t={ok:'🟢 Funcionando',aviso:'🟠 Revisar',error:'🔴 Problema'}[d.estado];
      if(est.textContent!==t){est.textContent=t;est.className='estado-'+d.estado;est.title=d.problemas.join(' · ')||'Todo funcionando';
        const pr=document.getElementById('problemas');pr.className='problemas-'+d.estado;
        pr.innerHTML=d.problemas.map(p=>'⚠️ '+p.replace(/[<>&]/g,'')).join('<br>');pr.style.display=d.estado==='error'?'block':'none';}}
    if(d.consultas_pendientes!==CONSULTAS){
      const antes=CONSULTAS;CONSULTAS=d.consultas_pendientes;pintar();
      if(ES_MENSAJES&&CONSULTAS>antes&&!ocupado())location.reload();
    }
    if(d.ultimo<visto){visto=d.ultimo;guardar('ultimoVisto',visto)}   // se borró la base de datos
    const yaVisto=parseInt(leer('ultimoVisto')||'0');                 // otra ventana ya avisó de estos
    const nuevos=d.nuevos.filter(p=>p.id>yaVisto);
    visto=Math.max(visto,d.ultimo);guardar('ultimoVisto',visto);
    if(nuevos.length){
      ponerPendientes(pendientes().concat(nuevos.map(p=>p.id)));
      if(ES_LISTA&&!ocupado())setTimeout(()=>{if(!ocupado())location.reload()},3000);
    }
  }catch(e){}
}
setInterval(comprobar,15000);
if(ES_LISTA)setInterval(()=>{if(!ocupado())location.reload()},300000);   // cambios hechos desde otros ordenadores
window.addEventListener('storage',e=>{if(e.key==='resaltar')pintar()});
// Aplicación instalable (icono propio en la barra de tareas y bolita roja en el icono)
let promptInstalar=null;
if('serviceWorker' in navigator){navigator.serviceWorker.register('/sw.js').catch(()=>{})}
window.addEventListener('beforeinstallprompt',e=>{e.preventDefault();promptInstalar=e;
  const b=document.getElementById('instalarapp');if(b)b.style.display='inline-block'});
window.addEventListener('appinstalled',()=>{const b=document.getElementById('instalarapp');if(b)b.style.display='none'});
function instalarApp(){if(promptInstalar){promptInstalar.prompt();promptInstalar=null}}
document.addEventListener('DOMContentLoaded',()=>{
  TITULO=document.title;pintar();
  document.querySelectorAll('tr[data-id]').forEach(f=>f.addEventListener('click',()=>{
    const id=parseInt(f.dataset.id);ponerPendientes(pendientes().filter(x=>x!==id))}));
  comprobar();
});
</script>""".replace("__ULTIMO__", str(int(ultimo))).replace("__LISTA__", "true" if lista else "false")
            .replace("__CONSULTAS__", str(int(consultas_pendientes()))))


def hora_corta(iso):
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    return d.strftime("%H:%M") if d.date() == date.today() else d.strftime("%d/%m %H:%M")


def html_mensajes(params):
    sel = re.sub(r"\D", "", params.get("tel", ""))
    convs = q("""SELECT m.telefono, MAX(m.id) ultimo,
                        SUM(CASE WHEN m.consulta=1 AND m.resuelto=0 THEN 1 ELSE 0 END) pend,
                        COALESCE(MAX(c.llamar), '') llamar
                 FROM mensajes m LEFT JOIN conversaciones c ON c.telefono = m.telefono
                 GROUP BY m.telefono ORDER BY (llamar != '') DESC, (pend>0) DESC, ultimo DESC LIMIT 150""")
    if not sel and convs:
        sel = convs[0]["telefono"]
    lista = ""
    for cv in convs:
        ult = q("SELECT * FROM mensajes WHERE id=?", (cv["ultimo"],), uno=True)
        nombre = nombre_cliente(cv["telefono"]) or cv["telefono"]
        quien = {"bot": "🤖 ", "tienda": "Tú: "}.get(ult["quien"], "")
        marca = f'<span class="cuenta">{cv["pend"]}</span>' if cv["pend"] else ""
        if cv["llamar"]:
            marca = '<span class="cuenta" title="Quiere que le llaméis">📞</span>' + marca
        activo = " activo" if cv["telefono"] == sel else ""
        lista += f"""<a class="conv{activo}{' pend' if cv['pend'] else ''}" href="/mensajes?tel={esc(cv['telefono'])}">
<div class="fila" style="justify-content:space-between"><b>{esc(nombre)}</b><small>{esc(hora_corta(ult['creado']))}</small></div>
<div class="fila" style="justify-content:space-between;flex-wrap:nowrap"><small class="corta">{esc(quien + ult['texto'].replace('*', '')[:70])}</small>{marca}</div></a>"""
    if not lista:
        lista = '<div class="vacio">Todavía no hay mensajes.</div>'

    chat = '<div class="vacio">Elige una conversación.</div>'
    if sel:
        msgs = q("SELECT * FROM (SELECT * FROM mensajes WHERE telefono=? ORDER BY id DESC LIMIT 200) ORDER BY id", (sel,))
        nombre = nombre_cliente(sel)
        burbujas = ""
        for m in msgs:
            clase = {"cliente": "cli", "bot": "bot", "tienda": "yo"}.get(m["quien"], "cli")
            etiqueta = {"bot": "🤖 Bot", "tienda": "Tú"}.get(m["quien"], "")
            aviso = ' consulta' if m["consulta"] and not m["resuelto"] else ""
            texto_html = re.sub(r"\*([^*\n]+)\*", r"<b>\1</b>", esc(m["texto"]))     # *negrita* como en WhatsApp
            burbujas += (f'<div class="msg {clase}{aviso}">{texto_html}'
                         f'<div class="meta">{esc(etiqueta)} {esc(hora_corta(m["creado"]))}</div></div>')
        conv = cargar_conv(sel)
        pendiente = any(m["consulta"] and not m["resuelto"] for m in msgs)
        if conv["pausa_hasta"] and conv["pausa_hasta"] > ahora():
            estado_bot = (f'🤖 El bot está <b>en pausa</b> con este cliente hasta las {esc(hora_corta(conv["pausa_hasta"]))}. '
                          + boton_post("/reactivar", {"tel": sel}, "▶ Reactivar el bot", "gris"))
        else:
            estado_bot = "🤖 El bot está contestando a este cliente."
        if dentro_24h(sel):
            caja = f"""<form method="post" action="/responder" class="fila" style="margin-top:8px">
<input type="hidden" name="tel" value="{esc(sel)}">
{'<input name="firma" id="firma" placeholder="Tu nombre" required maxlength="30" style="width:130px" title="Así le aparecerá al cliente: «Lucía: …». Se recuerda en este ordenador.">' if CFG.get("firmar_respuestas", True) else ''}
<textarea name="texto" id="resp" style="min-height:70px;flex:1" placeholder="Escribe tu respuesta... (Ctrl+Enter para enviar)" required></textarea>
<button class="btn">Enviar</button></form>
<small>Al contestar tú, el bot se calla con este cliente durante {CFG.get('horas_pausa_si_contestas_tu', 2)} h.</small>"""
        else:
            caja = ('<div class="filtros" style="background:#fdecea;margin-top:8px">⏰ Han pasado más de 24 horas desde su último mensaje: '
                    'WhatsApp no deja escribirle gratis. Llámale, o contesta cuando vuelva a escribir.</div>')
        botones = ""
        if pendiente:
            botones += boton_post("/resolver", {"tel": sel}, "✔ Marcar como atendida", "verde")
        botones += (f'<a class="btn peq gris" href="/nuevo?telefono={urllib.parse.quote(sel)}&nombre={urllib.parse.quote(nombre)}">'
                    f'+ Apuntar como pedido</a>')
        botones += (f'<form method="post" action="/borrar-datos" style="display:inline" onsubmit="return confirm('
                    f"'¿Borrar TODOS los datos de este cliente? Se borra la conversación y su nombre y teléfono de los pedidos. No se puede deshacer.')\">"
                    f'<input type="hidden" name="tel" value="{esc(sel)}"><button class="btn peq gris" title="Protección de datos">🗑 Borrar datos</button></form>')
        llamada = ""
        if quiere_llamada(sel):
            llamada = (f'<div class="llamada">📞 <b>Quiere que le llaméis</b> '
                       f'<a href="tel:+{esc(sel)}" class="numtel">{esc(tel_legible(sel))}</a>'
                       f'<span style="flex:1"></span>{boton_post("/llamado", {"tel": sel}, "✔ Ya le hemos llamado", "verde")}</div>')
        chat = f"""{llamada}<div class="fila" style="justify-content:space-between;align-items:center">
<div><b style="font-size:18px">{esc(nombre or sel)}</b> <small>{esc(tel_legible(sel))}</small></div><div class="fila">{botones}</div></div>
<div style="margin:6px 0"><small>{estado_bot}</small></div>
<div id="chat" class="chat">{burbujas}</div>{caja}"""
    aviso = ""
    if params.get("aviso"):
        color = "#fdecea" if "⚠" in params["aviso"] else "#e8f5e9"
        aviso = f'<div class="filtros" style="background:{color}">{esc(params["aviso"])}</div>'
    cuerpo = f"""<h2>Mensajes</h2>{aviso}
<div class="mensajes"><div class="convs">{lista}</div><div class="panelchat">{chat}</div></div>
<script>
const c=document.getElementById('chat');if(c)c.scrollTop=c.scrollHeight;
const r=document.getElementById('resp');
const fi=document.getElementById('firma');
if(fi){{try{{fi.value=localStorage.getItem('firma')||''}}catch(e){{}}
  fi.addEventListener('input',()=>{{try{{localStorage.setItem('firma',fi.value)}}catch(e){{}}}});
  if(!fi.value&&r)fi.placeholder='Tu nombre (obligatorio)';}}
if(r)r.addEventListener('keydown',e=>{{if(e.key==='Enter'&&e.ctrlKey)r.form.submit()}});
setInterval(()=>{{const a=document.activeElement;if(!(r&&r.value.trim())&&!(a&&a.tagName==='TEXTAREA'))location.reload()}},20000);
</script>"""
    return pagina("Mensajes", cuerpo)


def boton_post(accion, campos, texto, clase):
    ocultos = "".join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">' for k, v in campos.items())
    return (f'<form method="post" action="{accion}" style="display:inline">{ocultos}'
            f'<button class="btn peq {clase}">{texto}</button></form>')


def html_editar(p=None, prellenar=None):
    p = dict(p) if p else {"id": "", "nombre": "", "telefono": "", "fecha": "", "dia_texto": "",
                           "pedido": "", "notas": "", "estado": "pendiente"}
    for k, v in (prellenar or {}).items():
        if k in ("nombre", "telefono") and v:
            p[k] = v
    opciones = "".join(f'<option value="{e}" {"selected" if e == p["estado"] else ""}>{NOMBRE_ESTADO[e].capitalize()}</option>'
                       for e in ESTADOS if e != "confirmado" or p["estado"] == "confirmado")
    borrar = ""
    if p["id"]:
        borrar = f"""<form method="post" action="/accion" onsubmit="return confirm('¿Borrar el pedido {p['id']}?')" style="margin-top:14px">
<input type="hidden" name="id" value="{p['id']}"><input type="hidden" name="accion" value="borrar">
<button class="btn gris">🗑 Borrar pedido</button></form>"""
    cuerpo = f"""<h2>{'Editar pedido Nº ' + str(p['id']) if p['id'] else 'Nuevo pedido'}</h2>
<form class="card" method="post" action="/guardar"><input type="hidden" name="id" value="{p['id']}">
<label>Nombre</label><input name="nombre" value="{esc(p['nombre'])}" required>
<label>Teléfono</label><input name="telefono" value="{esc(p['telefono'])}">
<label>Día de recogida</label><input type="date" name="fecha" value="{esc(p['fecha'])}">
<label>Detalle de la recogida (lo que escribió el cliente, hora, etc.)</label><input name="dia_texto" value="{esc(p['dia_texto'])}">
<label>Pedido</label><textarea name="pedido" required>{esc(p['pedido'])}</textarea>
{f'<label>Mensaje original del cliente</label><div style="white-space:pre-wrap;background:#f6f6f6;border:1px solid #ddd;border-radius:6px;padding:8px;color:#444">{esc(p.get("mensaje"))}</div>' if p.get("mensaje") else ""}
<label>Notas (no las ve el cliente)</label><textarea name="notas" style="min-height:70px">{esc(p['notas'])}</textarea>
<label>Importe (€)</label><input name="importe" value="{esc(p.get('importe', ''))}" inputmode="decimal" placeholder="23,45" style="max-width:160px">
<label>Estado</label><select name="estado">{opciones}</select>
<p><button class="btn">💾 Guardar</button> <a class="btn gris" href="/pedidos">Volver</a></p></form>{borrar}"""
    return pagina("Pedido", cuerpo)


def lineas_pedido(texto):
    """Separa el pedido en artículos: uno por línea, y también 'x y 2 kg de...' / 'x, 3 chorizos'."""
    lineas = []
    for linea in (texto or "").splitlines():
        linea = linea.strip()
        if not linea:
            continue
        trozos = re.split(r"\s*(?:,|;|\by\b)\s+(?=(?:\d|medio\b|media\b|un\b|una\b|cuarto\b|½))", linea)
        for t in trozos:
            t = limpiar_articulo(t)
            if t:
                lineas.append(t)
    return lineas


def limpiar_articulo(t):
    """Quita 'quiero...', 'para el sábado', 'a nombre de...' del texto de un artículo (solo al imprimir)."""
    n = norm(t)
    m = re.match(r"^\s*(hola,?\s*)?(buenas,?\s*)?((me )?(quiero|querria|quisiera|ponme|ponedme|preparame|"
                 r"preparadme|me preparas|me preparais|apartame|apartadme|guardame|guardadme)\s+)", n)
    if m:
        t, n = t[m.end():], n[m.end():]
    m = re.search(r"\s+(para (el |este |el proximo )?(hoy|pasado manana|manana|finde|fin de semana|"
                  + "|".join(DIAS_N) + r"|dia \d)|a nombre de)\b.*$", n)
    if m and m.start() > 0:
        t = t[:m.start()]
    return t.strip(" ,.;")


def html_imprimir(params, ids):
    if params.get("todos") or not ids:
        filas, dia, _ = buscar_pedidos(params)
    else:
        marcas = ",".join("?" * len(ids))
        filas = q(f"SELECT * FROM pedidos WHERE id IN ({marcas}) ORDER BY fecha, id", ids)
    por_hoja = params.get("hoja") == "1"
    tickets = ""
    for p in filas:
        cuando = fecha_bonita(p["fecha"]) or "⚠ SIN FECHA"
        detalle = f' <small>({esc(extra_dia(p["dia_texto"]) if p["fecha"] else p["dia_texto"])})</small>' if extra_dia(p["dia_texto"]) or not p["fecha"] else ""
        notas = f'<div class="notas">📝 {esc(p["notas"])}</div>' if p["notas"] else ""
        tickets += f"""<div class="t"><div class="cab"><span class="num">Nº {p['id']}</span><span>{esc(cuando).upper()}{detalle}</span></div>
<div class="nom">{esc(p['nombre'])}</div><div class="tel">{esc(p['telefono'])}</div>
<div class="ped">{"".join(f'<div class="art"><span class="peso"></span><span>{esc(l)}</span></div>' for l in lineas_pedido(p['pedido']))}</div>{notas}</div>"""
    estilo = """body{font-family:Arial,sans-serif;margin:0;padding:10px}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.t{border:2px dashed #000;padding:10px;break-inside:avoid;page-break-inside:avoid}
.cab{display:flex;justify-content:space-between;font-weight:700;font-size:17px;border-bottom:2px solid #000;padding-bottom:4px}
.num{font-size:22px}.nom{font-size:22px;font-weight:700;margin-top:6px}.tel{font-size:13px;color:#444}
.ped{font-size:19px;margin-top:8px;line-height:1.3}
.art{display:flex;align-items:center;gap:10px;margin:6px 0}
.peso{flex:0 0 90px;height:32px;border:2px solid #000;border-radius:3px}
.notas{margin-top:8px;font-style:italic;font-size:15px}
.barra{margin-bottom:10px}@media print{.barra{display:none}}"""
    if por_hoja:
        estilo += ".grid{display:block}.t{page-break-after:always;border:none}.ped{font-size:26px}.nom{font-size:30px}.peso{flex-basis:120px;height:42px}"
    vacio = "" if filas else "<p>No hay pedidos para imprimir.</p>"
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><title>Imprimir pedidos</title>
<style>{estilo}</style></head><body><div class="barra"><button onclick="print()" style="font-size:18px;padding:8px 16px">🖨️ Imprimir</button>
{len(filas)} pedidos</div>{vacio}<div class="grid">{tickets}</div>
<script>{'setTimeout(()=>print(),400)' if filas else ''}</script></body></html>"""


def html_simulador():
    cuerpo = """<h2>Simulador de WhatsApp</h2>
<p>Escribe como si fueras un cliente para probar el bot. Los pedidos que confirmes aquí aparecen en la lista de verdad (puedes borrarlos luego).
Si desde el panel pulsas <b>✔ Listo</b> en un pedido de este teléfono, el aviso aparecerá aquí en unos segundos.</p>
<div class="filtros">Teléfono de prueba: <input id="tel" value="34600000001" style="width:160px">
<button class="btn gris" onclick="reiniciar()">Reiniciar conversación</button></div>
<div id="chat" style="background:#e5ddd5;padding:12px;border-radius:8px;height:430px;overflow-y:auto"></div>
<div class="fila" style="margin-top:8px"><textarea id="txt" style="min-height:60px;flex:1" placeholder="Escribe un mensaje... (Ctrl+Enter para enviar)"></textarea>
<button class="btn" onclick="enviar()">Enviar</button></div>
<script>
const chat=document.getElementById('chat');
function burbuja(t,yo,botones){const d=document.createElement('div');
d.style.cssText='max-width:75%;margin:6px 0;padding:8px 10px;border-radius:8px;white-space:pre-wrap;'+(yo?'background:#dcf8c6;margin-left:auto':'background:#fff');
d.innerHTML=t.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c])).replace(/\\*([^*\\n]+)\\*/g,'<b>$1</b>');(botones||[]).forEach(b=>{const x=document.createElement('button');x.textContent=b[1];x.className='btn peq gris';
x.style.margin='6px 4px 0 0';x.onclick=()=>mandar('#'+b[0],b[1]);d.appendChild(document.createElement('br'));d.appendChild(x)});
chat.appendChild(d);chat.scrollTop=chat.scrollHeight}
async function mandar(texto,visible){burbuja(visible||texto,true);
const r=await fetch('/sim',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tel:document.getElementById('tel').value,texto})});
const j=await r.json();if(!j.length)burbuja('(el bot no contesta: está en pausa o no hace falta responder)',false);
j.forEach(m=>burbuja(m.texto,false,m.botones))}
function enviar(){const t=document.getElementById('txt');if(t.value.trim()){mandar(t.value);t.value=''}}
document.getElementById('txt').addEventListener('keydown',e=>{if(e.key==='Enter'&&e.ctrlKey)enviar()});
async function recoger(){try{const r=await fetch('/sim',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({tel:document.getElementById('tel').value,recoger:true})});(await r.json()).forEach(m=>burbuja(m.texto,false,m.botones))}catch(e){}}
setInterval(recoger,3000);
async function reiniciar(){await fetch('/sim',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({tel:document.getElementById('tel').value,reiniciar:true})});chat.innerHTML=''}
</script>"""
    return pagina("Simulador", cuerpo)


# ---------------------------------------------------------------- servidor

class Servidor(BaseHTTPRequestHandler):
    server_version = "CarniceriaBot"

    def log_message(self, fmt, *args):
        if "/webhook" in (args[0] if args else ""):
            sys.stderr.write("%s %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))

    # -- respuestas
    def enviar(self, codigo, cuerpo, tipo="text/html; charset=utf-8", cabeceras=None):
        datos = cuerpo.encode() if isinstance(cuerpo, str) else cuerpo
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(datos)))
        for k, v in (cabeceras or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(datos)

    def redirigir(self, a):
        self.enviar(303, "", cabeceras={"Location": a})

    def autorizado(self):
        if CFG.get("panel_solo_local", True) and (self.headers.get("X-Forwarded-For") or self.headers.get("Cf-Connecting-Ip")):
            self.enviar(403, "El panel solo se puede abrir desde la red de la tienda.")
            return False
        auth = self.headers.get("Authorization", "")
        esperado = "Basic " + base64.b64encode(f"{CFG['panel_usuario']}:{CFG['panel_clave']}".encode()).decode()
        if hmac.compare_digest(auth.encode(), esperado.encode()):
            return True
        self.enviar(401, "Hace falta usuario y contraseña.", cabeceras={"WWW-Authenticate": 'Basic realm="Pedidos"'})
        return False

    def leer_cuerpo(self):
        largo = int(self.headers.get("Content-Length", 0) or 0)
        return self.rfile.read(largo) if largo else b""

    # -- GET
    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        params = {k: v[-1] for k, v in urllib.parse.parse_qs(url.query).items()}

        if url.path == "/manifest.webmanifest":
            negocio = CFG.get("negocio", "Carnicería")
            return self.enviar(200, json.dumps({
                "id": "/pedidos", "name": f"Pedidos {negocio}", "short_name": "Pedidos",
                "start_url": "/pedidos", "scope": "/", "display": "standalone",
                "background_color": "#f4f1ee", "theme_color": "#8b1e1e", "lang": "es",
                "icons": [{"src": "/icono-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                          {"src": "/icono-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"}]},
                ensure_ascii=False), "application/manifest+json; charset=utf-8")
        if url.path == "/sw.js":
            return self.enviar(200, "self.addEventListener('install',e=>self.skipWaiting());"
                                    "self.addEventListener('activate',e=>self.clients.claim());"
                                    "self.addEventListener('fetch',e=>{});", "application/javascript; charset=utf-8")
        if url.path in ("/logo.png", "/favicon.ico", "/icono-192.png", "/icono-512.png"):
            ruta = os.path.join(BASE, "icono.ico" if url.path == "/favicon.ico" else url.path.strip("/"))
            if os.path.exists(ruta):
                with open(ruta, "rb") as f:
                    return self.enviar(200, f.read(), "image/png" if ruta.endswith(".png") else "image/x-icon",
                                       {"Cache-Control": "max-age=86400"})
            return self.enviar(404, "", "text/plain")

        if url.path == "/webhook":
            wa = CFG.get("whatsapp", {})
            if params.get("hub.mode") == "subscribe" and params.get("hub.verify_token") == wa.get("verify_token"):
                return self.enviar(200, params.get("hub.challenge", ""), "text/plain")
            return self.enviar(403, "No", "text/plain")

        if not self.autorizado():
            return
        if url.path in ("/", "/pedidos"):
            return self.enviar(200, html_lista(params))
        if url.path == "/editar":
            p = q("SELECT * FROM pedidos WHERE id=?", (params.get("id", "0"),), uno=True)
            return self.enviar(200, html_editar(p)) if p else self.redirigir("/pedidos")
        if url.path == "/nuevo":
            return self.enviar(200, html_editar(prellenar=params))
        if url.path == "/mensajes":
            return self.enviar(200, html_mensajes(params))
        if url.path == "/imprimir":
            ids = [int(i) for i in urllib.parse.parse_qs(url.query).get("id", []) if i.isdigit()]
            return self.enviar(200, html_imprimir(params, ids))
        if url.path == "/api/nuevos":
            desde = int(params.get("desde", "0")) if params.get("desde", "0").isdigit() else 0
            filas = q("SELECT * FROM pedidos WHERE origen='whatsapp' AND id>? ORDER BY id LIMIT 20", (desde,))
            ultimo = q("SELECT COALESCE(MAX(id),0) m FROM pedidos WHERE origen='whatsapp'", uno=True)["m"]
            nuevos = [{"id": p["id"], "nombre": p["nombre"], "cuando": linea_recogida(p["fecha"], p["dia_texto"]),
                       "pedido": ", ".join(lineas_pedido(p["pedido"]))[:120]} for p in filas]
            desde_msg = int(params["desde_msg"]) if params.get("desde_msg", "").isdigit() else None
            ultimo_msg = q("SELECT COALESCE(MAX(id),0) m FROM mensajes WHERE consulta=1", uno=True)["m"]
            consultas = []
            if desde_msg is not None:
                consultas = [{"id": m["id"], "telefono": m["telefono"], "nombre": nombre_cliente(m["telefono"]) or tel_legible(m["telefono"]),
                              "texto": m["texto"][:150], "llamar": quiere_llamada(m["telefono"]),
                              "tel": tel_legible(m["telefono"])}
                             for m in q("SELECT * FROM mensajes WHERE consulta=1 AND id>? ORDER BY id LIMIT 30", (desde_msg,))]
            nivel, problemas = estado_sistema()
            return self.enviar(200, json.dumps({"estado": nivel, "problemas": problemas,
                                                "ultimo": ultimo, "nuevos": nuevos, "ultimo_msg": ultimo_msg,
                                                "consultas": consultas, "consultas_pendientes": consultas_pendientes()},
                                               ensure_ascii=False), "application/json; charset=utf-8")
        if url.path == "/simulador":
            return self.enviar(200, html_simulador())
        self.enviar(404, pagina("No encontrado", "<p>Página no encontrada.</p>"))

    # -- POST
    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        crudo = self.leer_cuerpo()

        if url.path == "/webhook":
            secreto = CFG.get("whatsapp", {}).get("app_secret", "")
            if secreto:
                firma = "sha256=" + hmac.new(secreto.encode(), crudo, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(firma, self.headers.get("X-Hub-Signature-256", "")):
                    return self.enviar(403, "Firma incorrecta", "text/plain")
            self.enviar(200, "OK", "text/plain")
            try:
                datos = json.loads(crudo or b"{}")
            except ValueError:
                return
            threading.Thread(target=self._webhook_seguro, args=(datos,), daemon=True).start()
            return

        if not self.autorizado():
            return
        origen = self.headers.get("Origin")
        if origen and urllib.parse.urlparse(origen).netloc != self.headers.get("Host"):
            return self.enviar(403, "Origen no permitido")

        if url.path == "/sim":
            d = json.loads(crudo or b"{}")
            tel = re.sub(r"\D", "", str(d.get("tel", ""))) or "34600000001"
            if d.get("reiniciar"):
                ex("DELETE FROM conversaciones WHERE telefono=?", (tel,))
                return self.enviar(200, "[]", "application/json; charset=utf-8")
            if d.get("recoger"):
                filas = q("SELECT id, texto FROM sim_salida WHERE telefono=? AND leido=0 ORDER BY id", (tel,))
                if filas:
                    ex(f"UPDATE sim_salida SET leido=1 WHERE id IN ({','.join(str(r['id']) for r in filas)})")
                return self.enviar(200, json.dumps([msg(r["texto"]) for r in filas], ensure_ascii=False), "application/json; charset=utf-8")
            texto = str(d.get("texto", ""))
            marcar_mensaje_cliente(tel)
            return self.enviar(200, json.dumps(responder(tel, texto, "", "text"), ensure_ascii=False), "application/json; charset=utf-8")

        f = {k: v[-1] for k, v in urllib.parse.parse_qs(crudo.decode("utf-8"), keep_blank_values=True).items()}
        if url.path == "/guardar":
            estado = f.get("estado") if f.get("estado") in ESTADOS else "pendiente"
            fecha = resolver_dia(f.get("fecha", ""))
            valores = (f.get("nombre", "").strip(), f.get("telefono", "").strip(), fecha,
                       f.get("dia_texto", "").strip(), f.get("pedido", "").strip(),
                       f.get("notas", "").strip(), estado, importe_bonito(f.get("importe", "")) or "", ahora())
            if f.get("id", "").isdigit():
                ex("""UPDATE pedidos SET nombre=?,telefono=?,fecha=?,dia_texto=?,pedido=?,notas=?,estado=?,importe=?,modificado=?
                      WHERE id=?""", valores + (int(f["id"]),))
            else:
                ex("""INSERT INTO pedidos(nombre,telefono,fecha,dia_texto,pedido,notas,estado,importe,modificado,origen,creado)
                      VALUES(?,?,?,?,?,?,?,?,?,'manual',?)""", valores + (ahora(),))
            return self.redirigir("/pedidos")
        if url.path == "/borrar-datos":
            tel = re.sub(r"\D", "", f.get("tel", ""))
            if tel:
                borrar_datos_cliente(tel)
            return self.redirigir(con_aviso("/mensajes", "✅ Datos del cliente borrados."))
        if url.path == "/llamado":
            tel = re.sub(r"\D", "", f.get("tel", ""))
            marcar_llamada(tel, "")
            ex("UPDATE mensajes SET resuelto=1 WHERE telefono=? AND consulta=1", (tel,))
            registrar(tel, "tienda", "📞 Llamada hecha desde la tienda")
            return self.redirigir("/mensajes?tel=" + tel)
        if url.path in ("/responder", "/resolver", "/reactivar"):
            tel = re.sub(r"\D", "", f.get("tel", ""))
            destino = "/mensajes?tel=" + tel
            if url.path == "/responder":
                ok, motivo = responder_desde_tienda(tel, f.get("texto", ""), f.get("firma", ""))
                return self.redirigir(destino if ok else con_aviso(destino, "⚠️ No se ha enviado: " + motivo))
            if url.path == "/resolver":
                ex("UPDATE mensajes SET resuelto=1 WHERE telefono=? AND consulta=1", (tel,))
                marcar_llamada(tel, "")
            else:
                c = cargar_conv(tel)
                c.update(pausa_hasta="", estado="libre")
                guardar_conv(c)
            return self.redirigir(destino)
        if url.path == "/listo" and f.get("id", "").isdigit():
            return self.redirigir(con_aviso(self.headers.get("Referer") or "/pedidos",
                                            marcar_listo(int(f["id"]), f.get("importe", ""))))
        if url.path == "/confirmar":
            ids = [int(i) for i in urllib.parse.parse_qs(crudo.decode("utf-8")).get("id", []) if i.isdigit()]
            resultado = confirmar_pedidos(ids) or "No se ha marcado ningún pedido."
            return self.redirigir(con_aviso(self.headers.get("Referer"), resultado))
        if url.path == "/accion" and f.get("id", "").isdigit():
            pid, accion = int(f["id"]), f.get("accion")
            if accion == "confirmar":
                return self.redirigir(con_aviso(self.headers.get("Referer"), confirmar_pedidos([pid])))
            if accion == "avisado_manual":
                ex("UPDATE pedidos SET avisado=? WHERE id=?", (ahora(), pid))
                return self.redirigir(con_aviso(self.headers.get("Referer"), f"✅ Pedido Nº {pid} marcado como avisado."))
            if accion == "borrar":
                ex("DELETE FROM pedidos WHERE id=?", (pid,))
                return self.redirigir("/pedidos")
            if accion in ESTADOS:
                ex("UPDATE pedidos SET estado=?, modificado=? WHERE id=?", (accion, ahora(), pid))
            return self.redirigir(self.headers.get("Referer") or "/pedidos")
        self.enviar(404, "No encontrado")

    def _webhook_seguro(self, datos):
        try:
            procesar_webhook(datos)
        except Exception:
            traceback.print_exc()


# ---------------------------------------------------------------- arranque

ES_WINDOWS = os.name == "nt"
SIN_VENTANA = 0x08000000 if ES_WINDOWS else 0          # CREATE_NO_WINDOW
LOG_PATH = os.path.join(BASE, "bot.log")


def servidor_activo(puerto):
    try:
        with socket.create_connection(("127.0.0.1", puerto), timeout=1):
            return True
    except OSError:
        return False


def arrancar_ngrok(puerto):
    """Si en config.json hay un dominio de ngrok, lo arranca (oculto) si no está ya funcionando."""
    ng = CFG.get("ngrok", {})
    if not ng.get("dominio"):
        return
    try:
        urllib.request.urlopen("http://127.0.0.1:4040/api/tunnels", timeout=2).read()
        return                                          # ya está funcionando
    except Exception:
        pass
    programa = ng.get("programa") or "ngrok"
    if not os.path.isabs(programa) and os.path.exists(os.path.join(BASE, programa + (".exe" if ES_WINDOWS else ""))):
        programa = os.path.join(BASE, programa)
    try:
        subprocess.Popen([programa, "http", f"--url={ng['dominio']}", str(puerto)], cwd=BASE,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
        print(f"🌐 ngrok arrancado: https://{ng['dominio']}/webhook")
    except Exception as e:
        print(f"⚠️  No he podido arrancar ngrok ({e}). Mira el LEEME, apartado 4.3.")


def arrancar_oculto(puerto):
    """Arranca el servidor en segundo plano, sin ventana, y espera a que responda."""
    exe = sys.executable
    if ES_WINDOWS and exe.lower().endswith("python.exe") and os.path.exists(exe[:-10] + "pythonw.exe"):
        exe = exe[:-10] + "pythonw.exe"
    log = open(LOG_PATH, "a", encoding="utf-8")
    entorno = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    opciones = {"creationflags": SIN_VENTANA | 0x00000200} if ES_WINDOWS else {"start_new_session": True}
    subprocess.Popen([exe, os.path.abspath(__file__), "--servidor"], cwd=BASE, stdout=log, stderr=log,
                     stdin=subprocess.DEVNULL, env=entorno, **opciones)
    for _ in range(40):
        if servidor_activo(puerto):
            return True
        threading.Event().wait(0.25)
    return False


def id_aplicacion(origen):
    """Identificador que Edge/Chrome da a la aplicación instalada (mismo cálculo que el navegador)."""
    h = hashlib.sha256(f"{origen}/pedidos".encode()).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in h)


def perfiles_edge():
    local = os.environ.get("LOCALAPPDATA", BASE)
    return [(os.path.join(local, "PedidosCarniceria"), "Default"),
            (os.path.join(local, "Microsoft", "Edge", "User Data"), "Default")]


def abrir_panel(url, instalar=False):
    """Abre el panel: la aplicación instalada si existe; si no, una ventana de Edge.
    Con instalar=True abre una ventana normal de Edge para poder instalar la aplicación."""
    if ES_WINDOWS:
        perfil = os.path.join(os.environ.get("LOCALAPPDATA", BASE), "PedidosCarniceria")
        origen = re.match(r"https?://[^/]+", url).group(0)
        if instalar:
            subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--user-data-dir={perfil}", "--no-first-run", url],
                             creationflags=SIN_VENTANA)
            return
        app = id_aplicacion(origen)
        for datos, perfil_dir in perfiles_edge():
            if os.path.isdir(os.path.join(datos, perfil_dir, "Web Applications", "Manifest Resources", app)):
                subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--user-data-dir={datos}",
                                  f"--profile-directory={perfil_dir}", f"--app-id={app}"], creationflags=SIN_VENTANA)
                return
        try:
            subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--app={url}", f"--user-data-dir={perfil}",
                              "--autoplay-policy=no-user-gesture-required", "--no-first-run"],
                             creationflags=SIN_VENTANA)
            return
        except Exception:
            pass
    import webbrowser
    webbrowser.open(url)


def arrancar_avisador():
    """Avisos de Windows de pedidos nuevos (avisador.ps1). Si ya está funcionando, el nuevo se cierra solo."""
    script = os.path.join(BASE, "avisador.ps1")
    if not ES_WINDOWS or not os.path.exists(script):
        return
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
                          "-File", script, "-Servidor", "localhost"], cwd=BASE, creationflags=SIN_VENTANA,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("No he podido arrancar el avisador:", e)


def aviso_windows(texto):
    if ES_WINDOWS:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, texto, "Pedidos", 0x30)
            return
        except Exception:
            pass
    print(texto)


def url_publica():
    dominio = CFG.get("ngrok", {}).get("dominio") or CFG.get("url_publica", "")
    dominio = re.sub(r"^https?://", "", dominio).strip("/")
    return f"https://{dominio}" if dominio else ""


def comprobar_conexion():
    """Prueba que Meta pueda llegar al bot: llama a nuestra propia dirección pública de internet."""
    base = url_publica()
    if not base:
        ESTADO["conexion"] = "sin_url"
    else:
        reto = str(int(datetime.now().timestamp()))
        url = (f"{base}/webhook?hub.mode=subscribe&hub.challenge={reto}&hub.verify_token="
               + urllib.parse.quote(CFG.get("whatsapp", {}).get("verify_token", "")))
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "carniceria-bot",
                                                                            "ngrok-skip-browser-warning": "1"}), timeout=15)
            ok = r.read().decode(errors="replace").strip() == reto
            if not ok and CFG.get("ngrok", {}).get("dominio"):
                arrancar_ngrok(int(CFG.get("puerto", 8080)))
            ESTADO["conexion"] = "ok" if ok else "mal"
        except Exception:
            ESTADO["conexion"] = "mal"
            if CFG.get("ngrok", {}).get("dominio"):
                arrancar_ngrok(int(CFG.get("puerto", 8080)))      # por si ngrok se ha cerrado: lo vuelve a abrir
    ESTADO["comprobado"] = ahora()


def estado_sistema():
    """('ok' | 'aviso' | 'error', [textos]) para el indicador del panel y el avisador."""
    problemas, nivel = [], "ok"
    if not whatsapp_conectado():
        return "aviso", ["Modo pruebas: WhatsApp todavía no está conectado (solo funciona el simulador)."]
    if ESTADO["error_whatsapp"]:
        nivel = "error"
        problemas.append(f"{ESTADO['error_whatsapp']} ({hora_corta(ESTADO['error_hora'])})")
    if ESTADO["conexion"] == "mal":
        nivel = "error"
        problemas.append("Meta no puede llegar al bot: revisa internet y ngrok. Los mensajes de los clientes no están entrando.")
    elif ESTADO["conexion"] == "sin_url":
        nivel = nivel if nivel == "error" else "aviso"
        problemas.append("No se puede comprobar la conexión: pon tu dominio de ngrok en config.json.")
    return nivel, problemas


def borrar_antiguos():
    """Protección de datos: borra conversaciones antiguas (y, si se configura, los datos de pedidos viejos)."""
    dias = int(CFG.get("borrar_conversaciones_tras_dias", 365) or 0)
    if dias > 0:
        limite = (datetime.now() - timedelta(days=dias)).isoformat()
        ex("DELETE FROM mensajes WHERE creado < ?", (limite,))
        ex("DELETE FROM conversaciones WHERE COALESCE(ultimo_cliente, actualizado, '') < ?", (limite,))
    dias_p = int(CFG.get("borrar_datos_pedidos_tras_dias", 0) or 0)
    if dias_p > 0:
        limite = (datetime.now() - timedelta(days=dias_p)).isoformat()
        ex("""UPDATE pedidos SET nombre='(datos borrados)', telefono='', mensaje='', notas=''
              WHERE estado IN ('entregado','anulado') AND COALESCE(modificado, creado, '') < ?
              AND nombre != '(datos borrados)'""", (limite,))
    ex("DELETE FROM procesados WHERE creado < ?", ((datetime.now() - timedelta(days=30)).isoformat(),))
    ex("DELETE FROM sim_salida WHERE leido=1")


def borrar_datos_cliente(tel):
    """Borra todo lo de un cliente: conversación y sus datos en los pedidos."""
    try:
        responder_desde_tienda(tel, texto_cfg("datos_borrados"))   # se lo confirmamos (si se puede)
    except Exception:
        pass
    variantes = {tel, tel[2:] if tel.startswith(CFG.get("prefijo_pais", "34")) else tel}
    for t in variantes:
        ex("DELETE FROM mensajes WHERE telefono=?", (t,))
        ex("DELETE FROM conversaciones WHERE telefono=?", (t,))
        ex("DELETE FROM sim_salida WHERE telefono=?", (t,))
    for p in q("SELECT id, telefono FROM pedidos WHERE telefono != ''"):
        if tel_completo(p["telefono"]) == tel:
            ex("UPDATE pedidos SET nombre='(datos borrados)', telefono='', mensaje='' WHERE id=?", (p["id"],))


def vigilante():
    """Cada 5 minutos: comprueba la conexión y borra datos antiguos (una vez al día)."""
    ultimo_borrado = ""
    while True:
        try:
            if whatsapp_conectado():
                comprobar_conexion()
            hoy = date.today().isoformat()
            if ultimo_borrado != hoy:
                borrar_antiguos()
                ultimo_borrado = hoy
        except Exception:
            traceback.print_exc()
        threading.Event().wait(300)


def servidor():
    init_db()
    puerto = int(CFG.get("puerto", 8080))
    if servidor_activo(puerto):
        print(f"El bot ya está funcionando en este ordenador: http://localhost:{puerto}/pedidos")
        return
    if CFG.get("panel_clave") in ("", "cambia-esta-clave"):
        print("⚠️  Cambia 'panel_clave' en config.json antes de usarlo de verdad.")
    if not CFG.get("whatsapp", {}).get("token"):
        print("ℹ️  WhatsApp aún no está conectado: puedes probar con el simulador.")
    arrancar_ngrok(puerto)
    threading.Timer(20, lambda: threading.Thread(target=vigilante, daemon=True).start()).start()
    print(f"✅ Funcionando ({datetime.now():%d/%m %H:%M}). Panel:  http://localhost:{puerto}/pedidos")
    print(f"   Desde los otros ordenadores:  http://{socket.gethostname()}:{puerto}/pedidos")
    print(f"   Simulador para probar el bot: http://localhost:{puerto}/simulador")
    print("   (Para pararlo pulsa Ctrl+C)")
    try:
        ThreadingHTTPServer(("0.0.0.0", puerto), Servidor).serve_forever()
    except KeyboardInterrupt:
        print("\nParado.")


def main():
    puerto = int(CFG.get("puerto", 8080))
    if "--abrir" in sys.argv:
        # Lo que hace el acceso directo del escritorio: arranca el bot (si hace falta) y abre el panel.
        if not servidor_activo(puerto) and not arrancar_oculto(puerto):
            aviso_windows("No he podido arrancar el bot de pedidos.\nMira el archivo bot.log de la carpeta del programa.")
            return
        arrancar_avisador()
        if "--sin-panel" not in sys.argv:
            abrir_panel(f"http://localhost:{puerto}/pedidos", instalar="--instalar-app" in sys.argv)
        return
    servidor()


if __name__ == "__main__":
    main()
