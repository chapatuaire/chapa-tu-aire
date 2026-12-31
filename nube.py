"""Una revision en GitHub Actions: lee las tiendas, manda correos y deja la pagina lista en publico/.

Registro: la gente pone su correo en la pagina y registro/registro.gs manda "Registro web: su@correo" al Gmail del
proyecto. Tambien vale escribirle con el asunto "Alertas". Se sale con "Baja". A todos se les avisa de cualquier aire. El buzon es la unica lista: no se guarda ningun correo en el repositorio.

DESTINATARIOS: fijos, una persona por linea. Los filtros son opcionales:
    yo@gmail.com
    ana@gmail.com; marca=LG,Samsung; btu=12000,18000; tecnologia=Inverter; max=3000
Los registros de GitHub son publicos: aqui nunca se imprime un correo.
"""
import email, email.policy, imaplib, json, os, re, shutil, smtplib, sys, time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from html import escape
from pathlib import Path

import tracker
from nota import INSTALACION, SIN_NOTA
from tracker import normal, precios

URL = os.getenv("PAGINA", "").rstrip("/")
FILTROS = {"marca", "btu", "tecnologia", "formato", "funcion", "tienda", "max"}
YO = os.getenv("SMTP_USER", "").strip().lower()
CLAVE = re.sub(r"\s", "", os.getenv("SMTP_PASS", ""))
BAJA = f"mailto:{YO}?subject=Baja"
MAX_SUSCRITOS, HECHO = 80, "Procesado"
CORREO = r"[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+"


def leer_filtros(partes):
    """["marca=LG,Samsung", "max=3000"] -> (filtros, hubo_error)"""
    filtros, mal = {}, False
    for x in filter(None, (p.strip() for p in partes)):
        k, _, v = x.partition("=")
        k = normal(k.strip())
        if k in ("btu", "max"):
            v = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", v)      # 12,000 es un solo numero
        valores = [normal(y.strip()) for y in v.split(",") if y.strip()]
        if k in ("btu", "max"):
            valores = [re.sub(r"\D", "", y) for y in valores]
        if k not in FILTROS or not valores or not all(valores):
            mal = True
        else:
            filtros[k] = valores
    return filtros, mal


def destinatarios(texto):
    res = {}
    for n, l in enumerate(texto.splitlines(), 1):
        if not l.strip():
            continue
        correo, *resto = l.split(";")
        filtros, mal = leer_filtros(resto)
        if mal or not re.fullmatch(CORREO, correo.strip()):
            print(f"::warning::DESTINATARIOS: la linea {n} esta mal escrita y se ignora")
        else:
            res[correo.strip().lower()] = filtros
    return res


def autentico(m, correo):
    """Gmail anota arriba del todo si el remitente es quien dice ser."""
    r = str(m.get("Authentication-Results") or "").lower()
    dominio = re.escape(correo.split("@")[1])
    return r.strip().startswith("mx.google.com") and (
        "dmarc=pass" in r or bool(re.search(r"dkim=pass header\.i=@" + dominio + r"\b", r)))


def pedidos():
    """Lee el buzon. Devuelve [(uid, correo, {} o None si es baja, ya_atendido)] del mas viejo al mas nuevo."""
    res = []
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=40) as c:
        c.login(YO, CLAVE)
        c.create(HECHO)
        todos = next((l.decode() for l in c.list()[1] if l and b"\\All" in l), None)
        c.select(re.search(r'("[^"]*"|\S+)$', todos).group(1) if todos else "INBOX")
        uids = c.uid("SEARCH", "X-GM-RAW", '"{(subject:(alertas OR baja) -in:sent) subject:(registro web)} newer_than:400d"')[1][0].split()
        for u in uids[-1000:]:
            d = c.uid("FETCH", u, "(X-GM-LABELS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT AUTO-SUBMITTED AUTHENTICATION-RESULTS)])")[1]
            if not d or not isinstance(d[0], tuple):
                continue
            m = email.message_from_bytes(d[0][1], policy=email.policy.default)
            correo = parseaddr(str(m["From"] or ""))[1].strip().lower()
            asunto = " ".join(str(m["Subject"] or "").split())
            w = re.fullmatch(r"registro web: (\S+)", asunto, re.I)
            if w and correo == YO and re.fullmatch(CORREO, w.group(1)) and w.group(1).lower() != YO:
                res.append((u, w.group(1).lower(), {}, HECHO.encode() in d[0][0]))
                continue
            p = re.fullmatch(r"(alertas|baja)\s*(?::\s*(.*?))?\s*\.?", asunto, re.I)
            if (not p or correo == YO or not re.fullmatch(CORREO, correo) or not autentico(m, correo)
                    or str(m["Auto-Submitted"] or "no").lower() != "no" or re.match(r"(no-?reply|mailer-daemon)", correo)):
                continue
            filtros = None if p.group(1).lower() == "baja" else {}
            res.append((u, correo, filtros, HECHO.encode() in d[0][0]))
    return res


