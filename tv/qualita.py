#!/usr/bin/env python3
"""Aggiunge a canali.json l'altezza massima dichiarata da ogni flusso (per esempio 1080)."""
import json, re, sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

F = Path(__file__).parent / "canali.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/140.0 Safari/537.36"}


def misura(url):
    try:
        with urlopen(Request(quote(url, safe=":/?&=%#+,;@!$'()*~[]"), headers=UA), timeout=6) as r:
            testo = r.read(100000).decode("utf-8", "replace")
        return max((int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", testo)), default=0)
    except Exception:
        return 0


if __name__ == "__main__":
    canali = json.loads(F.read_text())
    video = [c for c in canali if c.get("url") and c["gruppo"] != "radio"]
    with ThreadPoolExecutor(80) as ex:
        for c, h in zip(video, ex.map(lambda c: misura(c["url"]), video)):
            c.pop("altezza", None)
            if h:
                c["altezza"] = h
    F.write_text(json.dumps(canali, ensure_ascii=False, indent=1) + "\n")
    print(sorted(Counter(c.get("altezza", 0) for c in video).items()))
