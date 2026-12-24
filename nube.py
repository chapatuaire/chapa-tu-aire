"""Una revision en GitHub Actions: lee las tiendas, manda correos y deja la pagina lista en publico/.

DESTINATARIOS: una persona por linea. Los filtros son opcionales:
    yo@gmail.com
    ana@gmail.com; marca=LG,Samsung; btu=12000,18000; tecnologia=Inverter; max=3000
Los registros de GitHub son publicos: aqui nunca se imprime un correo.
"""
import os, re, shutil, smtplib, sys, time
from email.message import EmailMessage
from html import escape
from pathlib import Path

import tracker
from tracker import normal

URL = os.getenv("PAGINA", "").rstrip("/")
FILTROS = {"marca", "btu", "tecnologia", "formato", "funcion", "tienda", "max"}


def destinatarios(texto):
    res = []
    for n, l in enumerate(texto.splitlines(), 1):
        if not l.strip():
            continue
        correo, *resto = [x.strip() for x in l.split(";")]
        filtros, mal = {}, not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", correo)
        for x in filter(None, resto):
            k, _, v = x.partition("=")
            k = normal(k.strip())
            if k in ("btu", "max"):
                v = re.sub(r"(?<=\d)[.,](?=\d{3}\b)", "", v)      # 12,000 es un solo numero
            valores = [normal(y.strip()) for y in v.split(",") if y.strip()]
            if k in ("btu", "max"):
                valores = [re.sub(r"\D", "", y) for y in valores]
            if k not in FILTROS or not all(valores) or not valores:
                mal = True
            filtros[k] = valores
        if mal:
            print(f"::warning::DESTINATARIOS: la linea {n} esta mal escrita y se ignora")
        else:
            res.append((correo, filtros))
    return res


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
    aviso = f"Disponible en {e(o['tienda'])}" if tipo == "stock" else f"Bajó de S/ {antes:,.2f} en {e(o['tienda'])}"
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="'
            f'border-bottom:1px solid #ccd0cf"><tr>'
            + (f'<td width="110" valign="top" style="padding:22px 18px 22px 0">{foto}</td>' if foto else "")
            + f'<td valign="top" style="padding:22px 0"><div style="color:#4a5c6a;font-size:12px">{aviso}</div>'
            f'<div style="font-size:14px;line-height:1.4;font-weight:500;margin:3px 0 6px">{e(o["producto"])}</div>'
            f'<div style="font-size:17px;font-weight:600">S/ {o["precio"]:,.2f}</div>'
            f'<div style="color:#4a5c6a;font-size:12px;margin:2px 0 14px">{e(dato)}</div>'
            f'<a href="{e(link)}" style="display:inline-block;background:#253745;color:#fff;text-decoration:none;'
            f'font-weight:500;font-size:14px;padding:10px 20px;border-radius:99px;white-space:nowrap">Ver en {e(o["tienda"])}</a></td></tr></table>')


def pagina_correo(cuerpo, titulo="SE ABRIÓ STOCK"):
    return ('<!DOCTYPE html><html lang="es"><head><meta name="viewport" content="width=device-width"><style>'
            f'@font-face{{font-family:Onest;src:url({URL}/onest.woff2) format("woff2");font-weight:100 900}}'
            # Gmail no carga letras propias: usa la primera de la lista que tenga.
            "body,table,td,a,h1{font-family:Onest,'Google Sans',Roboto,'Helvetica Neue',Arial,sans-serif}</style></head>"
            '<body style="margin:0;background:#fff;color:#06141b;'
            "font-family:Onest,'Google Sans',Roboto,'Helvetica Neue',Arial,sans-serif\">"
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            'bgcolor="#11212d" style="background:#11212d linear-gradient(165deg,#6d8294,#4a5c6a 22%,#253745 62%,#11212d)"><tr><td>'
            '<div style="max-width:560px;margin:auto;padding:22px 16px 24px;color:#ccd0cf">'
            '<div style="font-weight:500;font-size:12px;letter-spacing:.03em;margin-bottom:22px">'
            + (f'<img src="{URL}/icono-correo.png" width="30" height="30" alt="" style="vertical-align:middle;'
               'margin-right:10px;border:0">' if URL.startswith("https://") else "") + 'CHAPA TU AIRE</div>'
            f'<h1 style="font-size:22px;line-height:1.2;font-weight:600;margin:0;color:#fff">{titulo}</h1></div></td></tr></table>'
            '<div style="max-width:560px;margin:auto;padding:0 16px 24px">'
            f'{cuerpo}<p style="color:#4a5c6a;font-size:11px;line-height:1.6;padding-top:16px;margin:0">El stock puede acabarse en minutos y el precio final lo '
            f'pone la tienda.<br><a href="{URL}" style="color:#4a5c6a">Ver todo el stock</a> · '
            'Para dejar de recibirlos, responde este correo.</p></div></body></html>')


