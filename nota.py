"""Nota de cada aire en estrellas (hasta 5), solo con lo que publican las tiendas y la marca. No es una prueba de laboratorio.

La nota junta seis criterios con peso. Lo que nadie publica no se inventa: cuenta como la mitad y se muestra "Sin dato".
Por dentro cada criterio va de 0 a 10; al guardar pasa a la escala de 5 estrellas.
"""
import re, unicodedata
from statistics import median

PESOS = {"Precio": 35, "Consumo de luz": 25, "Garantía": 15, "Opiniones": 10, "Ruido": 10, "Funciones": 5}
NEUTRO = 5
# Lo que cuesta instalar un equipo de pared, aparte de su precio. Un portatil no lleva ese gasto.
INSTALACION = {"Split": [500, 1000], "Piso techo": []}       # []: lleva instalacion, sin rango conocido
SIN_NOTA = "Sin calificación: la tienda publica muy pocos datos"
LETRAS = "ABCDEFG"
# Un portatil clase A gasta como un split clase D o E: por eso su escala llega solo a 6.
SPLIT = dict(zip(LETRAS, (10, 8.5, 7, 5.5, 4, 2.5, 1)))
PORTATIL = dict(zip(LETRAS, (6, 5.2, 4.3, 3.5, 2.7, 1.8, 1)))


def plano(t):
    t = unicodedata.normalize("NFD", str(t or ""))
    return " ".join("".join(c for c in t if unicodedata.category(c) != "Mn").lower().split())


def num(x):
    return float(x.replace(",", "."))


def garantia(t):
    """[años del equipo, años del compresor] segun el texto. None en lo que no dice."""
    t = re.sub(r"\b(3|2|1) anos? de garantia en la tarjeta.*", "", plano(t))
    equipo = compresor = None
    for x in re.finditer(r"(\d+)\s*(anos?|meses|aos)\b", t):
        n = int(x[1]) / (12 if x[2] == "meses" else 1)
        if not 0 < n <= 15:
            continue
        antes = re.split(r"[.;,+]| y ", t[:x.start()])[-1]
        luego = re.split(r"[.;,+]|\by\b|\d", t[x.end():])[0]
        if re.search(r"compre[ns]*sor", antes + luego) or (n >= 5 and equipo is None and compresor is None):
            compresor = max(compresor or 0, n)
        else:
            equipo = equipo or n
    return [equipo, compresor]


def leer_ficha(lineas, texto="", estrellas=None, votos=None):
    """Saca de la ficha ("clave: valor" o "clave valor" por linea) lo que sirve para la nota."""
    f = {}
    for l in lineas:
        t = plano(re.sub(r"<[^>]+>", " ", l))
        m = re.match(r"(?:consumo de energia|(?:clase de )?eficiencia energetica):? (?:tipo |eficiencia |clase )?([a-g])\+*$", t)
        if m:
            f.setdefault("letra", m[1].upper())
        m = re.match(r"seer ?\([^)]*\):? (\d+[.,]\d+|\d+)", t)
        if m and 2 < num(m[1]) < 12:
            f["seer"] = num(m[1])
        m = re.match(r"(?:potencia|consumo de energia|consumo energetico)(?: \(enfriamiento, w\))?:? (\d[\d,.]*) ?w", t)
        if m and 300 < (w := int(re.sub(r"\D", "", m[1]))) < 9000:
            f.setdefault("watts", w)
        if re.match(r"nivel(es)? de ruido", t) and "exterior" not in t:
            db = [num(x) for x in re.findall(r"\d{2}(?:[.,]\d)?(?!\d)", t)]
            if db and 18 <= max(db) <= 80:
                f.setdefault("ruido", max(db))
        if t.startswith(("garantia:", "detalle de la garantia", "garantia del proveedor")) and "en meses" not in t:
            g, v = garantia(t), f.get("garantia", [None, None])
            f["garantia"] = [v[0] or g[0], v[1] or g[1]]
        if re.search(r"wi ?-?fi", t) and not re.search(r"(:| )(no|n/?a|no aplica)$", t):
            f["wifi"] = True
    t = plano(re.sub(r"<[^>]+>", " ", " ".join([*lineas, texto])))
    f["wifi"] = bool(f.get("wifi") or re.search(r"wi ?-?fi", plano(texto)))
    if re.search(r"compresor (digital )?inverter|tecnologia inverter:? si|tipo compresor\)? bldc", t):
        f["inverter"] = True
    gas = set(re.findall(r"\br ?-?(32|410)a?\b", t))
    if len(gas) == 1:                          # si nombra los dos, no se sabe cual usa
        f["gas"] = "R32" if "32" in gas else "R410A"
    if f.get("garantia") == [None, None]:
        del f["garantia"]
    if estrellas and votos and 1 <= float(estrellas) <= 5:
        f["estrellas"], f["votos"] = float(estrellas), int(votos)
    return f


