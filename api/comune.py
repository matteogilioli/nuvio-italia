"""Parti comuni ai tre script: credenziali, HTTP, file privati, differenze, get e set."""

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SECURITY = "/usr/bin/security"
KEYCHAIN_SERVICE = "streaming-setup-api"
USER_AGENT = "streaming-setup-api/1.0"
TIMEOUT = 90
MAX_RIGHE = 60

USCITA_ERRORE = 1
USCITA_VERIFICA = 3


class Errore(Exception):
    """Errore da mostrare all'utente senza traccia."""


class ErroreHTTP(Errore):
    def __init__(self, messaggio, stato=None, codice=None):
        super().__init__(messaggio)
        self.stato = stato
        self.codice = codice


# --- Riservatezza -----------------------------------------------------------

_segreti = set()
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s\"'<>]+", re.I)
_UUID = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b", re.I)
_EMAIL = re.compile(r"[^\s@\"'<>:/]+@[^\s@\"'<>:/]+\.[a-z]{2,}", re.I)
_LUNGO = re.compile(r"[A-Za-z0-9_+/=.\-]{24,}")
_NOME_CAMPO = re.compile(r"[a-z]+(?:[_.][a-z]+\d{0,2})+")  # per esempio next_episode_threshold_percent_v2
_NOME_SENSIBILE = re.compile(
    r"pass|secret|token|api_?key|access_?key|credential|cookie|webhook|(^|_)pin($|_)|Pin$|^auth|Key$", re.I
)


def oscura(testo):
    """Toglie da un testo destinato al terminale credenziali, indirizzi, UUID, email e token."""
    testo = str(testo)
    for segreto in sorted(_segreti, key=len, reverse=True):
        testo = testo.replace(segreto, "<riservato>")
    testo = _URL.sub("<url>", testo)
    testo = _UUID.sub("<uuid>", testo)
    testo = _EMAIL.sub("<email>", testo)

    def token(trovato):
        parola = trovato.group(0)
        if _NOME_CAMPO.fullmatch(parola) or not re.search(r"\d", parola):
            return parola
        return "<token>"

    return _LUNGO.sub(token, testo)


def registra_segreti(dati, sensibile=False):
    """Ricorda i valori riservati di un documento, così oscura() li toglie anche dagli errori del server."""
    if isinstance(dati, dict):
        for chiave, valore in dati.items():
            registra_segreti(valore, sensibile or bool(_NOME_SENSIBILE.search(chiave)))
    elif isinstance(dati, list):
        for valore in dati:
            registra_segreti(valore, sensibile)
    elif sensibile and isinstance(dati, str) and len(dati) >= 6:
        _segreti.add(dati)


def credenziale(nome):
    """Legge NOME dall'ambiente, dal file indicato in NOME_FILE o dal Portachiavi, in quest'ordine."""
    valore = os.environ.get(nome)
    if not valore and os.environ.get(nome + "_FILE"):
        try:
            valore = Path(os.environ[nome + "_FILE"]).expanduser().read_text("utf-8").rstrip("\r\n")
        except (OSError, UnicodeDecodeError):
            raise Errore(f"Non riesco a leggere il file indicato da {nome}_FILE.") from None
    if not valore:
        valore = _dal_portachiavi(nome)
    if not valore:
        raise Errore(
            f"Manca la credenziale {nome}. Impostala nella variabile {nome}, in un file indicato da {nome}_FILE "
            f"o nel Portachiavi (servizio «{KEYCHAIN_SERVICE}», account «{nome}»)."
        )
    if len(valore) >= 4:
        _segreti.add(valore)
    return valore