def marcar(uids):
    with imaplib.IMAP4_SSL("imap.gmail.com", timeout=40) as c:
        c.login(YO, CLAVE)
        todos = next((l.decode() for l in c.list()[1] if l and b"\\All" in l), None)
        c.select(re.search(r'("[^"]*"|\S+)$', todos).group(1) if todos else "INBOX")
        for u in uids:
            c.uid("STORE", u, "+X-GM-LABELS", f"({HECHO})")


def lista():
    """Fijos + registrados - bajas. Tambien devuelve lo que falta confirmar."""
    gente, nuevos = destinatarios(os.getenv("DESTINATARIOS", "")), {}
    fijos = len(gente)
    for u, correo, filtros, hecho in pedidos():
        if filtros is None:
            gente.pop(correo, None)
        elif correo in gente or len(gente) < fijos + MAX_SUSCRITOS:
            gente[correo] = filtros
        else:
            print("::warning::se lleno el cupo de registrados")
            continue
        if not hecho:
            nuevos.setdefault(correo, []).append(u)
    return gente, nuevos


def resumen(f):
    if not f:
        return "cualquier aire acondicionado"
    return ", ".join(f"hasta S/ {int(v[0]):,}" if k == "max" else " o ".join(
        f"{int(y):,} BTU" if k == "btu" else y.upper() if len(y) <= 3 else y.capitalize() for y in v) for k, v in f.items())


def confirmacion(f, hay):
    if f is None:
        t = "Ya no te enviaremos alertas. Si cambias de idea, regístrate otra vez desde la página."
        return "Chapa tu aire: ya no recibirás alertas", f"{t}\n{URL}", pagina_correo(
            f'<p style="padding:20px 0;margin:0;font-size:14px">{t}</p>', "LISTO, TE DIMOS DE BAJA", baja=False)
    ahora = [x for x in hay if coincide(f, x[1])][:10]
    t = (f"Te escribimos apenas se abra stock o baje de precio: {resumen(f)}." if f else
         "Te escribimos apenas cualquier aire acondicionado tenga stock o baje de precio.")
    t += (" Si este correo te llegó a spam, márcalo como «No es spam» para que los próximos entren a tu bandeja.")
    t2 = "Esto es lo que hay ahora:" if ahora else "Ahora mismo no hay ninguno con stock."
    return "Chapa tu aire: tus alertas están activas", f"{t}\n{t2}\n\n" + "\n\n".join(
        f"{o['producto']}\n{o['tienda']}, {precios(o)}\n{o['url']}" for _, o, _ in ahora), pagina_correo(
        f'<p style="padding:20px 0 0;margin:0;font-size:14px;line-height:1.5">{escape(t)}<br>{t2}</p>'
        + "".join(tarjeta(*x) for x in ahora), "TUS ALERTAS ESTÁN ACTIVAS")


def coincide(f, o):
    for k, v in f.items():
        if k == "max":
            if not o["precio"] or o["precio"] > int(v[0]):
                return False
        elif normal(str(o.get(k) or "")) not in v:
            return False
    return True


