#!/usr/bin/env python3
"""Genera in una cartella l'addon TV Italia da canali.json, con la guida TV di Zappr.

    python3 genera.py CARTELLA [--cache CARTELLA]

Lo lancia GitHub Actions ogni mezz'ora. La guida si riscarica al massimo ogni 4 ore, come la aggiorna Zappr.
"""
import argparse, json, shutil, sys, time, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

QUI = Path(__file__).parent
BASE = "https://matteogilioli.github.io/nuvio-italia/tv/"
ROMA = ZoneInfo("Europe/Rome")
CATALOGHI = [("tv", "tv-italia", "Canali in diretta"), ("samsung", "tv-samsung", "Film, serie e sport gratis"),
             ("pluto", "tv-pluto", "Pluto TV"), ("locali", "tv-locali", "Canali locali"), ("radio", "tv-radio", "Radio")]

a = argparse.ArgumentParser()
a.add_argument("cartella", type=Path)
a.add_argument("--cache", type=Path, default=Path("/tmp/guida-tv"))
args = a.parse_args()
adesso = time.time() * 1000
canali = json.loads((QUI / "canali.json").read_text())


def guida(elenco):
    f = args.cache / (elenco.replace("/", "_") + ".json")
    if not f.exists() or time.time() - f.stat().st_mtime > 4 * 3600:
        try:
            r = urllib.request.Request(f"https://epg.zappr.stream/{elenco}.json", headers={"User-Agent": "Mozilla/5.0"})
            dati = urllib.request.urlopen(r, timeout=60).read()
            json.loads(dati)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(dati)
        except Exception as e:
            print(f"guida {elenco} non aggiornata: {e}", file=sys.stderr)
    return json.loads(f.read_bytes()) if f.exists() else {}


elenchi = sorted({c["guida"][0] for c in canali if c.get("guida")})
with ThreadPoolExecutor(6) as ex:
    guide = dict(zip(elenchi, ex.map(guida, elenchi)))


def guida_xml(nome):
    """Samsung e Pluto pubblicano poche ore alla volta: si leggono ogni volta dalla fonte usata da Zappr."""
    canali_xml = {}
    try:
        u = f"https://raw.githubusercontent.com/matthuisman/i.mjh.nz/refs/heads/master/{nome}/it.xml"
        radice = ET.fromstring(urllib.request.urlopen(u, timeout=60).read())
    except Exception as e:
        print(f"guida {nome} non aggiornata: {e}", file=sys.stderr)
        return {}
    ms = lambda t: datetime.strptime(t, "%Y%m%d%H%M%S %z").timestamp() * 1000
    for x in radice.iter("programme"):
        icona = x.find("icon")
        canali_xml.setdefault(x.get("channel"), []).append({
            "name": (x.findtext("title") or "").strip(), "description": x.findtext("desc") or "",
            "startTime": {"unix": ms(x.get("start"))}, "endTime": {"unix": ms(x.get("stop"))},
            "image": icona.get("src") if icona is not None else ""})
    return canali_xml


for fonte, nome in (("samsungtvplus", "SamsungTVPlus"), ("plutotv", "PlutoTV")):
    fresca = guida_xml(nome)
    if fresca:
        guide.setdefault("it/dtt/national", {})[fonte] = fresca


def programmi(c):
    if not c.get("guida"):
        return []
    elenco, fonte, i = c["guida"]
    lista = (guide.get(elenco, {}).get(fonte) or {}).get(i) or []
    buoni = [p for p in lista if p.get("name") and p.get("startTime") and p.get("endTime")]
    uniti = []
    for p in sorted(buoni, key=lambda p: p["startTime"]["unix"]):
        # la fonte spezza lo stesso programma a ogni pubblicita'
        if uniti and uniti[-1]["name"] == p["name"] and p["startTime"]["unix"] - uniti[-1]["endTime"]["unix"] < 900000:
            uniti[-1] = {**uniti[-1], "endTime": p["endTime"]}
        else:
            uniti.append(p)
    return [p for p in uniti if p["endTime"]["unix"] > adesso][:12]