def _dal_portachiavi(nome):
    try:
        esito = subprocess.run(
            [SECURITY, "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", nome, "-g"],
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if esito.returncode:
        return None
    # Con -g la password esce su stderr: fra virgolette, oppure in esadecimale se non è ASCII.
    # Con -w le due forme non si distinguerebbero.
    for riga in esito.stderr.decode("utf-8", "replace").splitlines():
        esadecimale = re.match(r"password: 0x([0-9A-Fa-f]+)", riga)
        if esadecimale:
            try:
                return bytes.fromhex(esadecimale.group(1)).decode("utf-8")
            except ValueError:
                raise Errore(f"La voce {nome} del Portachiavi non è testo UTF-8.") from None
        semplice = re.match(r'password: "(.*)"$', riga)
        if semplice:
            return semplice.group(1)
    return None


# --- HTTP -------------------------------------------------------------------


class _NienteRinvii(urllib.request.HTTPRedirectHandler):
    """urllib ripeterebbe l'intestazione Authorization verso l'host di destinazione."""

    def redirect_request(self, *args, **kwargs):
        return None


_apri = urllib.request.build_opener(_NienteRinvii)


def indirizzo_base(variabile, predefinito):
    base = (os.environ.get(variabile) or predefinito).rstrip("/")
    parti = urllib.parse.urlsplit(base)
    locale = parti.hostname in ("127.0.0.1", "localhost", "::1")
    if not parti.hostname or parti.scheme not in ("https", "http") or (parti.scheme == "http" and not locale):
        raise Errore(f"{variabile} deve essere un indirizzo https (http solo verso questo computer).")
    if parti.username or parti.password or parti.query or parti.fragment:
        raise Errore(f"{variabile} deve contenere solo l'indirizzo del servizio, senza credenziali o parametri.")
    return base


def richiesta(metodo, url, descrizione, intestazioni=None, corpo=None):
    """Esegue una richiesta e restituisce il JSON. `descrizione` finisce nei messaggi al posto dell'URL."""
    testate = {"Accept": "application/json", "User-Agent": USER_AGENT, **(intestazioni or {})}
    dati = None
    if corpo is not None:
        dati = json.dumps(corpo, allow_nan=False).encode("ascii")
        testate["Content-Type"] = "application/json"
    domanda = urllib.request.Request(url, data=dati, headers=testate, method=metodo)
    try:
        with _apri.open(domanda, timeout=TIMEOUT) as risposta:
            grezzo = risposta.read()
    except urllib.error.HTTPError as errore:
        with errore:
            messaggio, codice = _leggi_errore(errore)
        raise ErroreHTTP(f"{descrizione}: HTTP {errore.code}. {messaggio}".strip(), errore.code, codice) from None
    except (OSError, urllib.error.URLError, ValueError) as errore:
        motivo = getattr(errore, "reason", None) or type(errore).__name__
        raise ErroreHTTP(f"{descrizione}: nessuna risposta valida ({oscura(motivo)}).") from None
    if not grezzo.strip():
        return None
    try:
        return json.loads(grezzo)
    except ValueError:
        raise ErroreHTTP(f"{descrizione}: la risposta non è JSON.") from None


def _leggi_errore(errore):
    try:
        corpo = json.loads(errore.read())
    except (OSError, ValueError):
        corpo = None
    if not isinstance(corpo, dict):
        return "", None
    interno = corpo.get("error")
    fonte = interno if isinstance(interno, dict) else corpo
    testo = next((fonte[k] for k in ("message", "msg", "error_description", "error") if isinstance(fonte.get(k), str)), "")
    codice = fonte.get("error_code") or fonte.get("code") or (interno if isinstance(interno, str) else None)
    return oscura(testo)[:400], str(codice) if codice else None


# --- File -------------------------------------------------------------------


def scrivi_privato(percorso, dati, sovrascrivi=False):
    """Scrive un JSON leggibile solo dal proprietario; di norma rifiuta un file già esistente."""
    percorso = Path(percorso).expanduser()
    try:
        testo = json.dumps(dati, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    except UnicodeEncodeError:
        testo = json.dumps(dati, indent=2, allow_nan=False).encode("ascii")
    destinazione = percorso.with_name(f".{percorso.name}.{os.getpid()}.tmp") if sovrascrivi else percorso
    try:
        percorso.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        descrittore = os.open(destinazione, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descrittore, "wb") as uscita:
            uscita.write(testo + b"\n")
        if sovrascrivi:
            os.replace(destinazione, percorso)
    except FileExistsError:
        raise Errore(f"{destinazione} esiste già: scegli un altro nome o aggiungi --force.") from None
    except OSError as errore:
        raise Errore(f"Non riesco a scrivere {percorso}: {errore.strerror}.") from None
    return percorso


def leggi_json(percorso):
    try:
        dati = json.loads(Path(percorso).expanduser().read_text("utf-8-sig"))
        json.dumps(dati, allow_nan=False)
    except OSError as errore:
        raise Errore(f"Non riesco a leggere {percorso}: {errore.strerror}.") from None
    except ValueError:
        raise Errore(f"{percorso} non è un file JSON valido.") from None
    if not isinstance(dati, dict):
        raise Errore(f"{percorso} deve contenere un oggetto JSON.")
    return dati


def adesso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- Differenze -------------------------------------------------------------


def uguali(a, b):
    """Come ==, ma non confonde True con 1."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(uguali(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(uguali(x, y) for x, y in zip(a, b))
    return a == b


def _chiavi(lista):
    """Identità stabile degli elementi di una lista, se esiste ed è univoca."""
    if not all(isinstance(x, dict) for x in lista):
        return None
    for campi in (("instanceId",), ("id", "type"), ("id",), ("url",)):
        chiavi = [tuple(str(x.get(c)) for c in campi) for x in lista]
        if all(all(x.get(c) is not None for c in campi) for x in lista) and len(set(chiavi)) == len(chiavi):
            yield campi, chiavi


def _etichetta(elemento, posizione):
    if isinstance(elemento, dict):
        for campo in ("name", "title", "id", "instanceId"):
            if isinstance(elemento.get(campo), str) and elemento[campo].strip():
                return "«" + oscura(elemento[campo].strip())[:60] + "»"
    return f"n. {posizione + 1}"


def _valore(nome, valore):
    if _NOME_SENSIBILE.search(nome) or isinstance(valore, str):
        return None
    if valore is None or isinstance(valore, (bool, int, float)):
        return json.dumps(valore)
    return None


def differenze(prima, dopo, percorso="", nome=""):
    """Elenco di righe leggibili. Mostra solo booleani e numeri: mai testi, che possono essere segreti."""
    if uguali(prima, dopo):
        return []
    qui = percorso or "tutto"
    if isinstance(prima, dict) and isinstance(dopo, dict):
        righe = []
        for chiave in list(prima) + [k for k in dopo if k not in prima]:
            sotto = f"{percorso}.{oscura(chiave)}" if percorso else oscura(chiave)
            if chiave not in dopo:
                avviso = "  ATTENZIONE: credenziale" if _NOME_SENSIBILE.search(chiave) and prima[chiave] else ""
                righe.append(f"- {sotto}: tolto{avviso}")
            elif chiave not in prima:
                righe.append(f"+ {sotto}: aggiunto")
            else:
                # Dentro un campo riservato resta riservato tutto.
                righe += differenze(prima[chiave], dopo[chiave], sotto, nome if _NOME_SENSIBILE.search(nome) else chiave)
        return righe
    if isinstance(prima, list) and isinstance(dopo, list):
        nuove = dict(_chiavi(dopo) or [])
        for campi, vecchie in _chiavi(prima) or []:
            if campi in nuove:
                return _differenze_elenco(prima, dopo, vecchie, nuove[campi], qui, nome)
        return [f"~ {qui}: elenco cambiato, da {len(prima)} a {len(dopo)} elementi"]
    a, b = _valore(nome, prima), _valore(nome, dopo)
    if a is not None and b is not None:
        return [f"~ {qui}: {a} → {b}"]
    if _NOME_SENSIBILE.search(nome) and prima and not dopo:
        return [f"~ {qui}: svuotato  ATTENZIONE: credenziale"]
    return [f"~ {qui}: cambiato"]


def _differenze_elenco(prima, dopo, chiavi_prima, chiavi_dopo, qui, nome):
    vecchi, nuovi = dict(zip(chiavi_prima, prima)), dict(zip(chiavi_dopo, dopo))
    righe = [f"- {qui}: tolto {_etichetta(vecchi[k], i)}" for i, k in enumerate(chiavi_prima) if k not in nuovi]
    for i, k in enumerate(chiavi_dopo):
        if k not in vecchi:
            righe.append(f"+ {qui}: aggiunto {_etichetta(nuovi[k], i)}")
        else:
            righe += differenze(vecchi[k], nuovi[k], f"{qui}[{_etichetta(nuovi[k], i)}]", nome)
    if [k for k in chiavi_prima if k in nuovi] != [k for k in chiavi_dopo if k in vecchi]:
        righe.append(f"~ {qui}: ordine cambiato")
    return righe


def senza(dati, campi):
    return {k: v for k, v in dati.items() if k not in campi}


# --- Comandi ----------------------------------------------------------------


def _stampa_righe(righe):
    for riga in righe[:MAX_RIGHE]:
        print("  " + riga)
    if len(righe) > MAX_RIGHE:
        print(f"  … e altre {len(righe) - MAX_RIGHE} differenze")


def _get(servizio, args):
    percorso = Path(args.file).expanduser()
    if percorso.exists() and not args.force:
        raise Errore(f"{percorso} esiste già: scegli un altro nome o aggiungi --force.")
    stato = servizio.leggi()
    scrivi_privato(percorso, stato, sovrascrivi=args.force)
    print(f"Stato salvato in {percorso}: {servizio.riassunto(stato)}")
    return 0


def _set(servizio, args):
    documento = leggi_json(args.file)
    servizio.controlla(documento)
    registra_segreti(documento)
    attuale = servizio.leggi()
    registra_segreti(attuale)

    cartella = Path(args.backup_dir) if args.backup_dir else Path(__file__).resolve().parent / "backups"
    ora = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
    backup = scrivi_privato(cartella / f"{servizio.nome}-{ora}.json", attuale)
    print(f"Backup dello stato attuale: {backup}")

    nuovo, note = servizio.prepara(documento, attuale)
    for nota in note:
        print(f"Nota: {nota}")
    righe = servizio.confronta(attuale, nuovo)
    if not righe:
        print("Nessuna differenza: non c'è niente da scrivere.")
        return 0
    print(f"Modifiche ({len(righe)}):")
    _stampa_righe(righe)
    if not args.yes:
        print("Non ho scritto niente. Per applicare le modifiche ripeti il comando con --yes.")
        return 0

    try:
        servizio.scrivi(attuale, nuovo)
        riletto = servizio.leggi()
    except Errore as errore:
        raise Errore(
            f"{errore}\nLa scrittura potrebbe essere avvenuta, anche solo in parte: controlla con get. Backup: {backup}"
        ) from None
    scarti = servizio.confronta(nuovo, riletto)
    if scarti:
        print("Il servizio ha accettato la scrittura, ma lo stato riletto è diverso da quello inviato:")
        _stampa_righe(scarti)
        print(f"Può essere una normalizzazione del server: controlla le voci qui sopra. Backup: {backup}")
        return USCITA_VERIFICA
    print("Scritto e verificato: lo stato riletto coincide con quello inviato.")
    return 0


def esegui(crea_servizio, descrizione, argv=None, opzioni_get=None):
    parser = argparse.ArgumentParser(description=descrizione)
    comandi = parser.add_subparsers(dest="comando", required=True)
    leggi = comandi.add_parser("get", help="salva lo stato attuale in un file")
    leggi.add_argument("file", help="file JSON da creare")
    leggi.add_argument("--force", action="store_true", help="sostituisce il file se esiste")
    if opzioni_get:
        opzioni_get(leggi)
    scrivi = comandi.add_parser("set", help="carica un file; senza --yes mostra solo le modifiche")
    scrivi.add_argument("file", help="file JSON da caricare")
    scrivi.add_argument("--yes", action="store_true", help="scrive davvero")
    scrivi.add_argument("--backup-dir", help="cartella dei backup (predefinita: backups accanto allo script)")
    args = parser.parse_args(argv)

    _segreti.clear()
    servizio = None
    try:
        servizio = crea_servizio(args)
        return (_get if args.comando == "get" else _set)(servizio, args)
    except Errore as errore:
        print(f"Errore: {errore}", file=sys.stderr)
        return USCITA_ERRORE
    finally:
        if servizio is not None:
            servizio.chiudi()


class Servizio:
    """Un servizio definisce leggi, controlla, prepara, confronta, scrivi e riassunto."""

    nome = ""

    def chiudi(self):
        pass
