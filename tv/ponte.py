#!/usr/bin/env python3
"""Ponte di casa: fa aprire Rai e Pluto TV anche nel sito di Nuvio.

I loro flussi non si lasciano leggere dagli altri siti, e la Rai li lega all'indirizzo di chi li chiede.
Il ponte passa tutte le liste; per la Rai anche il video, per Pluto il video va dritto al browser.
Parte solo dai canali di canali.json e firma ogni indirizzo interno: non e' un proxy aperto.
"""
import base64, hashlib, hmac, json, os, re, time, urllib.error, urllib.request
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


def firma(b):
    return hmac.new(SEGRETO.encode(), b.encode(), hashlib.sha256).hexdigest()[:32]


def interno(url, fine):
    b = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    return f"{BASE}/p/{firma(b)}/{b}{fine}"


def riscrivi(testo, vero, tutto):
    """Liste sempre dal ponte; chiavi e video solo se tutto=True (Rai)."""
    master, righe = "#EXT-X-STREAM-INF" in testo, []

    def nuovo(u, e_lista):
        u = urljoin(vero, u)
        est = re.search(r"\.(ts|aac|mp4|m4s|key|vtt)$", urlsplit(u).path)
        fine = ".m3u8" if e_lista else est[0] if est else ".ts"
        return interno(u, ("-t" if tutto else "-l") + fine) if e_lista or tutto else u

    for r in testo.splitlines():
        if r.startswith("#"):
            r = re.sub(r'URI="([^"]+)"', lambda m: f'URI="{nuovo(m[1], master and "KEY" not in r)}"', r)
        elif r.strip():
            r = nuovo(r.strip(), master)
        righe.append(r)
    return ("\n".join(righe) + "\n").encode()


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

    def passa(self, url, tutto):
        testate = dict(UA)
        if self.headers.get("Range"):
            testate["Range"] = self.headers["Range"]
        try:
            r = urllib.request.urlopen(urllib.request.Request(url, headers=testate), timeout=12)
        except urllib.error.HTTPError as e:
            return self.rispondi(e.code)
        except Exception:
            return self.rispondi(502)
        with r:
            primo = r.read(65536)
            if primo.startswith(b"#EXTM3U"):
                testo = (primo + r.read(3_000_000)).decode("utf-8", "replace")
                return self.rispondi(200, riscrivi(testo, r.url, tutto), "application/vnd.apple.mpegurl")
            self.send_response(r.status)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range")
            for n in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                if r.headers.get(n):
                    self.send_header(n, r.headers[n])
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                while primo:
                    self.wfile.write(primo)
                    primo = r.read(65536)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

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
        m = re.fullmatch(r"/p/([0-9a-f]{32})/([A-Za-z0-9_-]+)-([tl])\.(m3u8|ts|aac|mp4|m4s|key|vtt)", p)
        if m:
            if not hmac.compare_digest(m[1], firma(m[2])):
                return self.rispondi(404)
            return self.passa(base64.urlsafe_b64decode(m[2] + "===").decode(), m[3] == "t")
        m = re.fullmatch(r"/([a-z0-9-]+)\.m3u8", p)
        if m and m[1] in canali():
            return self.passa(canali()[m[1]], "mediapolis" in canali()[m[1]])
        self.rispondi(404)

    do_HEAD = do_GET

    def log_message(self, *a):
        pass


ThreadingHTTPServer(("127.0.0.1", PORTA), Ponte).serve_forever()