def tarjeta(tipo, o, antes):
    """Un producto en el correo: foto, precio y boton que abre la tienda."""
    e = lambda x: escape(str(x), quote=True)
    link = o["url"] if o["url"].startswith("https://") else URL
    foto = (f'<a href="{e(link)}"><img src="{e(o["foto"])}" width="110" alt="" style="display:block;border:0;'
            '"></a>') if o.get("foto", "").startswith("https://") else ""
    dato = " · ".join(x for x in (f"{o['btu']:,} BTU" if o.get("btu") else "", o.get("tecnologia"),
                                  o.get("funcion")) if x)
    p = o.get("promo")
    lista = (f' <span style="color:#4a5c6a;font-size:13px;font-weight:400;text-decoration:line-through">'
             f'S/ {o["antes"]:,.2f}</span>' if o.get("antes") else "")
    promo = (f'<div style="font-size:14px;margin:5px 0"><b style="font-weight:600">S/ {p["precio"]:,.2f}</b> con {e(p["tipo"])}'
             f'<br><span style="color:#4a5c6a;font-size:12px">Ahorras S/ {o["precio"] - p["precio"]:,.2f}</span></div>' if p else
             f'<div style="color:#4a5c6a;font-size:12px;margin:2px 0">Oferta de la tienda para todos, '
             f'{round(100 - 100 * o["precio"] / o["antes"])}% menos</div>' if o.get("antes") and o["precio"] <= o["antes"] * .99 else "")
    i = INSTALACION.get(o.get("formato"))
    inst = (f'<div style="color:#4a5c6a;font-size:12px;margin:3px 0">Instalación aparte: S/ {i[0]:,} a S/ {i[1]:,}</div>' if i else
            '<div style="color:#4a5c6a;font-size:12px;margin:3px 0">Instalación aparte: pide cotización</div>' if i == [] else "")
    n = o.get("nota")
    est = lambda v, w: (f'<img src="{URL}/puntaje-{int(v * 2 + .5) * 5:02d}.png" width="{w}" height="{round(w * 17 / 105)}" '
                        f'alt="{v} de 5 estrellas" style="vertical-align:middle;border:0">')
    nota = (f'<div style="margin:14px 0 18px">{est(n["total"] or n["equipo"], 130)}'
            f'<b style="font-weight:600;font-size:15px;vertical-align:middle;margin-left:10px">{n["total"] or n["equipo"]}</b>'
            f'<div style="font-size:14px;font-weight:600;margin-top:8px">{e(n["veredicto"])}</div>'
            f'<div style="color:#4a5c6a;font-size:13px;line-height:1.5;margin:2px 0 10px">{e(n["frase"])}</div>'
            '<table role="presentation" cellpadding="0" cellspacing="0" style="font-size:13px;color:#4a5c6a">'
            + "".join(f'<tr><td style="padding:6px 18px 6px 0">{t}</td><td style="padding:6px 0">{est(v, 105)}</td></tr>'
                      for t, v in (("Equipo", n["equipo"]), ("Precio", n["precio"])) if n["total"])
            + '</table></div>' if n else
            f'<div style="color:#4a5c6a;font-size:12px;margin:10px 0 16px">{e(SIN_NOTA)}.</div>')
    aviso = f"Disponible en {e(o['tienda'])}" if tipo == "stock" else f"Bajó de S/ {antes:,.2f} en {e(o['tienda'])}"
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="'
            f'border-bottom:1px solid #ccd0cf"><tr>'
            + (f'<td width="110" valign="top" style="padding:22px 18px 22px 0">{foto}</td>' if foto else "")
            + f'<td valign="top" style="padding:22px 0"><div style="color:#4a5c6a;font-size:12px">{aviso}</div>'
            f'<div style="font-size:14px;line-height:1.4;font-weight:500;margin:3px 0 6px">{e(o["producto"])}</div>'
            f'<div style="font-size:17px;font-weight:600">S/ {o["precio"]:,.2f}{lista}</div>{promo}{inst}'
            f'<div style="color:#4a5c6a;font-size:12px;margin:2px 0 {10 if nota else 14}px">{e(dato)}</div>{nota}'
            f'<a href="{e(link)}" style="display:inline-block;background:#253745;color:#fff;text-decoration:none;'
            f'font-weight:500;font-size:14px;padding:10px 20px;border-radius:99px;white-space:nowrap">Ver en {e(o["tienda"])}</a></td></tr></table>')


