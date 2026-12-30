"""Webs que se leen con un navegador real: marcas (LG, Samsung, Sole), Falabella y Sodimac."""
import re, unicodedata

import nota

# Texto visible que confirma que se puede comprar / que no hay stock.
COMPRA = re.compile(r"comprar ahora|^\s*comprar\s*$|(agregar|añadir) al carr", re.I | re.M)
SIN = re.compile(r"alerta de existencias|notificarme|no está disponible|agotado|sin stock", re.I)

COMUN = r"""
  const re = new RegExp(patron), limpio = a => a.href.split(/[?#]/)[0];
  const enlaces = c => [...c.querySelectorAll('a[href]')].filter(a => !a.hash && re.test(limpio(a)));
  // La tarjeta: su <li>, o el bloque mas grande que habla de un solo producto.
  const caja = a => { let c = a.closest('li, [role=listitem]'); if (c) return c; c = a;
    while (c.parentElement && c.parentElement !== document.body && new Set(enlaces(c.parentElement).map(limpio)).size <= 1
           && c.parentElement.innerText.length < 3000) c = c.parentElement;
    return c === a ? null : c; };
  const titulo = a => a.innerText.trim().replace(/\s+/g, ' ').replace(/^m[aá]s informaci[oó]n\s*:?\s*/i, '');
  const leer = (a, li) => { let texto = li.innerText;
    const antes = [...li.querySelectorAll('del, s')].map(d => d.innerText.trim()).filter(Boolean);
    for (const d of antes) texto = texto.replace(d, '');
    const im = [...li.querySelectorAll('img')].map(i => i.currentSrc || i.src).find(s => /^https:/.test(s) && !/\.svg/.test(s)) || '';
    return {url: limpio(a), nombre: titulo(a), texto, antes: antes.join(' '), foto: im}; };
"""

LEER = "(patron) => {" + COMUN + r"""
  const vistos = new Map();
  for (const a of enlaces(document)) {
    const n = titulo(a), li = n.length < 8 ? null : caja(a), v = vistos.get(limpio(a));
    if (li && !(v && v.nombre.length >= n.length)) vistos.set(limpio(a), leer(a, li));
  }
  return [...vistos.values()];
}"""

# Samsung: un boton por color y otro por capacidad. Al tocarlos la tarjeta se redibuja, asi que se busca de nuevo cada vez.
CAPACIDADES = "async (patron) => {" + COMUN + r"""
  const cajas = () => [...new Set(enlaces(document).map(caja).filter(Boolean))], nada = document.createElement('div');
  const txt = b => (b.textContent || '').replace(/selected|seleccionado/gi, '').replace(/\s+/g, ' ').trim();
  const todos = c => [...c.querySelectorAll('button, [role=button], [role=radio], label')].filter(b => !b.querySelector('button, label'));
  const libre = b => !b.disabled && b.getAttribute('aria-disabled') !== 'true';
  const botones = c => todos(c).filter(b => /\d\s*BTU/i.test(txt(b)));
  const colores = c => todos(c).filter(b => /^(blanco|negro|gris|plata|plateado|beige|crema|azul|verde|rosa|dorado|marr[oó]n|white|black|silver|gray|grey)\b[^\d]{0,20}$/i.test(txt(b)));
  const elegido = b => /selected|seleccionado/i.test(b.textContent) || b.getAttribute('aria-checked') === 'true' || b.getAttribute('aria-pressed') === 'true';
  const tocar = async b => { b.click(); await new Promise(r => setTimeout(r, 1800)); };
  const res = [], total = cajas().length;
  for (let i = 0; i < total; i++) {
    const cs = colores(cajas()[i] || nada).sort((x, y) => elegido(y) - elegido(x)).map(txt);
    for (const color of cs.length ? cs : ['']) {
      const bc = color && colores(cajas()[i] || nada).find(b => txt(b) === color);
      if (bc && !elegido(bc)) { if (!libre(bc)) continue; await tocar(bc); }
      const tams = botones(cajas()[i] || nada).filter(libre).map(txt);
      for (const t of tams.length ? tams : ['']) {
        const b = t && botones(cajas()[i] || nada).find(x => txt(x) === t && libre(x));
        if (t && !b) continue;
        if (b) await tocar(b);
        const c = cajas()[i]; if (!c) continue;
        const a = enlaces(c).sort((x, y) => titulo(y).length - titulo(x).length)[0];
        if (a && titulo(a).length >= 8) res.push({...leer(a, c), color, tam: (/[\d,.]+\s*BTU/i.exec(t) || [''])[0]});
      }
    }
  }
  return res;
}"""