def ora(p):
    return datetime.fromtimestamp(p["startTime"]["unix"] / 1000, ROMA).strftime("%H:%M")


def scrivi(percorso, dati):
    f = args.cartella / percorso
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dati, ensure_ascii=False, separators=(",", ":")))


shutil.copytree(QUI / "loghi", args.cartella / "loghi", dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.png"))
per_gruppo, con_guida = {g: [] for g, _, _ in CATALOGHI}, 0
for c in canali:
    prog = programmi(c)
    logo = f"{BASE}loghi/{c['id']}.webp"
    breve = {"id": "tvitalia:" + c["id"], "type": "tv", "name": c["nome"], "poster": logo, "background": logo,
             "posterShape": "landscape", "genres": c.get("regioni") or ["Diretta"], "description": c["nome"] + " in diretta"}
    intero = dict(breve)
    if prog:
        con_guida += 1
        in_onda = prog[0]["startTime"]["unix"] <= adesso
        righe = [f"{ora(p)}  {p['name']}" for p in prog]
        breve["description"] = "  •  ".join(righe[:3])
        trama = (prog[0].get("description") or "").strip() if in_onda else ""
        intero["description"] = ("IN ONDA  " if in_onda else "") + "\n".join(righe[:1]) + (f"\n{trama[:400]}" if trama else "") \
            + ("\n\nPIÙ TARDI\n" + "\n".join(righe[1:]) if righe[1:] else "")
        if in_onda and str(prog[0].get("image") or "").startswith("https://"):
            breve["background"] = intero["background"] = prog[0]["image"]
    per_gruppo[c["gruppo"]].append(breve)
    scrivi(f"meta/tv/{breve['id']}.json", {"meta": intero})
    flussi = []
    if c.get("url"):
        titolo = "Diretta" if c["web"] else "Diretta (app TV e telefono)"
        h = c.get("altezza", 0)
        q = "4K" if h >= 2000 else f"Full HD {h}p" if h >= 1080 else f"HD {h}p" if h >= 720 else f"{h}p" if h else ""
        flussi.append({"name": "TV Italia" + (f"\n{q}" if q else ""), "title": titolo + (f" · fino a {q}" if q else ""), "url": c["url"]})
    if c.get("pagina"):
        sito = "RaiPlay" if "raiplay" in c["pagina"] else "Pluto TV"
        flussi.append({"name": sito, "title": f"Apri su {sito}", "externalUrl": c["pagina"]})
    scrivi(f"stream/tv/{breve['id']}.json", {"streams": flussi})

voci = []
for gruppo, i, nome in CATALOGHI:
    voce = {"type": "tv", "id": i, "name": nome}
    metas = per_gruppo[gruppo]
    if gruppo == "locali":
        regioni = sorted({r for m in metas for r in m["genres"]})
        voce |= {"extra": [{"name": "genre", "options": regioni}], "genres": regioni, "extraSupported": ["genre"]}
        for r in regioni:
            scrivi(f"catalog/tv/{i}/genre={r}.json", {"metas": [m for m in metas if r in m["genres"]]})
    scrivi(f"catalog/tv/{i}.json", {"metas": metas})
    voci.append(voce)
scrivi("manifest.json", {"id": "it.nuvio-italia.tv", "version": "2.0.0", "name": "TV Italia",
                         "description": "Canali italiani gratuiti in diretta, con la guida TV",
                         "types": ["tv"], "idPrefixes": ["tvitalia:"], "resources": ["catalog", "meta", "stream"],
                         "catalogs": voci})
print(len(canali), "canali,", con_guida, "con la guida;", {g: len(m) for g, m in per_gruppo.items()})
if con_guida < 50:
    sys.exit("Guida quasi vuota: non pubblico")
