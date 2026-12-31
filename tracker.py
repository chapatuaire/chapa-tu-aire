"""Tracker de stock y precio en tiendas peruanas y webs oficiales de marca.

Uso:  python tracker.py          una revision
      python tracker.py --cada 15   repite cada 15 minutos
Alertas (opcional): variables TELEGRAM_TOKEN y TELEGRAM_CHAT_ID.
Falabella, Sodimac, LG, Samsung y Sole necesitan Playwright (ver LEEME.md).
"""
import argparse, hashlib, json, os, re, threading, time, unicodedata
import urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import nota

BASE = Path(__file__).parent
CONFIG = BASE / "config.json"
DATOS = Path(os.getenv("DATA_DIR", BASE / "datos")) / "datos.json"
FICHAS = json.loads((BASE / "fichas.json").read_text("utf-8"))     # fichas ya leidas, por link
CERROJO = threading.RLock()            # protege la lectura y escritura de DATOS
LIMA = timezone(timedelta(hours=-5))
POR_PAGINA, MAX_PAGINAS, PAUSA = 50, 50, 1.5      # 2500 resultados por busqueda


def normal(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def pedir(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/json", "User-Agent": "tracker-stock-peru/1.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def btu(nombre):
    m = re.search(r"(\d{1,2})(?:[.,\s]?000\s*btu|\s*k\s*btu)", normal(nombre))
    return int(m.group(1)) * 1000 if m else None


def rasgos(texto):
    """Tipo, tecnologia y funcion segun el nombre, la ficha o el link. None si no lo dice."""
    t = re.sub(r"[^a-z0-9]+", " ", normal(texto))
    tipo = next((n for n, r in (("Portátil", r"portatil"), ("Ventana", r"ventana"), ("Cassette", r"cass?ette?"),
                                ("Piso techo", r"piso techo|techo piso"), ("Split", r"split|wall mount"))
                 if re.search(r, t)), None)
    tec = "Inverter" if "inverter" in t else "On/Off" if re.search(r"on ?off|convencional", t) else None
    fun = ("Frío y calor" if re.search(r"frio ?(y |o )?(calor|caliente)|calefaccion", t)
           else "Solo frío" if re.search(r"solo frio|frio solo|funcion (solo )?frio", t) else None)
    return {"formato": tipo, "tecnologia": tec, "funcion": fun}


def marca(x):
    x = re.sub(r"\s+per[uú]$", "", " ".join((x or "").split()), flags=re.I)    # "Rheem Peru" es Rheem
    return x.upper() if len(x) <= 3 else x.title()


def codigo(texto):
    """Codigo de modelo del fabricante: mezcla letras y numeros (LP1419IVSM, KMS-12K). "" si no hay."""
    t = re.sub(r"[\d.,]*\d\s*k?\s*btu\w*(/hr?)?", " ", normal(texto))
    for x in re.findall(r"[a-z0-9][a-z0-9\-]*", t):
        x = x.replace("-", "")
        if (len(x) >= 5 and re.search(r"[a-z]", x) and re.search(r"\d", x)
                and not re.match(r"r(22|32|290|410)|\d+(v|w|m2|hz|en1|kw|db)?$", x)):
            return x
    return ""


def agrupar(ofertas):
    """Pone en "grupo" la misma clave a un mismo equipo, este en la tienda que este.

    Manda el codigo de modelo (nombre, ficha o link). Sin codigo, junta los nombres con las mismas palabras.
    """
    sobra = {"aire", "acondicionado", "de", "del", "con", "en", "y", "peru", "blanco", "btu", "h", "hr"}
    grupos, cods, nombres = {}, {}, {}
    for k, o in ofertas.items():
        cod = codigo(o["producto"]) or codigo(o.get("modelo"))
        if not cod and "samsung.com" in o["url"]:
            cod = codigo(o["url"].rstrip("/").rsplit("-", 2)[-2])
        n = re.sub(r"(\d)[.,\s](000)(?!\d)", r"\1\2", normal(o["producto"]))
        n = re.sub(r"\b(\d{1,2})\s*k(?=\s*btu|\b)", r"\g<1>000 ", n)
        n = re.sub(r"(\d)(btu)", r"\1 \2", n)
        palabras = sorted({w for w in re.findall(r"[a-z0-9]+", n)} - sobra | set(normal(o["marca"]).split()))
        nombres.setdefault(" ".join(palabras), []).append((k, cod))
    for nombre, ks in nombres.items():
        suyos = {c for _, c in ks if c}
        for k, cod in ks:                      # mismo nombre que otro que si trae codigo: usa ese codigo
            cod = cod or (next(iter(suyos)) if len(suyos) == 1 else "")
            (cods if cod else grupos).setdefault(cod or nombre, []).append(k)
    # Un codigo escrito mas largo en otra tienda (3120SOLAIR013 y SOLAIR013) es el mismo equipo.
    for cod in sorted(cods, key=len):
        largo = next((c for c in cods if len(c) > len(cod) >= 8 and (c.startswith(cod) or c.endswith(cod))), None)
        if largo:
            cods[largo] += cods.pop(cod)
    for cod, ks in cods.items():
        caps = {ofertas[k]["btu"] for k in ks} - {None}
        for k in ks:                           # si el codigo se repite en dos capacidades, son equipos distintos
            grupos.setdefault(f"{cod} {ofertas[k]['btu'] or ''}" if len(caps) > 1 else cod, []).append(k)
    for g, ks in grupos.items():
        for campo in ("btu", "formato", "tecnologia", "funcion"):
            dato = next((ofertas[k][campo] for k in ks if ofertas[k].get(campo)), None)
            for k in ks:                       # lo que una tienda no dice, lo completa otra
                ofertas[k][campo] = ofertas[k].get(campo) or dato
        for k in ks:
            ofertas[k]["grupo"] = hashlib.sha1(g.encode()).hexdigest()[:10]


def deducir(o):
    """BTU y tipo que la tienda no dice con todas sus letras pero se saben por el nombre o el codigo del modelo."""
    t = normal(o["producto"])
    if not o.get("btu"):
        m = (re.search(r"\b(9|12|18|24|36) btu\b", t) or re.search(r"\b(\d{1,2})[.,]000\b", t)
             or re.search(r"\b(?:mm[ti]|easx|eaix|nsc|vm)(09|12|18|24|36)", t))
        o["btu"] = int(m[1]) * 1000 if m else None
    if not o.get("formato"):
        o["formato"] = ("Piso techo" if re.search(r"\btecho\b", t) else "Portátil" if re.search(r"\bacp\d|pacpor", t)
                        else "Split" if re.search(r"\bpared\b|\b(mm[ti]|easx|eaix|nsc|vm)\d\d", t)
                        or (o.get("tecnologia") == "Inverter" and (o.get("btu") or 0) >= 9000) else None)


def es_del_rubro(p, b):
    """Por nombre, o por categoria si el nombre trae BTU (hay equipos que no dicen "aire acondicionado")."""
    nombre = normal(p["productName"])
    if all(normal(x) in nombre for x in b["debe_incluir"]):
        return True
    cats = normal(" ".join(p.get("categories") or []))
    return "btu" in nombre and any(normal(c) in cats for c in b.get("categorias", []))


def foto(item):
    u = ((item.get("images") or [{}])[0].get("imageUrl") or "").split("?")[0]
    return re.sub(r"(/arquivos/ids/\d+)(?=/)", r"\1-300-300", u) if u.startswith("https://") else ""


def buscar(base, b):
    """Todos los productos de una busqueda. Lanza error si la tienda falla."""
    salida = []
    for p in range(MAX_PAGINAS):
        q = urllib.parse.urlencode({"ft": b["texto"], "_from": p * POR_PAGINA,
                                    "_to": (p + 1) * POR_PAGINA - 1}, quote_via=urllib.parse.quote)
        lote = pedir(f"{base}/api/catalog_system/pub/products/search?{q}")
        salida += lote
        time.sleep(PAUSA)
        if len(lote) < POR_PAGINA:
            return salida, True
    return salida, False


def es_de_terceros(p, item):
    """La tienda figura como vendedor "1" hasta en lo que vende un tercero, con precio 0."""
    rotulo = normal(" ".join(str(v) for k in ("Vendido por", "Tipo de Producto") for v in p.get(k) or []))
    return (any(str(s["sellerId"]) != "1" for s in item["sellers"])
            or bool(re.search(r"marketplace|marcas aliadas|seller ?center", rotulo)))


def campo(d, k):
    """VTEX escribe algunas promociones con los nombres internos de .NET."""
    return d.get(k, d.get(f"<{k}>k__BackingField"))


def descuentos(tienda, o):
    """(precio de lista, promo) de una oferta VTEX. promo = {"precio", "tipo"} si hay uno menor con condicion.

    Solo cuenta lo que da un precio exacto por unidad: ni envio gratis, ni 3x2, ni porcentajes acumulables.
    """
    precio, base = o.get("Price") or 0, o.get("PriceWithoutDiscount") or o.get("Price") or 0
    mejor = None
    for t in o.get("PromotionTeasers") or o.get("Teasers") or []:
        cond = campo(t, "Conditions") or {}
        if (campo(cond, "MinimumQuantity") or 0) > 1:
            continue
        pide = {campo(p, "Name"): str(campo(p, "Value")) for p in campo(cond, "Parameters") or []}
        da = {campo(p, "Name"): str(campo(p, "Value")) for p in campo(campo(t, "Effects") or {}, "Parameters") or []}
        try:
            p = (base - float(da["PromotionalPriceTableItemsDiscount"]) if "PromotionalPriceTableItemsDiscount" in da
                 else float(da["MaximumUnitPriceDiscount"]) / 100)
        except (KeyError, ValueError):
            continue
        nombre = campo(t, "Name") or ""
        if re.search(r"\bOH\b", nombre, re.I) or (tienda == "Oechsle" and "210" in pide.get("PaymentMethodId", "")):
            tipo = "Tarjeta Oh!"
        elif re.search(r"cenco|\btc (wong|metro)\b", nombre, re.I):
            tipo = "Tarjeta Cencosud"
        else:
            tipo = "tarjetas seleccionadas" if pide else "promoción de la tienda"
        if precio * 0.3 < p < precio and (not mejor or p < mejor["precio"]):
            mejor = {"precio": round(p, 2), "tipo": tipo}
    lista = o.get("ListPrice") or 0
    return (lista if lista > precio > 0 else None), mejor


def ofertas(tienda, b, productos, solo_tienda=True):
    """Una oferta por tienda + SKU + vendedor. En VTEX el vendedor "1" es la propia tienda."""
    res = {}
    for p in productos:
        nombre = normal(p["productName"])
        if not es_del_rubro(p, b):
            continue
        if any(normal(x) in nombre for x in b["excluir"]):
            continue
        fichas = " ".join(str(v) for k in ("Sub Tipo de Producto", "Tipo de aire acondicionado", "Tipo", "Tecnología",
                          "Modelo") for v in p.get(k) or [])
        cap = re.sub(r"\D", "", str(next((p[k][0] for k in ("Capacidad de enfriamiento (BTU)", "BTU", "Capacidad de enfriamiento",
                     "Capacidad") if p.get(k) and (k != "Capacidad" or "btu" in normal(p[k][0]))), "")))
        tecnica = nota.leer_ficha([f"{k}: {(p.get(k) or [''])[0]}" for k in p.get("allSpecifications") or []],
                                  f"{p['productName']} {p.get('description') or ''}")
        for item in p["items"]:
            for s in item["sellers"]:
                if solo_tienda and str(s["sellerId"]) != "1":
                    continue                   # marketplace
                o = s["commertialOffer"]
                cant, precio = o.get("AvailableQuantity") or 0, o.get("Price") or 0
                if solo_tienda and precio <= 0 and es_de_terceros(p, item):
                    continue                   # la tienda no lo vende: solo es la vitrina
                lista, promo = descuentos(tienda, o)
                res[f"{tienda}|{item['itemId']}|{s['sellerId']}"] = {
                    "tienda": tienda, "busqueda": b["nombre"],
                    "producto": p["productName"], "marca": marca(p.get("brand")),
                    **rasgos(f"{p['productName']} {item.get('name') or ''} {fichas}"),
                    "vendedor": s["sellerName"], "url": p["link"], "foto": foto(item),
                    "modelo": str((p.get("Modelo") or [""])[0])[:60],
                    "btu": btu(p["productName"]) or btu(item.get("name"))
                    or (int(cap) if 5 <= len(cap) + 1 <= 6 and int(cap) >= 5000 else None),
                    "precio": precio, "antes": lista, "promo": promo, "cantidad": cant,
                    "ficha": tecnica, "disponible": cant > 0 and precio > 0}
    return res


def revisar_marcas(cfg, nuevas, completas, conocidas, tiendas, previas=()):
    fichas = dict(FICHAS)                      # la ficha tecnica no cambia: se lee una vez
    fichas.update({o["url"]: o["ficha"] for o in dict(previas).values() if o.get("ficha")})
    sitios = cfg.get("marcas", {})
    if not sitios:
        return
    try:
        from playwright.sync_api import sync_playwright
        import marcas
    except ImportError:
        tiendas.update({n: "error: falta instalar Playwright" for n in sitios})
        return
    with sync_playwright() as pw:
        nav = pw.chromium.launch(channel=os.getenv("NAVEGADOR") or None)
        for nombre, sitio in sitios.items():
            try:
                b = next(x for x in cfg["busquedas"] if x["nombre"] == sitio["busqueda"])
                leidos = (marcas.leer_tienda(nav, sitio, lambda n: es_del_rubro(
                              {"productName": n, "categories": b.get("categorias", [])}, b)
                              and not any(normal(x) in normal(n) for x in b["excluir"]))
                          if sitio.get("vendedor") else marcas.leer(nav, sitio))
                for clave, f in leidos.items():
                    url = f["url"]
                    if any(normal(x) in normal(f["nombre"]) for x in sitio.get("excluir", [])):
                        continue
                    nuevas[f"{nombre}|{clave}"] = {
                        "tienda": nombre, "busqueda": sitio["busqueda"], "producto": f["nombre"],
                        "marca": marca(f.get("marca") or sitio.get("marca")),
                        **rasgos(f"{f['nombre']} {url} {f.get('rasgos', '')}"), "vendedor": nombre, "url": url, "foto": f.get("foto", ""),
                        "btu": btu(f["nombre"]) or f.get("btu"), "precio": f["precio"],
                        "antes": f.get("antes"), "promo": f.get("promo"), "cantidad": None,
                        "ficha": f.get("ficha"), "disponible": f["disponible"]}
                completas.add((nombre, sitio["busqueda"]))
                conocidas.add(f"{nombre}|{sitio['busqueda']}")
                tiendas[nombre] = "ok"
                faltan = 0
                for o in [o for o in nuevas.values() if o["tienda"] == nombre and not o["ficha"]]:
                    o["ficha"] = fichas.get(o["url"])
                    if not o["ficha"] and faltan < 2 and not sitio.get("vendedor"):
                        faltan += 1            # de a pocas por vuelta, para no demorar los avisos
                        o["ficha"] = marcas.ficha_tecnica(nav, o["url"], o["producto"])
            except Exception as e:
                tiendas[nombre] = f"error: {str(e).splitlines()[0][:80]}"
        nav.close()


def parpadeo(v, ahora, minutos=15):
    """Se dio por agotado hace nada y ya volvio: es una lectura fallida o un vaiven, no una reposicion."""
    agoto = v.get("agoto", v["cambio"]) if v else ""
    try:
        return bool(agoto) and datetime.fromisoformat(ahora) - datetime.fromisoformat(agoto) < timedelta(minutes=minutos)
    except ValueError:
        return False


def comparar(previas, nuevas, completas, ahora):
    """Actualiza el estado y devuelve los avisos (reposicion / baja de precio)."""
    avisos, estado = [], dict(previas)
    for k, n in nuevas.items():
        v = previas.get(k)
        if n["disponible"] is None:            # no se pudo confirmar: ni avisa ni lo da por agotado
            n["disponible"] = bool(v and v["disponible"])
        if not n["disponible"]:                # agotado: el descuento ya no dice nada
            n["antes"] = n["promo"] = None
        n["ficha"] = n.get("ficha") or (v or {}).get("ficha")
        n["visto"] = ahora
        n["cambio"] = v["cambio"] if v and v["disponible"] == n["disponible"] else ahora
        n["agoto"] = "" if n["disponible"] else ahora if v and v["disponible"] else (v or {}).get("agoto", "")
        n["precio_min"] = min([x for x in (n["precio"], (v or {}).get("precio_min")) if x],
                              default=0)
        if not n["precio"] and v:
            n["precio"] = v["precio"]          # agotado: conserva el ultimo precio
        if n["disponible"]:
            if not v or not v["disponible"]:
                if not parpadeo(v, ahora):
                    avisos.append(("stock", n, None))
            elif 0 < n["precio"] < v["precio"]:
                avisos.append(("precio", n, v["precio"]))
        estado[k] = n
    # Lo que ya no aparece cuenta como agotado, solo si la busqueda se leyo entera.
    for k, v in previas.items():
        if k not in nuevas and v["disponible"] and (v["tienda"], v["busqueda"]) in completas:
            estado[k] = {**v, "disponible": False, "cantidad": 0, "cambio": ahora, "agoto": ahora,
                         "antes": None, "promo": None}
    return estado, avisos


def precios(o):
    """El precio para todos y, si hay, el que pide tarjeta u otra condicion."""
    t = f"S/ {o['precio']:,.2f}" + (f" (antes S/ {o['antes']:,.2f})" if o.get("antes") else "")
    p = o.get("promo")
    i = nota.INSTALACION.get(o.get("formato"))
    t += f"\nInstalación aparte: S/ {i[0]:,} a S/ {i[1]:,}" if i else "\nInstalación aparte: pide cotización" if i == [] else ""
    n = o.get("nota")
    t += (f"\nS/ {p['precio']:,.2f} con {p['tipo']}, ahorras S/ {o['precio'] - p['precio']:,.2f}" if p else "")
    if not n:
        return t + f"\n{nota.SIN_NOTA}"
    solo = "" if n["total"] else "Solo el equipo, "
    return t + f"\n{solo}{n['total'] or n['equipo']} de 5 estrellas: {n['veredicto'].lower()}. {n['frase']}"


def telegram(avisos, precio_max):
    token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    avisos = [a for a in avisos if (not precio_max or a[1]["precio"] <= precio_max)
              and (a[0] == "stock" or a[1]["precio"] <= a[2] * 0.95)]
    if not (token and chat and avisos):
        return
    lineas = []
    for tipo, o, antes in avisos[:15]:
        cab = "SE ABRIÓ STOCK" if tipo == "stock" else f"BAJÓ de S/ {antes:,.2f}"
        lineas.append(f"{cab} · {o['tienda']} ({o['vendedor']})\n{o['producto']}\n"
                      f"{precios(o)}\n{o['url']}")
    if len(avisos) > 15:
        lineas.append(f"...y {len(avisos) - 15} más en el panel.")
    for i in range(0, len(lineas), 5):
        datos = urllib.parse.urlencode({"chat_id": chat, "disable_web_page_preview": "true",
                                        "text": "\n\n".join(lineas[i:i + 5])}).encode()
        try:
            urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage",
                                   datos, timeout=30).close()
        except (urllib.error.URLError, OSError) as e:
            print("Telegram falló:", type(e).__name__)   # sin URL: contiene el token


def cargar():
    return json.loads(DATOS.read_text("utf-8")) if DATOS.exists() else {}


def guardar(datos):
    DATOS.parent.mkdir(parents=True, exist_ok=True)
    for o in datos["ofertas"].values():
        o["ficha"] = o.get("ficha") or FICHAS.get(o["url"])
        if (o["ficha"] or {}).get("inverter"):
            o["tecnologia"] = o["tecnologia"] or "Inverter"
    agrupar(datos["ofertas"])
    for o in datos["ofertas"].values():
        deducir(o)
    datos["notas"] = nota.calificar(datos["ofertas"])
    datos["instalacion"] = nota.INSTALACION
    for k, o in datos["ofertas"].items():
        o["id"] = hashlib.sha1(k.encode()).hexdigest()[:12]
    tmp = DATOS.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(DATOS)


def leer_enlace(cfg, tienda, slug):
    """Un producto por su link. Devuelve {} si no existe o lo vende un tercero."""
    url = f"{cfg['tiendas'][tienda]}/api/catalog_system/pub/products/search/{slug}/p"
    b = {"nombre": f"enlace:{slug}", "debe_incluir": [], "excluir": []}
    return ofertas(tienda, b, pedir(url), cfg.get("solo_vendido_por_la_tienda", True))


def agregar_enlace(tienda, slug):
    """Lee un link nuevo ya mismo y lo suma al estado como linea base."""
    nuevas = leer_enlace(json.loads(CONFIG.read_text("utf-8")), tienda, slug)
    if nuevas:
        ahora = datetime.now(LIMA).isoformat(timespec="seconds")
        with CERROJO:
            d = cargar()
            of = d.setdefault("ofertas", {})
            for k, n in nuevas.items():
                of.setdefault(k, {**n, "visto": ahora, "cambio": ahora, "precio_min": n["precio"]})
            d["leidas"] = sorted({*d.get("leidas", []), f"{tienda}|enlace:{slug}"})
            d.setdefault("tiendas", {})
            d.setdefault("actualizado", ahora)
            guardar(d)
    return nuevas


def revisar(enlaces=lambda: set()):
    cfg = json.loads(CONFIG.read_text("utf-8"))
    ahora = datetime.now(LIMA).isoformat(timespec="seconds")
    nuevas, completas, conocidas, tiendas = {}, set(), set(), {}
    for tienda, base in cfg["tiendas"].items():
        tiendas[tienda] = "ok"
        for b in cfg["busquedas"]:
            try:
                prods, entera = buscar(base, b)
                nuevas.update(ofertas(tienda, b, prods, cfg.get("solo_vendido_por_la_tienda", True)))
                if entera:
                    completas.add((tienda, b["nombre"]))
                conocidas.add(f"{tienda}|{b['nombre']}")
            except Exception as e:             # una tienda caida no frena al resto
                tiendas[tienda] = f"error: {type(e).__name__} {getattr(e, 'code', '')}".strip()
    for tienda, slug in sorted(enlaces()):
        if tienda not in cfg["tiendas"]:
            continue
        try:
            for k, o in leer_enlace(cfg, tienda, slug).items():
                nuevas.setdefault(k, o)
            completas.add((tienda, f"enlace:{slug}"))
            conocidas.add(f"{tienda}|enlace:{slug}")
        except Exception as e:
            print(f"link {tienda}/{slug}: {type(e).__name__}")
        time.sleep(PAUSA)
    try:
        revisar_marcas(cfg, nuevas, completas, conocidas, tiendas, cargar().get("ofertas", {}))
    except Exception as e:
        for m in cfg.get("marcas", {}):
            tiendas.setdefault(m, f"error: navegador ({type(e).__name__})")
    for tienda, est in tiendas.items():
        n = [o for o in nuevas.values() if o["tienda"] == tienda]
        print(f"{tienda:16} {sum(o['disponible'] for o in n)} con stock de {len(n)}  [{est}]")
    with CERROJO:
        previo = cargar()
        estado, avisos = comparar(previo.get("ofertas", {}), nuevas, completas, ahora)
        # La primera lectura de cada tienda es la linea base: no avisa.
        ya = set(previo.get("leidas", []))
        avisos = [a for a in avisos if f"{a[1]['tienda']}|{a[1]['busqueda']}" in ya]
        vivos = {f"{t}|enlace:{s}" for t, s in enlaces()}
        estado = {k: o for k, o in estado.items() if not o["busqueda"].startswith("enlace:")
                  or f"{o['tienda']}|{o['busqueda']}" in vivos}
        fuera = {b["nombre"]: b["excluir"] for b in cfg["busquedas"]}      # lo que se excluye despues, tambien sale
        estado = {k: {**o, "marca": marca(o["marca"])} for k, o in estado.items()
                  if not any(normal(x) in normal(o["producto"]) for x in fuera.get(o["busqueda"], []))}
        leidas = {x for x in ya | conocidas if "|enlace:" not in x or x in vivos}
        clave = {id(o): k for k, o in nuevas.items()}
        guardar({"actualizado": ahora, "tiendas": tiendas,
                 "leidas": sorted(leidas), "ofertas": estado})
        avisos = [(t, estado.get(clave[id(o)], o), x) for t, o, x in avisos]      # con grupo y nota
    print(f"{len(avisos)} avisos")
    telegram(avisos, cfg.get("precio_max_alerta"))
    return avisos


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("--cada", type=int, metavar="MIN")
    cada = a.parse_args().cada
    while True:
        revisar()
        if not cada:
            break
        time.sleep(max(cada, 5) * 60)
