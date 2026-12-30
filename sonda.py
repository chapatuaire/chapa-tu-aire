import json,re,tracker as t
c=json.load(open("config.json"));b=c["busquedas"][0]
for tienda,base in c["tiendas"].items():
    try:L,_=t.buscar(base,b)
    except Exception as e:print("X",tienda,e);continue
    for p in L:
        try:
            if not t.ofertas(tienda,b,[p]):continue
        except Exception:continue
        es={k:(p.get(k) or [""])[0][:160] for k in p.get("allSpecifications") or []}
        print("V"+json.dumps([tienda,p["productName"],p.get("brand"),p["link"],es,re.sub(r"<[^>]+>"," ",p.get("description") or "")[:500]],ensure_ascii=False))
from playwright.sync_api import sync_playwright as sp
JS="""()=>({t:[...document.querySelectorAll('tr,dl>div,[class*=spec] li')].map(r=>r.innerText.replace(/\\s+/g,' ').trim()).filter(x=>x&&x.length<160).slice(0,70),r:(document.body.innerText.match(/\\b[1-5]\\.\\d\\s*\\(\\d+\\)/g)||[]).slice(0,3),ld:[...document.querySelectorAll('script[type="application/ld+json"]')].map(s=>(s.textContent.match(/"aggregateRating"[^}]*}/)||[''])[0]).filter(Boolean),l:[...new Set(document.body.innerText.split('\\n').map(x=>x.trim()).filter(x=>x.length<140&&/seer|\\bdb\\b|dba|eficien|garant|r-?32|r410|consumo|kwh|estrellas/i.test(x)))].slice(0,30)})"""
with sp() as pw:
    n=pw.chromium.launch(channel="chrome");p=n.new_page(locale="es-PE",viewport=dict(width=1366,height=900))
    for u in json.load(open("urls.json")):
        try:
            p.goto(u,timeout=45000,wait_until="domcontentloaded");p.wait_for_timeout(3500)
            print("F"+json.dumps([u,p.title(),p.evaluate(JS)],ensure_ascii=False))
        except Exception as e:print("X",u,str(e)[:80])