def pagina_correo(cuerpo, titulo="SE ABRIÓ STOCK", baja=True):
    return ('<!DOCTYPE html><html lang="es"><head><meta name="viewport" content="width=device-width"><style>'
            # Sin letra remota: Gmail no la carga y suma puntos para spam. Usa la primera de la lista que tenga.
            "body,table,td,a,h1{font-family:Onest,'Google Sans',Roboto,'Helvetica Neue',Arial,sans-serif}</style></head>"
            '<body style="margin:0;background:#fff;color:#06141b;'
            "font-family:Onest,'Google Sans',Roboto,'Helvetica Neue',Arial,sans-serif\">"
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'bgcolor="#11212d" style="background:#11212d"><tr><td>'
            '<div style="max-width:560px;margin:auto;padding:22px 16px 24px;color:#ccd0cf">'
            '<div style="font-weight:500;font-size:12px;letter-spacing:.03em;margin-bottom:22px">'
            + (f'<img src="{URL}/icono-correo.png" width="30" height="30" alt="" style="vertical-align:middle;'
               'margin-right:10px;border:0">' if URL.startswith("https://") else "") + 'CHAPA TU AIRE</div>'
            f'<h1 style="font-size:22px;line-height:1.2;font-weight:600;margin:0;color:#fff">{titulo}</h1></div></td></tr></table>'
            '<div style="max-width:560px;margin:auto;padding:0 16px 24px">'
            f'{cuerpo}<p style="color:#4a5c6a;font-size:11px;line-height:1.6;padding-top:16px;margin:0">'
            + ('Las estrellas salen de los datos que publican las tiendas, no de una prueba de laboratorio.<br>'
               if "/puntaje-" in cuerpo else "") + f'El stock puede acabarse en minutos y el precio final lo '
            f'pone la tienda.<br><a href="{URL}" style="color:#4a5c6a">Ver todo el stock</a>'
            + (f' · <a href="{BAJA}" style="color:#4a5c6a">Dejar de recibirlos</a>' if baja else "")
            + '</p></div></body></html>')


def mensaje(suyos):
    stock = [x for x in suyos if x[0] == "stock"]
    lote = stock or suyos
    titulo, o = "SE ABRIÓ STOCK" if stock else "BAJÓ DE PRECIO", lote[0][1]
    corto = f"{o['marca']} {o['btu']:,} BTU" if o.get("marca") and o.get("btu") else o["producto"][:60]
    asunto = titulo + ": " + (f"{corto} en {o['tienda']}, S/ {o['precio']:,.2f}" if len(lote) == 1 else f"{len(lote)} aires")
    orden = (stock + [x for x in suyos if x[0] != "stock"])[:20]
    texto = "\n\n".join(("SE ABRIÓ STOCK" if t == "stock" else f"BAJÓ de S/ {a:,.2f}")
                        + f" en {x['tienda']}\n{x['producto']}\n{precios(x)}\n{x['url']}" for t, x, a in orden)
    return " ".join(asunto.split()), texto, pagina_correo("".join(tarjeta(*x) for x in orden), titulo)


def enviar(cola):
    """Manda cada correo por separado. Devuelve cuantos salieron."""
    if not (YO and CLAVE):
        raise RuntimeError("faltan los secretos SMTP_USER y SMTP_PASS")
    salieron = 0
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
        s.starttls()
        s.login(YO, CLAVE)
        while cola:
            para, (asunto, texto, html) = cola[0]
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = f"Chapa tu aire <{YO}>", para, asunto
            m["Reply-To"], m["Date"], m["Message-ID"] = YO, formatdate(), make_msgid(domain="gmail.com")
            m["List-Unsubscribe"], m["Auto-Submitted"] = f"<{BAJA}>", "auto-generated"
            m.set_content(texto + f"\n\n---\nVer todo el stock: {URL}\nPara dejar de recibirlos, escribe a {YO} con el asunto: Baja")
            m.add_alternative(html, subtype="html")
            try:
                s.send_message(m)
                salieron += 1
            except smtplib.SMTPResponseException as e:
                print(f"::warning::un correo no salio (codigo {e.smtp_code})")
            except smtplib.SMTPRecipientsRefused:
                print("::warning::Gmail rechazo una direccion")
            cola.pop(0)                         # si se corta la conexion, el reintento sigue desde aqui
    return salieron