def precio(texto):
    t = re.sub(r"ahorra\s*s/\s*[\d,.]+", "", texto, flags=re.I)
    t = re.sub(r"s/\s*[\d,.]+\s*en\s*\d+\s*cuotas", "", t, flags=re.I)
    t = re.sub(r"\d+\s*cuotas[^\n]*?\bde\s*s/\s*[\d,.]+", "", t, flags=re.I)
    m = re.search(r"s/\s*(\d[\d,]*(?:\.\d{1,2})?)", t, re.I)
    return float(m.group(1).replace(",", "")) if m else 0


def montos(texto):
    return [float(x.replace(",", "")) for x in re.findall(r"s/\s*(\d[\d,]*(?:\.\d{1,2})?)", texto or "", re.I)]


def de_lista(tachado, p):
    """El precio tachado, si tiene sentido al lado del que se cobra."""
    m = max(montos(tachado), default=0)
    return m if p and p < m < p * 4 else None


def ficha(c):
    p = precio(c["texto"])
    return {**c, "precio": p, "antes": de_lista(c.get("antes"), p),
            "disponible": bool(p and COMPRA.search(c["texto"]) and not SIN.search(c["texto"]))}


def leer(navegador, sitio):
    """Devuelve {clave: ficha}. Lanza error si una pagina no carga o viene vacia."""
    res = {}
    pag = navegador.new_page(locale="es-PE", viewport={"width": 1366, "height": 900})
    try:
        for url in sitio["paginas"]:
            r = pag.goto(url, timeout=60000, wait_until="domcontentloaded")
            if r and r.status >= 400:
                raise RuntimeError(f"HTTP {r.status}")
            pag.wait_for_function("v => /S\\/\\s?\\d/.test(document.body.innerText) || v && new RegExp(v, 'i').test(document.body.innerText)",
                                  arg=sitio.get("vacio", ""), timeout=30000)
            if sitio.get("vacio") and re.search(sitio["vacio"], pag.inner_text("body"), re.I):
                continue                        # la marca no publica ninguno ahora
            pag.wait_for_timeout(sitio.get("espera_ms", 4000))
            for _ in range(12):                 # baja la pagina para que carguen las fotos
                pag.mouse.wheel(0, 900)
                pag.wait_for_timeout(250)
            cartas = pag.evaluate(LEER, sitio["enlace"])
            if not cartas:
                print("  diagnóstico:", pag.url, "|", pag.title()[:80], "|", pag.evaluate("""p => {
                    const r = new RegExp(p), a = [...document.querySelectorAll('a[href]')].filter(x => r.test(x.href.split(/[?#]/)[0]));
                    return JSON.stringify({links: a.length, enLi: a.filter(x => x.closest('li')).length,
                      ej: a.slice(0, 3).map(x => [x.href, x.innerText.trim().slice(0, 40), x.closest('li') ? 'li' : x.parentElement.className.slice(0, 60)]),
                      otros: [...document.querySelectorAll('a[href]')].map(x => x.href).filter(h => /aire|air-cond/.test(h)).slice(0, 8)})}""",
                    sitio["enlace"]))
                raise RuntimeError("sin productos: cambió la página")
            for c in cartas:
                res[c["url"]] = ficha(c)
            if sitio.get("tamanos"):           # Samsung: un boton por capacidad
                res = {**{k: v for k, v in res.items() if k not in {c["url"] for c in cartas}},
                       **capacidades(pag, sitio)}
    finally:
        pag.close()
    return res


