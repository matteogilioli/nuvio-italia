#!/usr/bin/env python3
"""Legge e aggiorna addon, plugin, collezioni e impostazioni TV e mobile di un profilo Nuvio."""

import sys
import urllib.parse

import comune
from comune import Errore, ErroreHTTP

PREDEFINITO = "https://api.nuvio.tv"
RIGHE = {
    "addons": ("url", "name", "enabled"),
    "plugins": ("url", "name", "enabled", "repo_type"),
}
PIATTAFORME = {"settings_tv": "tv", "settings_mobile": "mobile"}
SEZIONI = (*RIGHE, "collections", *PIATTAFORME)
EREDITATE = {"addons": "uses_primary_addons", "plugins": "uses_primary_plugins"}


class Nuvio(comune.Servizio):
    nome = "nuvio"

    def __init__(self, args):
        self.base = comune.indirizzo_base("NUVIO_API_URL", PREDEFINITO)
        self.profilo = getattr(args, "profile", None)
        self.profili = None
        self.accesso = None
        self.chiave = None

    # Sessione

    def _entra(self):
        email, password = comune.credenziale("NUVIO_EMAIL"), comune.credenziale("NUVIO_PASSWORD")
        scoperta = comune.richiesta("GET", f"{self.base}/.well-known/nuvio", "Nuvio GET /.well-known/nuvio")
        self.chiave = scoperta.get("publishable_key") if isinstance(scoperta, dict) else None
        if not isinstance(self.chiave, str) or not self.chiave:
            raise Errore("Nuvio non ha pubblicato la chiave client in /.well-known/nuvio.")
        try:
            sessione = comune.richiesta(
                "POST",
                f"{self.base}/auth/v1/token?grant_type=password",
                "Nuvio POST /auth/v1/token",
                {"apikey": self.chiave},
                {"email": email, "password": password},
            )
        except ErroreHTTP as errore:
            if errore.codice in ("invalid_credentials", "invalid_grant"):
                raise Errore("Accesso a Nuvio rifiutato: email o password non valide.") from None
            raise Errore(f"Accesso a Nuvio non riuscito. {errore}") from None
        self.accesso = sessione.get("access_token") if isinstance(sessione, dict) else None
        if not isinstance(self.accesso, str) or not self.accesso:
            raise Errore("Nuvio non ha restituito una sessione.")
        comune._segreti.add(self.accesso)

    def chiudi(self):
        """Chiude solo la sessione aperta da questo script; gli altri dispositivi restano collegati."""
        if self.accesso:
            try:
                self._chiama("POST", "/auth/v1/logout?scope=local", {})
            except Errore:
                print("Nota: non sono riuscito a chiudere la sessione Nuvio aperta dallo script.", file=sys.stderr)
            self.accesso = None

    def _chiama(self, metodo, percorso, corpo=None):
        testate = {"apikey": self.chiave, "Authorization": f"Bearer {self.accesso}"}
        return comune.richiesta(metodo, self.base + percorso, f"Nuvio {metodo} {percorso.split('?')[0]}", testate, corpo)

    def _rpc(self, funzione, **parametri):
        return self._chiama("POST", f"/rest/v1/rpc/{funzione}", parametri)

    def _righe_rpc(self, funzione, **parametri):
        righe = self._rpc(funzione, **parametri)
        if not isinstance(righe, list) or not all(isinstance(r, dict) for r in righe):
            raise Errore(f"Nuvio {funzione}: risposta inattesa.")
        return righe

    # Lettura

    def _ereditate(self):
        if self.profili is None:
            self.profili = {r.get("profile_index"): r for r in self._righe_rpc("sync_pull_profiles")}
        if self.profilo not in self.profili and (self.profili or self.profilo != 1):
            raise Errore(f"Il profilo {self.profilo} non esiste in questo account Nuvio.")
        dati = self.profili.get(self.profilo, {})
        return [s for s, campo in EREDITATE.items() if self.profilo != 1 and dati.get(campo) is True]

    def leggi(self):
        if self.accesso is None:
            self._entra()
        ereditate = self._ereditate()
        sezioni, aggiornate = {}, {}
        for tabella, campi in RIGHE.items():
            if tabella in ereditate:
                continue
            filtro = urllib.parse.urlencode(
                {"select": ",".join(campi), "profile_id": f"eq.{self.profilo}", "order": "sort_order.asc,created_at.asc"}
            )
            righe = self._chiama("GET", f"/rest/v1/{tabella}?{filtro}")
            if not isinstance(righe, list):
                raise Errore(f"Nuvio {tabella}: risposta inattesa.")
            sezioni[tabella] = [{c: r.get(c) for c in campi} for r in righe]
        riga = next(iter(self._righe_rpc("sync_pull_collections", p_profile_id=self.profilo)), {})
        sezioni["collections"] = riga.get("collections_json") or []
        aggiornate["collections"] = riga.get("updated_at")
        for sezione, piattaforma in PIATTAFORME.items():
            righe = self._righe_rpc("sync_pull_profile_settings_blob", p_profile_id=self.profilo, p_platform=piattaforma)
            riga = next(iter(righe), {})
            sezioni[sezione] = riga.get("settings_json")
            aggiornate[sezione] = riga.get("updated_at")
        return {
            "service": "nuvio",
            "format": 1,
            "savedAt": comune.adesso(),
            "profile": self.profilo,
            "inherited": ereditate,
            "sections": sezioni,
            "updatedAt": aggiornate,
        }

    # Scrittura

    def controlla(self, documento):
        sezioni, profilo = documento.get("sections"), documento.get("profile")
        if documento.get("service") != "nuvio" or documento.get("format") != 1 or not isinstance(sezioni, dict):
            raise Errore("Il file non è uno stato salvato da nuvio.py get.")
        if isinstance(profilo, bool) or not isinstance(profilo, int) or not 1 <= profilo <= 6:
            raise Errore("Nel file «profile» deve essere un numero da 1 a 6.")
        ignote = [s for s in sezioni if s not in SEZIONI]
        if ignote or not sezioni:
            raise Errore("Sezioni ammesse nel file: " + ", ".join(SEZIONI) + ".")
        for tabella, campi in RIGHE.items():
            if tabella in sezioni:
                self._controlla_righe(tabella, campi, sezioni[tabella])
        if "collections" in sezioni:
            valore = sezioni["collections"]
            if not isinstance(valore, list) or not all(isinstance(c, dict) for c in valore):
                raise Errore("«collections» deve essere un elenco di oggetti.")
        for sezione in PIATTAFORME:
            if sezioni.get(sezione) is not None and not isinstance(sezioni[sezione], dict):
                raise Errore(f"«{sezione}» deve essere un oggetto.")
        self.profilo = profilo

    @staticmethod
    def _controlla_righe(tabella, campi, righe):
        if not isinstance(righe, list) or not all(isinstance(r, dict) for r in righe):
            raise Errore(f"«{tabella}» deve essere un elenco di oggetti.")
        for n, riga in enumerate(righe, 1):
            if set(riga) - set(campi):
                raise Errore(f"«{tabella}» n. {n}: campi ammessi {', '.join(campi)}. L'ordine è quello dell'elenco.")
            if not isinstance(riga.get("url"), str) or not riga["url"].strip():
                raise Errore(f"«{tabella}» n. {n}: manca «url».")
            if not isinstance(riga.get("enabled", True), bool):
                raise Errore(f"«{tabella}» n. {n}: «enabled» deve essere true o false.")
            if any(not isinstance(riga.get(c), (str, type(None))) for c in campi if c != "enabled"):
                raise Errore(f"«{tabella}» n. {n}: «name» e «repo_type» devono essere testo o null.")
        if len({r["url"] for r in righe}) != len(righe):
            raise Errore(f"«{tabella}» contiene due volte lo stesso url.")

    def prepara(self, documento, attuale):
        note, sezioni = [], dict(attuale["sections"])
        for sezione, valore in documento["sections"].items():
            if sezione in attuale["inherited"]:
                raise Errore(f"Il profilo {self.profilo} usa «{sezione}» del profilo principale: modifica il profilo 1.")
            if sezione in RIGHE:
                valore = [{c: r.get(c, True if c == "enabled" else None) for c in RIGHE[sezione]} for r in valore]
            if valore is None:
                if sezioni[sezione] is not None:
                    note.append(f"«{sezione}» è null nel file: Nuvio non offre una cancellazione, la lascio com'è.")
                continue
            sezioni[sezione] = valore
        date_file = documento.get("updatedAt") if isinstance(documento.get("updatedAt"), dict) else {}
        for sezione, data in attuale["updatedAt"].items():
            diversa = not comune.uguali(sezioni[sezione], attuale["sections"][sezione])
            if diversa and sezione in date_file and date_file[sezione] != data:
                note.append(f"«{sezione}» è cambiata su Nuvio dopo questo file: --yes sostituisce anche quelle modifiche.")
        return {**attuale, "sections": sezioni}, note

    def confronta(self, prima, dopo):
        return comune.differenze(prima["sections"], dopo["sections"])

    def scrivi(self, attuale, nuovo):
        fatte = []
        for sezione in SEZIONI:
            valore = nuovo["sections"].get(sezione)
            if sezione not in nuovo["sections"] or comune.uguali(attuale["sections"][sezione], valore):
                continue
            try:
                self._scrivi_sezione(sezione, valore, attuale["updatedAt"].get(sezione))
            except Errore as errore:
                raise Errore(f"{errore}\nSezione non riuscita: {sezione}. Già scritte: {', '.join(fatte) or 'nessuna'}.") from None
            fatte.append(sezione)

    def _scrivi_sezione(self, sezione, valore, letto_il):
        if sezione in RIGHE:
            righe = [{**r, "sort_order": n} for n, r in enumerate(valore)]
            self._rpc(f"sync_push_{sezione}", p_profile_id=self.profilo, **{f"p_{sezione}": righe})
        elif sezione == "collections":
            self._rpc("sync_push_collections", p_profile_id=self.profilo, p_collections_json=valore)
        else:
            # La variante «guarded» rifiuta con 409 se un altro dispositivo ha salvato dopo la lettura.
            self._rpc(
                "sync_push_profile_settings_blob_guarded",
                p_profile_id=self.profilo,
                p_settings_json=valore,
                p_platform=PIATTAFORME[sezione],
                p_expected_updated_at=letto_il,
            )

    def riassunto(self, stato):
        sezioni = stato["sections"]
        parti = [f"{len(sezioni[s])} {n}" for s, n in (("addons", "addon"), ("plugins", "plugin"), ("collections", "collezioni")) if s in sezioni]
        parti += [f"impostazioni {p} {'presenti' if sezioni[s] is not None else 'assenti'}" for s, p in PIATTAFORME.items()]
        if stato["inherited"]:
            parti.append("dal profilo principale: " + ", ".join(stato["inherited"]))
        return f"profilo {stato['profile']}, " + ", ".join(parti) + "."


def _opzioni_get(parser):
    parser.add_argument("--profile", type=int, choices=range(1, 7), default=1, help="numero del profilo (predefinito: 1)")


if __name__ == "__main__":
    sys.exit(comune.esegui(Nuvio, __doc__, opzioni_get=_opzioni_get))
