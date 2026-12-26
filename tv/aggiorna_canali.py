#!/usr/bin/env python3
"""Riscrive canali.json: canali di TV Italia piu' quelli gratuiti di Zappr, solo se il flusso risponde.

Va lanciato dall'Italia, perche' molti flussi rifiutano gli altri Paesi. Poi: node loghi.mjs
Restano fuori i flussi protetti da chiavi, quelli per adulti, http e quelli che passano dai server di Zappr.
"""
import json, re, sys, unicodedata, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

QUI = Path(__file__).parent
ZAPPR = "https://channels.zappr.stream/it/"
LOGHI = "https://raw.githubusercontent.com/ZapprTV/channels/main/logos/it/optimized/"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/140.0 Safari/537.36", "Origin": "https://web.nuvio.tv"}
REGIONI = {"abruzzo": "Abruzzo", "basilicata": "Basilicata", "bolzano": "Alto Adige", "calabria": "Calabria",
           "campania": "Campania", "er": "Emilia-Romagna", "fvg": "Friuli-Venezia Giulia", "lazio": "Lazio",
           "liguria": "Liguria", "lombardia": "Lombardia", "marche": "Marche", "molise": "Molise",
           "piemonte": "Piemonte", "puglia": "Puglia", "sardegna": "Sardegna", "sicilia": "Sicilia",
           "toscana": "Toscana", "trento": "Trentino", "umbria": "Umbria", "vda": "Valle d'Aosta", "veneto": "Veneto"}


def apri(url, limite=None, secondi=6):
    r = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=secondi)
    with r:
        return r.read(limite) if limite else r.read(), r.url, r.headers


def leggi(url):
    return json.loads(apri(url, secondi=20)[0])


def slug(t):
    t = unicodedata.normalize("NFKD", t.replace("+", " piu ")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def prova(c):
    """Segue master, variante e primo pezzo di video. Dice anche se un sito puo' leggere il flusso."""
    if c.get("pagina") and not c.get("url"):
        return True, True
    for _ in range(2):
        try:
            url, web = quote(c["url"], safe=":/?&=%#+,;@!$'()*~[]"), True
            for _ in range(4):
                dati, vero, testate = apri(url, 200000)
                web = web and bool(testate.get("Access-Control-Allow-Origin"))
                if not dati.startswith(b"#EXTM3U"):
                    tipo = testate.get("Content-Type", "")
                    return len(dati) > 1000 and "html" not in tipo, web or c["gruppo"] == "radio"
                righe = [x.strip() for x in dati.decode("utf-8", "replace").splitlines()]
                righe = [x for x in righe if x and not x.startswith("#")]
                if not righe:
                    return False, False
                url = urljoin(vero, righe[-1])
        except Exception:
            continue
    if c.get("fisso"):
        try:
            return apri(c["url"], 2000)[0].startswith(b"#EXTM3U"), True
        except Exception:
            pass
    return (True, False) if c["gruppo"] == "pluto" else (False, False)


vecchi = json.loads((QUI / "base.json").read_text())
canali, visti = [], set()


def aggiungi(nome, gruppo, url=None, logo=None, guida=None, regione=None, pagina=None):
    chiave = (url if "relinker" in url else url.split("?")[0]) if url else pagina
    if chiave in visti:
        if regione:
            for c in canali:
                if regione not in c["regioni"] and (c["url"] or "").split("?")[0] == chiave and c["gruppo"] == "locali":
                    c["regioni"].append(regione)
        return
    visti.add(chiave)
    canali.append({"nome": nome.strip(), "gruppo": gruppo, "url": url, "logo": logo, "guida": guida,
                   "regioni": [regione] if regione else [], "pagina": pagina})


def zappr(lista, elenco, regione=None, padre=None):
    for x in lista:
        if x.get("adult") or (padre or {}).get("adult") is True:
            continue
        url, nome = x.get("url") or "", x.get("name") or ""
        ok = nome and url.startswith("https://") and x.get("type") in ("hls", "audio") and not x.get("license") \
            and "dailymotion.com" not in url
        if ok:
            logo = x.get("logo") or ""
            if logo and not logo.startswith("http"):
                logo = LOGHI + quote(logo if logo.endswith(".svg") else logo + ".webp")
            g = x.get("epg") or {}
            guida = [elenco, g["source"], str(g["id"])] if g.get("source") and g.get("id") else None
            radio = x.get("radio") or x["type"] == "audio"
            if not (elenco == "it/dtt/national" and slug(nome) in noti and not radio):
                aggiungi(nome, "radio" if radio else ("locali" if regione else "tv"), url, logo, guida, regione)
        zappr(x.get("hbbtv") or [], elenco, regione, x)


for c in vecchi:
    aggiungi(c["nome"], "tv", c["url"], c["logo"], c.get("guida"), pagina=c.get("pagina"))
    canali[-1]["fisso"] = True
noti = {slug(c["nome"]) for c in vecchi} | {"discovery", "discovery-turbo", "hgtv-home-garden", "sportitalia"}
with ThreadPoolExecutor(8) as ex:
    nazionale = ex.submit(leggi, ZAPPR + "dtt/national.json")
    fast = ex.submit(leggi, "https://fast.zappr.stream/it/channels.json")
    regionali = {r: ex.submit(leggi, ZAPPR + f"dtt/regional/{r}.json") for r in REGIONI}
zappr(nazionale.result()["channels"], "it/dtt/national")
nomi_tv = {slug(c["nome"]) for c in canali} | noti | {"la-7"}
for x in fast.result()["channels"]:
    if not x.get("url") or x.get("license") or slug(x["name"]) in nomi_tv:
        continue
    guida = ["it/dtt/national", x["epg"]["source"], x["epg"]["id"]] if x.get("epg") else None
    if x["type"] == "hls":
        aggiungi(x["name"], "samsung", x["url"], x["logo"], guida)
    elif "pluto.tv" in x["url"]:
        aggiungi(x["name"], "pluto", f"https://jmp2.uk/plu-{x['epg']['id']}.m3u8", x["logo"], guida, pagina="https://pluto.tv/it/live-tv/" + x["epg"]["id"])
for r, f in regionali.items():
    zappr(f.result()["channels"], f"it/dtt/regional/{r}", REGIONI[r])

with ThreadPoolExecutor(120) as ex:
    esiti = list(ex.map(prova, canali))
buoni, ids = [], set()
for c, (ok, web) in zip(canali, esiti):
    if not ok:
        continue
    base = i = slug(c["nome"]) or "canale"
    n = 2
    while i in ids:
        i, n = f"{base}-{n}", n + 1
    ids.add(i)
    buoni.append({"id": i, **{k: v for k, v in c.items() if v and k != "fisso"}, "web": web and not any(h in (c["url"] or "") for h in ("mediapolis.rai.it", "jmp2.uk"))})
conta = lambda l: {g: sum(c["gruppo"] == g for c in l) for g in ("tv", "samsung", "pluto", "locali", "radio")}
print("trovati", conta(canali), "\nfunzionano", conta(buoni), "\nnon leggibili dal sito", conta([c for c in buoni if not c["web"]]))
print("tv scartati:", [c["nome"] for c, (ok, _) in zip(canali, esiti) if not ok and c["gruppo"] == "tv"])
if len(buoni) < 200:
    sys.exit("Troppo pochi canali rispondono: non cambio niente")
(QUI / "canali.json").write_text(json.dumps(buoni, ensure_ascii=False, indent=1) + "\n")