def ficha_tecnica(navegador, url, nombre):
    """Lo que publica la web de la marca en la pagina del producto. None si no cargo."""
    pag = navegador.new_page(locale="es-PE", viewport={"width": 1366, "height": 900})
    try:
        pag.goto(url, timeout=30000, wait_until="domcontentloaded")
        pag.wait_for_timeout(3500)
        lineas = pag.evaluate("() => [...document.querySelectorAll('tr,dl>div,[class*=spec] li')].map(r => r.innerText.replace(/\\s+/g, ' ').trim()).filter(x => x && x.length < 200)")
        f = pag.evaluate(FICHA)
        return nota.leer_ficha(lineas, nombre, f["estrellas"], f["votos"])
    except Exception as e:
        print("  ficha:", type(e).__name__)
    finally:
        pag.close()


def capacidades(pag, sitio):
    res = {}
    for c in pag.evaluate(CAPACIDADES, sitio["enlace"]):
        tam, color = c.pop("tam"), c.pop("color")
        if tam:
            c["nombre"] = re.sub(r"\s*-?\s*[\d,.]+\s*BTU/hr?\b|\s*\.{3}$", "", c["nombre"])
            if color and plano(color) not in ("blanco", "white"):
                c["nombre"] += f" {color}"      # el blanco es el normal; los otros colores se dicen
            c["nombre"] += f" - {tam}"
        res[c["url"]] = ficha(c)
    if not res:
        raise RuntimeError("no se leyeron las capacidades")
    return res


# ---------- Falabella y Sodimac: la pagina ya viene filtrada por "Vendido por" la tienda ----------

TARJETAS = r"""() => {
  const plano = s => (s || '').replace(/\s+/g, ' ').trim(), res = [];
  document.querySelectorAll('[data-chapa]').forEach(e => e.removeAttribute('data-chapa'));
  const es = e => /^por \S.{0,60}$/i.test(plano(e.textContent));
  const todos = [...document.querySelectorAll('body *')].filter(e => es(e) && ![...e.children].some(es));
  const solo = c => todos.filter(x => c.contains(x)).length === 1;      // una sola tarjeta
  for (const e of todos) {
    let c = e;
    while (c && solo(c) && !/s\/\s*\d/i.test(c.innerText || '')) c = c.parentElement;
    if (!c || c === document.body || !solo(c)) continue;
    while (c.parentElement !== document.body && !c.querySelector('img') && solo(c.parentElement)) c = c.parentElement;
    const hojas = [...c.querySelectorAll('*')].filter(h => !h.children.length && plano(h.textContent));
    const antes = hojas.filter(h => e !== h && !e.contains(h) && (h.compareDocumentPosition(e) & 4)).map(h => plano(h.textContent));
    const nombre = antes.at(-1) || '', marca = antes.at(-2) || '';
    const tachado = h => { for (let x = h; x && x !== c; x = x.parentElement)
      if (/^(DEL|S)$/.test(x.tagName) || getComputedStyle(x).textDecorationLine.includes('line-through')) return true; return false; };
    const precios = hojas.filter(h => !tachado(h)).map(h => plano(h.textContent)).join(' ');
    const viejo = hojas.filter(tachado).map(h => plano(h.textContent)).join(' '), cmr = !!c.querySelector('[data-cmr-price]');
    const a = c.querySelector('a[href*="/product/"],a[href*="/articulo/"]') || c.closest('a[href*="/product/"],a[href*="/articulo/"]');
    const im = [...c.querySelectorAll('img')].map(i => i.currentSrc || i.src).find(s => /^https:/.test(s) && !/\.svg/.test(s)) || '';
    e.setAttribute('data-chapa', res.length);
    res.push({n: res.length, vendedor: plano(e.textContent).slice(4), nombre, marca, precios, viejo, cmr, foto: im, url: a ? a.href : ''});
  }
  return res;
}"""