def juntar(os):
    """La ficha de un mismo equipo con lo que dice cada tienda."""
    fs = [o.get("ficha") or {} for o in os]
    todos = lambda k: [f[k] for f in fs if f.get(k)]
    letras = sorted(todos("letra"))
    votos = {o["tienda"]: (o["ficha"]["estrellas"], o["ficha"]["votos"]) for o in os if (o.get("ficha") or {}).get("votos")}
    n = sum(v for _, v in votos.values())
    gas = set(todos("gas"))
    gar = todos("garantia")
    eq = [g[0] for g in gar if g[0]]
    return {"letra": letras[len(letras) // 2] if letras else None, "seer": max(todos("seer"), default=None),
            "watts": median(todos("watts")) if todos("watts") else None,
            "ruido": median(todos("ruido")) if todos("ruido") else None,
            "equipo": median(eq) if eq else None, "compresor": max((g[1] for g in gar if g[1]), default=None),
            "wifi": any(todos("wifi")), "gas": gas.pop() if len(gas) == 1 else None,
            "estrellas": sum(e * v for e, v in votos.values()) / n if n else None, "votos": n}


def de_eer(eer, portatil):
    """Letra que le toca por lo que enfria entre lo que gasta. None si el dato no tiene sentido."""
    if not (1.6 if portatil else 2.1) <= eer <= 3.7:
        return None
    tope = 2.6 if portatil else 3.2
    return LETRAS[0 if eer > tope else min(6, 1 + int((tope - eer) / .2 + 1e-9))]


def consumo(o, f):
    n, t = _consumo(o, f)
    # A igual etiqueta, un On/Off gasta mas en el uso diario: prende y apaga en vez de regular.
    return (max(1, n - 1.5) if t and t != "On/Off" and o.get("tecnologia") == "On/Off" else n), t


def _consumo(o, f):
    portatil = o.get("formato") in ("Portátil", "Ventana")
    escala, tec = PORTATIL if portatil else SPLIT, o.get("tecnologia")
    cola = f", {tec}" if tec else ""
    if f["seer"]:
        n = next((i for i, x in enumerate((5.1, 4.6, 4.1, 3.6, 3.1, 2.6)) if f["seer"] >= x), 6)
        return escala[LETRAS[n]], f"SEER {f['seer']:g}{cola}"
    if f["letra"]:
        return escala[f["letra"]], f"Clase {f['letra']}{cola}"
    if tec == "Inverter":                      # sus vatios nominales no dicen lo que gasta regulando
        return (5, tec) if portatil else (7.5, tec)
    if f["watts"] and o.get("btu"):
        letra = de_eer(o["btu"] * .29307 / f["watts"], portatil)
        if letra:
            return escala[letra], f"{f['watts']:,.0f} W{cola}"
    return (2.5, tec or f"{o['formato']}, sin etiqueta") if portatil else (4, tec) if tec else (None, None)


def anos(n):
    return f"{n * 12:g} meses" if n < 1 else f"{n:g} año" + ("" if n == 1 else "s")


def nota_garantia(f):
    e, c = f["equipo"], f["compresor"]
    if not (e or c):
        return None, None
    base = 5 if not e or e == 1 else 2 if e < 1 else 8 if e < 3 else 10
    return (min(10, base + (2 if (c or 0) >= 10 else 1 if (c or 0) >= 5 else 0)),
            ", ".join(x for x in (anos(e) if e else "", f"compresor {anos(c)}" if c else "") if x))


def nota_ruido(o, f):
    db = f["ruido"]
    if not db or (db > 55 and o.get("formato") == "Split"):     # tan alto es el equipo de afuera
        return None, None
    return max(0, min(10, 10 - (db - 38) / 2)), f"{db:g} dB"


def nota_opiniones(f):
    if not f["votos"]:
        return None, None
    x = (f["estrellas"] * f["votos"] + 4 * 5) / (f["votos"] + 5)       # con pocas opiniones pesa menos
    return max(0, min(10, (x - 2.5) * 4)), f"{f['estrellas']:.1f} de 5 ({f['votos']})"


def funciones(o, f):
    tiene = [x for x in ("Wi-Fi" if f["wifi"] else "", "calefacción" if o.get("funcion") == "Frío y calor" else "",
                         "gas R32" if f["gas"] == "R32" else "") if x]
    t = ", ".join(tiene) or "Básicas"
    return 4 + 2 * len(tiene), t[0].upper() + t[1:]


def tipicos(grupos):
    """funcion(grupo) -> (precio tipico de los parecidos, como se llaman esos parecidos)."""
    base = []
    for g, os in grupos.items():
        o, p = os[0], [x["precio"] for x in os if x["precio"]]
        if p and o.get("btu") and o.get("formato"):
            hay = [x["precio"] for x in os if x["precio"] and x["disponible"]]
            base.append((g, o["btu"], o["formato"], o.get("tecnologia"), min(hay or p)))

    def tipico(g):
        yo = next((b for b in base if b[0] == g), None)
        if not yo:
            return None, ""
        _, btu, fmt, tec, _ = yo
        nombre = {"Portátil": "portátiles", "Ventana": "de ventana"}.get(fmt, fmt.lower())
        for parecido, filtro, t in ((0, lambda b: tec and b[1:4] == (btu, fmt, tec), f"{nombre} {tec} de {btu:,} BTU"),
                                    (0, lambda b: b[1:3] == (btu, fmt), f"{nombre} de {btu:,} BTU"),
                                    (1, lambda b: b[2] == fmt and .6 < b[1] / btu < 1.7, f"{nombre} de tamaño parecido, por BTU")):
            ps = [b[4] * (btu / b[1] if parecido else 1) for b in base if filtro(b)]         # el mismo tambien cuenta
            ps = [p for p in ps if .4 < p / median(ps) < 2.5]          # precios mal puestos
            if len(ps) >= 4:
                return round(median(ps), 2), t
        return None, ""
    return tipico


def frase(equipo, r=None):
    e = ("Muy buen equipo" if equipo >= 7.5 else "Buen equipo" if equipo >= 6 else "Equipo regular" if equipo >= 4.5
             else "Equipo básico")
    return e if r is None else (e + ", " + ("muy buen precio" if r <= .85 else "buen precio" if r <= .95 else "precio normal" if r <= 1.07
             else ("aunque " if equipo >= 6 else "") + ("algo caro" if r <= 1.2 else "caro")))


def estrellas(n):
    return round(n / 2 + 1e-9, 1)


def calificar(ofertas):
    """Pone "nota" en cada oferta y devuelve el detalle de cada equipo: {grupo: {...}}."""
    grupos, detalle = {}, {}
    for o in ofertas.values():
        grupos.setdefault(o["grupo"], []).append(o)
    tipico = tipicos(grupos)
    for g, os in grupos.items():
        o, f = os[0], juntar(os)
        crit = {"Consumo de luz": consumo(o, f), "Garantía": nota_garantia(f), "Opiniones": nota_opiniones(f),
                "Ruido": nota_ruido(o, f), "Funciones": funciones(o, f)}
        tip, parecidos = tipico(g)
        prueba = sum(crit[k][0] is not None for k in ("Garantía", "Opiniones", "Ruido"))
        conocido = crit["Consumo de luz"][0] is not None and prueba
        peso = sum(PESOS[k] for k in crit)
        equipo = sum(PESOS[k] * (NEUTRO if n is None else n) for k, (n, _) in crit.items()) / peso
        inst = sum(INSTALACION.get(o.get("formato"), [])) / 2
        for x in os:
            x["nota"] = None
            # se compara lo que se termina pagando: equipo mas instalacion
            r = (x["precio"] + inst) / (tip + inst) if conocido and tip and x["precio"] and .4 < x["precio"] / tip else 0
            if conocido and not r:             # del equipo si se sabe; de su precio, no hay con que compararlo
                x["nota"] = {"total": None, "equipo": estrellas(equipo), "precio": None, "veredicto": frase(equipo),
                             "frase": "Sin precio publicado" if not x["precio"] else
                                      "Sin equipos parecidos para comparar su precio" if not tip else "Precio fuera de lo común, revísalo en la tienda"}
            if r:
                p = max(0, min(10, 6 + (1 - r) * 40 / 3))
                total = round((peso * equipo + PESOS["Precio"] * p) / 100, 1)
                x["nota"] = {"total": estrellas(total), "equipo": estrellas(equipo), "precio": estrellas(p), "frase": frase(equipo, r),
                             "veredicto": "Vale la pena" if estrellas(total) >= 3.5 else "Cumple" if estrellas(total) >= 2.5 else "No vale la pena"}
        if any(x["nota"] for x in os):
            detalle[g] = {"tipico": tip, "parecidos": parecidos,
                          "criterios": [[k, PESOS[k], None if n is None else estrellas(n), t] for k, (n, t) in crit.items()]}
    return detalle
