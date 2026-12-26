#!/usr/bin/env python3
"""Legge e aggiorna una configurazione AIOStreams (verificato sul sorgente v2.39.1)."""

import base64
import sys

import comune
from comune import Errore, ErroreHTTP

PREDEFINITO = "https://aiostreamsfortheweebsstable.midnightignite.me"
PERCORSO = "/api/v1/user"

# Campi che il server ricalcola o toglie a ogni lettura e scrittura
# (packages/core/src/db/repositories/users.ts, packages/server/src/routes/api/user.ts).
DEL_SERVER = {
    "uuid", "trusted", "ip", "accessKey", "activeVariants", "autoVariants", "healthResults", "variantSelectorLocation",
}


class AIOStreams(comune.Servizio):
    nome = "aiostreams"

    def __init__(self, args):
        self.base = comune.indirizzo_base("AIOSTREAMS_URL", PREDEFINITO)
        uuid, password = comune.credenziale("AIOSTREAMS_UUID"), comune.credenziale("AIOSTREAMS_PASSWORD")
        if ":" in uuid:
            raise Errore("AIOSTREAMS_UUID non può contenere i due punti.")
        gettone = base64.b64encode(f"{uuid}:{password}".encode("utf-8")).decode("ascii")
        self.intestazioni = {"Authorization": f"Basic {gettone}"}

    def _chiama(self, metodo, suffisso="", corpo=None):
        descrizione = f"AIOStreams {metodo} {PERCORSO}{suffisso}"
        try:
            risposta = comune.richiesta(metodo, self.base + PERCORSO + suffisso, descrizione, self.intestazioni, corpo)
        except ErroreHTTP as errore:
            if errore.codice in ("USER_INVALID_DETAILS", "UNAUTHORIZED") or errore.stato == 401:
                raise Errore("Accesso ad AIOStreams rifiutato: UUID o password non validi.") from None
            raise
        if not isinstance(risposta, dict) or risposta.get("success") is not True:
            raise Errore(f"{descrizione}: risposta inattesa.")
        return risposta.get("data")

    def leggi(self):
        dati = self._chiama("GET", "?raw=true")
        # La risposta contiene anche encryptedPassword, che non serve e non va salvata.
        stato = dati.get("userData") if isinstance(dati, dict) else None
        if not isinstance(stato, dict) or not stato:
            raise Errore("AIOStreams non ha restituito una configurazione.")
        return comune.senza(stato, {"trusted"})

    def controlla(self, documento):
        if "config" in documento and "metadata" in documento:
            raise Errore("Questo file è un modello (template) di AIOStreams, non una configurazione completa.")
        if not isinstance(documento.get("presets"), list):
            raise Errore("Il file non sembra una configurazione AIOStreams: manca l'elenco «presets».")

    def prepara(self, documento, attuale):
        note = []
        if documento.get("uuid") and attuale.get("uuid") and documento["uuid"] != attuale["uuid"]:
            note.append("il file viene da un'altra configurazione; l'UUID di destinazione resta quello delle credenziali.")
        return comune.senza(documento, DEL_SERVER - {"accessKey"}), note

    def confronta(self, prima, dopo):
        return comune.differenze(comune.senza(prima, DEL_SERVER), comune.senza(dopo, DEL_SERVER))

    def scrivi(self, attuale, nuovo):
        self._chiama("PUT", corpo={"config": nuovo})

    def riassunto(self, stato):
        return f"{len(stato.get('presets') or [])} addon, {len(stato.get('services') or [])} servizi."


if __name__ == "__main__":
    sys.exit(comune.esegui(AIOStreams, __doc__))