FICHA = r"""() => {
  const plano = s => (s || '').replace(/\s+/g, ' ').trim(), datos = {};
  for (const f of document.querySelectorAll('tr')) if (f.cells.length > 1) datos[plano(f.cells[0].textContent)] = plano(f.cells[1].textContent);
  const v = /vendido por\s*:?\s*([^\n]+)/i.exec(document.body.innerText);
  const boton = [...document.querySelectorAll('button')].some(b => /^agregar( al carr(o|ito))?$/i.test(plano(b.textContent))
    && !b.disabled && b.getAttribute('aria-disabled') !== 'true' && b.getClientRects().length);
  const im = [...document.querySelectorAll('figure img, article img')].map(i => i.currentSrc || i.src).find(s => /^https:/.test(s)) || '';
  const op = [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => /"aggregateRating"[^}]*}/.exec(s.textContent)).find(Boolean);
  const de = k => op && (new RegExp('"' + k + '":\\s*"?([\\d.]+)').exec(op[0]) || [])[1];
  return {estrellas: de('ratingValue'), votos: de('(?:reviewCount|ratingCount)'), nombre: plano((document.querySelector('h1') || {}).textContent), vendedor: v ? plano(v[1]) : '', cmr: /cmr y ahorra/i.test(document.body.innerText), boton, datos, foto: im};
}"""


def plano(t):
    t = unicodedata.normalize("NFD", t or "")
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower().strip()


def precio_normal(texto):
    """Sin tachados. Si hay dos precios, el menor es solo con tarjeta CMR: vale el otro."""
    return max(montos(texto), default=0)


def promo(texto, cmr):
    """El menor de los dos precios sin tachar. Es de la tarjeta CMR si la pagina lo dice."""
    n = montos(texto)
    if len(n) < 2 or not max(n) * 0.3 < min(n) < max(n):
        return None
    return {"precio": min(n), "tipo": "Tarjeta CMR" if cmr else "promoción de la tienda"}


def rasgos_ficha(datos):
    d = {plano(k): plano(v) for k, v in datos.items()}
    inv, modo = d.get("tecnologia inverter", ""), d.get("modo", "")
    return " ".join([d.get("tipo de aire acondicionado", ""),
                     "inverter" if inv.startswith("si") else "on off" if inv.startswith("no") and "aplica" not in inv else "",
                     "frio y calor" if "calor" in modo else "solo frio" if modo == "frio" else ""])


LISTO = r"""() => [...document.querySelectorAll('button')].some(b => /^agregar( al carr(o|ito))?$/i.test((b.textContent || '').replace(/\s+/g, ' ').trim())
    && !b.disabled && b.getAttribute('aria-disabled') !== 'true' && b.getClientRects().length)"""
# Mensajes de la propia ficha. "Stock" suelto no sirve: siempre esta el boton "Consultar Stock".
AGOTADO = re.compile(r"producto (est[aá] )?(agotado|sin stock)|ya no est[aá] disponible|no disponible para (la )?(venta|compra)|sin stock (online|disponible)|^\s*agotado\s*$", re.I | re.M)


def se_puede_comprar(pag, espera=12000):
    """True, False o None si no se pudo saber. El boton a veces tarda: se espera, y si no sale se recarga una vez."""
    for intento in range(2):
        try:
            pag.wait_for_function(LISTO, timeout=espera)
            return True
        except Exception as e:
            if type(e).__name__ != "TimeoutError":
                raise
            if AGOTADO.search(pag.inner_text("body")):
                return False
            if not intento:
                pag.reload(timeout=60000, wait_until="domcontentloaded")
    return None


def btu_ficha(datos):
    """Capacidad en BTU segun la ficha, para los nombres que no la dicen."""
    v = next((v for k, v in datos.items() if plano(k).startswith("capacidad de enfriamiento")), "")
    n = re.sub(r"(?<=\d)[.,\s](?=000\b)", "", v)
    m = re.search(r"\b(\d{4,5})\b", n)
    return int(m.group(1)) if m and 5000 <= int(m.group(1)) <= 60000 else None