def con_reintentos(cola):
    """Si Gmail falla del todo, corta la corrida: el estado no se guarda y la siguiente vuelve a avisar."""
    total = len(cola)
    for intento in range(3):
        try:
            print(f"{enviar(cola)} de {total} correos enviados")
            return
        except smtplib.SMTPAuthenticationError:
            sys.exit("::error::Gmail rechazo la clave. Revisa SMTP_USER y SMTP_PASS")
        except (OSError, smtplib.SMTPException) as e:
            print("correo:", type(e).__name__)
            if intento == 2:
                sys.exit("::error::no se pudo enviar el correo")
            time.sleep(15 * (intento + 1))
        except RuntimeError as e:
            sys.exit(f"::error::{e}")


def main():
    primera = not tracker.DATOS.exists()
    avisos = [a for a in tracker.revisar() if a[0] == "stock" or a[1]["precio"] <= a[2] * 0.95]
    d = tracker.cargar()
    for t, est in d["tiendas"].items():
        if est != "ok":
            print(f"::warning::{t}: {est}")
    hay = sorted((("stock", o, None) for o in d["ofertas"].values() if o["disponible"]), key=lambda x: x[1]["precio"])
    for intento in range(3):
        try:
            gente, nuevos = lista()
            break
        except (OSError, imaplib.IMAP4.error) as e:
            print("buzon:", type(e).__name__)
            time.sleep(10)
    else:
        if avisos:                              # sin la lista completa no se avisa: lo repite la siguiente corrida
            sys.exit("::error::no se pudo leer el buzon")
        print("::warning::no se pudo leer el buzon")
        gente, nuevos = destinatarios(os.getenv("DESTINATARIOS", "")), {}
    print(f"{len(gente)} personas en la lista, {len(nuevos)} por confirmar")
    cola = []
    for para, f in gente.items():
        suyos = [a for a in avisos if coincide(f, a[1])]
        if suyos:
            cola.append((para, mensaje(suyos)))
    if gente and (primera or os.getenv("PRUEBA") == "si"):
        asunto = f"CHAPA TU AIRE está en vivo: {len(hay)} con stock ahora"
        cola.append((next(iter(gente)), (asunto, f"Tu página: {URL}\n\n" + "\n\n".join(
            f"{o['producto']}\n{o['tienda']}, {precios(o)}\n{o['url']}" for _, o, _ in hay[:20]),
            pagina_correo("".join(tarjeta(*x) for x in hay[:20]) or '<p style="padding:20px 0;margin:0">Ninguna tienda tiene stock propio ahora.</p>',
                          "YA ESTÁ EN VIVO"))))
    atender = list(nuevos.items())[:30]
    cola += [(c, confirmacion(gente.get(c), hay)) for c, _ in atender]
    if cola:
        con_reintentos(cola)
    if atender:
        try:
            marcar([u for _, us in atender for u in us])
        except (OSError, imaplib.IMAP4.error) as e:
            print("::warning::no se pudo marcar el buzon:", type(e).__name__)
    pub = Path("publico")
    shutil.rmtree(pub, ignore_errors=True)
    shutil.copytree("web", pub)
    p = pub / "index.html"
    p.write_text(p.read_text("utf-8").replace("__CORREO__", YO).replace("__URL__", URL.rstrip("/"))
                 .replace("__REGISTRO__", json.loads(tracker.CONFIG.read_text("utf-8")).get("registro", "")), "utf-8")
    shutil.copy(tracker.DATOS, pub / "datos.json")


if __name__ == "__main__":
    main()