def mensaje(suyos):
    stock = [x for x in suyos if x[0] == "stock"]
    lote = stock or suyos
    titulo, o = "SE ABRIÓ STOCK" if stock else "BAJÓ DE PRECIO", lote[0][1]
    corto = f"{o['marca']} {o['btu']:,} BTU" if o.get("marca") and o.get("btu") else o["producto"][:60]
    asunto = titulo + ": " + (f"{corto} en {o['tienda']}, S/ {o['precio']:,.2f}" if len(lote) == 1 else f"{len(lote)} aires")
    orden = (stock + [x for x in suyos if x[0] != "stock"])[:20]
    texto = "\n\n".join(("SE ABRIÓ STOCK" if t == "stock" else f"BAJÓ de S/ {a:,.2f}")
                        + f" en {x['tienda']}\n{x['producto']}\nS/ {x['precio']:,.2f}\n{x['url']}" for t, x, a in orden)
    return " ".join(asunto.split()), texto, pagina_correo("".join(tarjeta(*x) for x in orden), titulo)


def enviar(cola):
    """Manda cada correo por separado. Devuelve cuantos salieron."""
    usuario, clave = os.getenv("SMTP_USER", "").strip(), re.sub(r"\s", "", os.getenv("SMTP_PASS", ""))
    if not (usuario and clave):
        raise RuntimeError("faltan los secretos SMTP_USER y SMTP_PASS")
    salieron = 0
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
        s.starttls()
        s.login(usuario, clave)
        for para, (asunto, texto, html) in cola:
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = f"CHAPA TU AIRE <{usuario}>", para, asunto
            m["List-Unsubscribe"] = f"<mailto:{usuario}?subject=Baja>"
            m.set_content(texto + f"\n\n---\nVer todo el stock: {URL}\nPara dejar de recibirlos, responde este correo.")
            m.add_alternative(html, subtype="html")
            try:
                s.send_message(m)
                salieron += 1
            except smtplib.SMTPResponseException as e:
                print(f"::warning::un correo no salio (codigo {e.smtp_code})")
            except smtplib.SMTPRecipientsRefused:
                print("::warning::Gmail rechazo una direccion")
    return salieron


def con_reintentos(cola):
    """Si Gmail falla del todo, corta la corrida: el estado no se guarda y la siguiente vuelve a avisar."""
    for intento in range(3):
        try:
            print(f"{enviar(cola)} de {len(cola)} correos enviados")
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
    gente = destinatarios(os.getenv("DESTINATARIOS", ""))
    if not gente:
        print("::warning::DESTINATARIOS esta vacio: nadie recibira correos")
    avisos = [a for a in tracker.revisar() if a[0] == "stock" or a[1]["precio"] <= a[2] * 0.95]
    d = tracker.cargar()
    for t, est in d["tiendas"].items():
        if est != "ok":
            print(f"::warning::{t}: {est}")
    cola = []
    for para, f in gente:
        suyos = [a for a in avisos if coincide(f, a[1])]
        if suyos:
            cola.append((para, mensaje(suyos)))
    if gente and (primera or os.getenv("PRUEBA") == "si"):
        hay = [("stock", o, None) for o in d["ofertas"].values() if o["disponible"]]
        hay.sort(key=lambda x: x[1]["precio"])
        asunto = f"CHAPA TU AIRE está en vivo: {len(hay)} con stock ahora"
        cola.append((gente[0][0], (asunto, f"Tu página: {URL}\n\n" + "\n\n".join(
            f"{o['producto']}\n{o['tienda']}, S/ {o['precio']:,.2f}\n{o['url']}" for _, o, _ in hay[:20]),
            pagina_correo("".join(tarjeta(*x) for x in hay[:20]) or '<p style="padding:20px 0;margin:0">Ninguna tienda tiene stock propio ahora.</p>',
                          "YA ESTÁ EN VIVO"))))
    if cola:
        con_reintentos(cola)
    pub = Path("publico")
    shutil.rmtree(pub, ignore_errors=True)
    shutil.copytree("web", pub)
    shutil.copy(tracker.DATOS, pub / "datos.json")


if __name__ == "__main__":
    main()
