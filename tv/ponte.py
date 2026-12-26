#!/usr/bin/env python3
"""Ponte di casa: fa aprire Rai e Pluto TV anche nel sito di Nuvio.

I loro indirizzi iniziali non si lasciano leggere dagli altri siti. Il ponte scarica solo la prima lista del
flusso e la restituisce con gli indirizzi completi: il video va dritto dall'emittente al browser.
Accetta soltanto i canali di canali.json, quindi non e' un proxy aperto. Ascolta su 127.0.0.1.
"""
import json, os, re, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urljoin, urlsplit

PORTA = int(os.environ.get("PORTA", "8791"))
BASE = os.environ["BASE"].rstrip("/")  # indirizzo https pubblico, con in fondo una parte segreta
SEGRETO = urlsplit(BASE).path
if len(SEGRETO) < 20:
    raise SystemExit("BASE deve finire con una parte segreta lunga")
CANALI = "https://raw.githubusercontent.com/matteogilioli/nuvio-italia/main/tv/canali.json"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"}
MANIFEST = {"id": "it.nuvio-italia.ponte", "version": "1.0.0", "name": "TV Italia (casa)",
            "description": "Apre Rai e Pluto TV dentro il sito di Nuvio, tramite il Raspberry di casa",
            "types": ["tv"], "idPrefixes": ["tvitalia:"], "resources": ["stream"], "catalogs": []}
memoria = {"quando": 0, "canali": {}}


def scarica(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=12) as r:
        return r.read(3_000_000), r.url


def canali():
    if time.time() - memoria["quando"] > 3600:
        try:
            memoria["canali"] = {c["id"]: c["url"] for c in json.loads(scarica(CANALI)[0]) if c.get("url")
                                 and re.match(r"https://(mediapolis\.rai\.it|jmp2\.uk)/", c["url"])}
            memoria["quando"] = time.time()
        except Exception as e:
            print("elenco non aggiornato:", type(e).__name__, flush=True)
    return memoria["canali"]


def lista(url):
    dati, vero = scarica(url)
    testo = dati.decode("utf-8", "replace")
    if not testo.startswith("#EXTM3U"):
        raise ValueError("non e' una lista")
    righe = []
    for r in testo.splitlines():
        if r.startswith("#"):
            r = re.sub(r'URI="([^"]+)"', lambda m: f'URI="{urljoin(vero, m[1])}"', r)
        elif r.strip():
            r = urljoin(vero, r.strip())
        righe.append(r)
    return "\n".join(righe) + "\n"


class Ponte(BaseHTTPRequestHandler):
    def rispondi(self, codice, corpo=b"", tipo="application/json"):
        self.send_response(codice)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def do_OPTIONS(self):
        self.rispondi(204)

    def do_GET(self):
        p = unquote(self.path.split("?")[0])
        if not p.startswith(SEGRETO + "/"):
            return self.rispondi(404)
        p = p[len(SEGRETO):]
        if p == "/manifest.json":
            return self.rispondi(200, json.dumps(MANIFEST).encode())
        m = re.fullmatch(r"/stream/tv/tvitalia:([a-z0-9-]+)\.json", p)
        if m:
            f = [{"name": "TV Italia\ncasa", "title": "Diretta (sito web)", "url": f"{BASE}/{m[1]}.m3u8"}] if m[1] in canali() else []
            return self.rispondi(200, json.dumps({"streams": f}).encode())
        m = re.fullmatch(r"/([a-z0-9-]+)\.m3u8", p)
        if m and m[1] in canali():
            try:
                return self.rispondi(200, lista(canali()[m[1]]).encode(), "application/vnd.apple.mpegurl")
            except Exception as e:
                print(m[1], type(e).__name__, flush=True)
                return self.rispondi(502)
        self.rispondi(404)

    do_HEAD = do_GET

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", PORTA), Ponte).serve_forever()