def leer_tienda(navegador, sitio, interesa):
    """Solo lo que vende la propia tienda. Lo agotado sale de la lista, y el tracker lo marca agotado."""
    propio, res = plano(sitio["vendedor"]), {}
    pag = navegador.new_page(locale="es-PE", viewport={"width": 1366, "height": 900})

    def abrir(url):
        r = pag.goto(url, timeout=60000, wait_until="domcontentloaded")
        if r and r.status >= 400:
            raise RuntimeError(f"HTTP {r.status}")

    def lista(url):
        abrir(url)
        pag.wait_for_function("/\\bresultados?\\b/i.test(document.body.innerText)", timeout=30000)
        pag.wait_for_timeout(sitio.get("espera_ms", 4000))
        for _ in range(10):
            pag.mouse.wheel(0, 900)
            pag.wait_for_timeout(200)
        return pag.evaluate(TARJETAS)

    try:
        for base in sitio["paginas"]:
            for num in range(1, 6):
                url = base if num == 1 else f"{base}&page={num}"
                cartas = lista(url)
                suyas = [c for c in cartas if plano(c["vendedor"]) == propio]
                if len(cartas) - len(suyas) > len(suyas):
                    raise RuntimeError("no aplicó el filtro de vendedor")
                total = pag.evaluate("(/resultados?\\s*\\((\\d+)\\)|(\\d+)\\s+resultados?/i.exec(document.body.innerText) || []).slice(1).find(Boolean)")
                if not cartas and total != "0":
                    raise RuntimeError("sin productos: cambió la página")
                for nombre in dict.fromkeys(c["nombre"] for c in suyas if interesa(c["nombre"])):
                    c = next(x for x in suyas if x["nombre"] == nombre)
                    if c["url"]:
                        abrir(c["url"])
                    else:                       # la tarjeta no trae link: se abre con un clic
                        if "/product/" in pag.url or "/articulo/" in pag.url:
                            c = next((x for x in lista(url) if x["nombre"] == nombre and plano(x["vendedor"]) == propio), None)
                            if not c:
                                continue
                        pag.locator(f'[data-chapa="{c["n"]}"]').evaluate("e => e.click()")
                        pag.wait_for_url(re.compile(r"/(product|articulo)/\d+"), timeout=30000, wait_until="domcontentloaded")
                    pag.wait_for_function("/vendido por/i.test(document.body.innerText)", timeout=30000)
                    pag.wait_for_timeout(sitio.get("espera_ms", 4000) // 2)
                    hay = se_puede_comprar(pag, sitio.get("espera_boton_ms", 12000))
                    if hay is None:
                        print(f"  sin confirmar, queda como estaba: {nombre[:70]}")
                    pag.wait_for_function("/vendido por/i.test(document.body.innerText)", timeout=30000)
                    f = pag.evaluate(FICHA)
                    if plano(f["vendedor"]).split(" ")[0] != propio:
                        continue
                    link = pag.url.split("?")[0].split("#")[0]
                    p = precio_normal(c["precios"])
                    res[re.search(r"/(?:product|articulo)/(\d+)", link).group(1)] = {
                        "url": link, "nombre": nombre, "marca": c["marca"], "foto": c["foto"] or f["foto"], "precio": p,
                        "antes": de_lista(c["viejo"], p), "promo": promo(c["precios"], c["cmr"] or f["cmr"]),
                        "ficha": nota.leer_ficha([f"{k}: {v}" for k, v in f["datos"].items()], nombre, f["estrellas"], f["votos"]),
                        "rasgos": rasgos_ficha(f["datos"]), "btu": btu_ficha(f["datos"]), "disponible": None if p and hay is None else bool(p and hay)}
                if len(cartas) < 40:
                    break
    finally:
        pag.close()
    return res
