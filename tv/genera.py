#!/usr/bin/env python3
"""Genera l'addon statico "TV Italia": solo canali gratuiti, solo flussi che rispondono."""
import json, re, shutil, subprocess, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

QUI = Path(__file__).parent
ELENCO = "https://raw.githubusercontent.com/Free-TV/IPTV/master/lists/italy.md"
CANALI = ["Rai 1", "Rai 2", "Rai 3", "Rete 4", "Canale 5", "Italia 1", "La7", "TV8", "Nove",
          "20 Mediaset", "Rai 4", "Iris", "Rai 5", "Rai Movie", "Rai Premium", "Cielo",
          "27 Twentyseven", "La 5", "Real Time", "Food Network", "Cine34", "Focus",
          "Discovery Channel", "Giallo", "Top Crime", "BOING", "Rai Gulp", "Rai YoYo",
          "Cartoonito", "Super!", "Rai News 24", "Italia 2", "Sky TG24", "TGCOM 24", "DMAX",
          "Rai Storia", "Mediaset Extra", "HGTV – Home & Garden Tv", "Rai Scuola", "Rai Sport",
          "Turbo", "Sportitalia Plus", "SuperTennis"]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/140.0 Safari/537.36", "Origin": "https://web.nuvio.tv"}


def scarica(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12) as r:
        return r.read(300000).decode("utf-8", "replace"), r.headers.get("Access-Control-Allow-Origin")


def prova(c):
    try:
        testo, cors = scarica(c["url"])
        return c, testo.startswith("#EXTM3U"), cors or "no CORS"
    except Exception as e:
        return c, False, str(e)


def immagine(c):
    """Logo intero su sfondo 16:9 leggibile. Serve ImageMagick solo per i canali nuovi."""
    nome = c["id"].split(":")[1] + ".png"
    f = QUI / "loghi" / nome
    if not f.exists():
        f.parent.mkdir(exist_ok=True)
        dati = subprocess.run(["curl", "-fsSL", "--max-time", "8", "--retry", "2", "-A", "Mozilla/5.0", c["logo"]],
                              capture_output=True).stdout
        if not dati:
            print("logo non scaricato:", c["nome"])
            return c["logo"]
        chiarezza = float(subprocess.run(["magick", "-", "-resize", "1x1!", "-format", "%[fx:intensity]", "info:"], input=dati, capture_output=True, check=True).stdout or 0)
        fondo = "#1b2440" if chiarezza > 0.75 else "#f1f2f6"
        subprocess.run(["magick", "-background", "none", "-", "-trim", "+repage", "-resize", "400x200", "-background", fondo, "-gravity", "center",
                        "-extent", "640x360", "-flatten", "-strip", str(f)], input=dati, check=True)
    return "https://raw.githubusercontent.com/matteogilioli/nuvio-italia/main/tv/loghi/" + nome


def flussi(c):
    diretta = {"name": "TV Italia", "title": "Diretta", "url": c["url"]}
    if not c["nome"].startswith("Rai "):
        return [diretta]
    # La Rai non lascia leggere il flusso ai siti altrui: nel browser serve la sua pagina
    diretta["title"] = "Diretta (app TV e telefono)"
    pagina = "https://www.raiplay.it/dirette/" + c["nome"].lower().replace(" ", "")
    return [diretta, {"name": "RaiPlay", "title": "Apri su RaiPlay (dal sito web)", "externalUrl": pagina}]


def scrivi(percorso, dati):
    f = QUI / percorso
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dati, ensure_ascii=False, indent=1) + "\n")


trovati = {}
for riga in scarica(ELENCO)[0].splitlines():
    m = re.match(r"\|\s*\d+\s*\|\s*(.+?)\s*\|\s*\[>\]\((.+?)\)\s*\|\s*<img[^>]*src=\"(.+?)\"", riga)
    if not m:
        continue
    nome = re.sub(r"\s*[ⒼⓈ]\s*$", "", m[1]).strip()
    # d3k8wzt41aflvx e' un rilancio non ufficiale: si usano solo gli indirizzi delle emittenti
    if nome in CANALI and "d3k8wzt41aflvx" not in m[2]:
        trovati.setdefault(nome, {"nome": nome, "url": m[2], "logo": m[3],
                                  "id": "tvitalia:" + re.sub(r"[^a-z0-9]+", "-", nome.lower()).strip("-")})
with ThreadPoolExecutor(12) as ex:
    esiti = list(ex.map(prova, [trovati[n] for n in CANALI if n in trovati]))
buoni = [c for c, ok, _ in esiti if ok]
for c, ok, nota in esiti:
    print("OK " if ok else "NO ", c["nome"], nota)
print("assenti:", [n for n in CANALI if n not in trovati])
if len(buoni) < 10:
    raise SystemExit("Troppi canali non rispondono: non cambio niente")

with ThreadPoolExecutor(6) as ex:
    immagini = list(ex.map(immagine, buoni))
for d in ("catalog", "meta", "stream"):
    shutil.rmtree(QUI / d, ignore_errors=True)
scrivi("manifest.json", {"id": "it.nuvio-italia.tv", "version": "1.0.2", "name": "TV Italia",
    "description": "Canali italiani gratuiti in diretta", "types": ["tv"], "idPrefixes": ["tvitalia:"],
    "resources": ["catalog", "meta", "stream"],
    "catalogs": [{"type": "tv", "id": "tv-italia", "name": "Canali in diretta"}]})
metas = []
for c, img in zip(buoni, immagini):
    base = {"id": c["id"], "type": "tv", "name": c["nome"], "poster": img, "background": img,
            "posterShape": "landscape", "description": f"{c['nome']} in diretta", "genres": ["TV in diretta"]}
    metas.append(base)
    scrivi(f"meta/tv/{c['id']}.json", {"meta": base})
    scrivi(f"stream/tv/{c['id']}.json", {"streams": flussi(c)})
scrivi("catalog/tv/tv-italia.json", {"metas": metas})
print(len(buoni), "canali")
