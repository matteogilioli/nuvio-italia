#!/usr/bin/env python3
"""Legge e aggiorna una configurazione AIOMetadata (verificato sul sorgente v4.3.2)."""

import copy
import sys
import urllib.parse

import comune
from comune import Errore, ErroreHTTP

PREDEFINITO = "https://aiometadata.viren070.me"
DEL_SERVER = {"configVersion", "configHash", "lastModified"}

# L'esportazione dell'interfaccia toglie questi campi, del tutto o in parte (configure/src/lib/exportConfigFile.ts).
TOLTI_SEMPRE = ("managers", "managerAccounts", "mediaServerWebhookKey")
TOLTI_SENZA_CHIAVI = ("apiKeys", "jellyfinUserPin", "jellyfinUsers", "notificationLinks")


class AIOMetadata(comune.Servizio):
    nome = "aiometadata"

    def __init__(self, args):
        self.base = comune.indirizzo_base("AIOMETADATA_URL", PREDEFINITO)
        self.uuid = urllib.parse.quote(comune.credenziale("AIOMETADATA_UUID"), safe="")
        self.password = comune.credenziale("AIOMETADATA_PASSWORD")
        self.versione = None

    def _chiama(self, metodo, azione, corpo):
        descrizione = f"AIOMetadata {metodo} /api/config/{azione}/<uuid>"
        try:
            risposta = comune.richiesta(
                metodo, f"{self.base}/api/config/{azione}/{self.uuid}", descrizione, corpo={"password": self.password, **corpo}
            )
        except ErroreHTTP as errore:
            if errore.codice == "CONFIG_CHANGED":
                raise Errore("La configurazione è cambiata altrove dopo la lettura: AIOMetadata ha rifiutato la scrittura.") from None
            if errore.stato == 401:
                raise Errore(f"Accesso ad AIOMetadata rifiutato: UUID o password non validi. ({errore})") from None
            raise
        if not isinstance(risposta, dict) or risposta.get("success") is not True:
            raise Errore(f"{descrizione}: risposta inattesa.")
        return risposta

    def leggi(self):
        config = self._chiama("POST", "load", {}).get("config")
        if not isinstance(config, dict) or not config:
            raise Errore("AIOMetadata non ha restituito una configurazione.")
        if self.versione is None:
            info = comune.richiesta("GET", f"{self.base}/api/config/addon-info", "AIOMetadata GET /api/config/addon-info")
            self.versione = str((info or {}).get("addonVersion") or "unknown")
        cataloghi = config.get("catalogs") or []
        return {
            "version": self.versione,
            "exportedAt": comune.adesso(),
            "config": config,
            "metadata": {
                "apiKeysExcluded": False,
                "totalCatalogs": len(cataloghi),
                "enabledCatalogs": sum(1 for c in cataloghi if c.get("enabled")),
                "completeSnapshot": True,
            },
        }

    def controlla(self, documento):
        config = documento.get("config")
        if not documento.get("version") or not isinstance(config, dict):
            raise Errore("Il file non è un'esportazione di AIOMetadata: servono «version» e «config».")
        if not isinstance(config.get("catalogs"), list):
            raise Errore("Nel file manca l'elenco «config.catalogs».")

    def prepara(self, documento, attuale):
        note = []
        config, corrente = copy.deepcopy(documento["config"]), attuale["config"]
        metadati = documento.get("metadata") if isinstance(documento.get("metadata"), dict) else {}
        if metadati.get("completeSnapshot") is not True:
            chiavi = config.get("apiKeys")
            senza_chiavi = metadati.get("apiKeysExcluded") or not isinstance(chiavi, dict) or not any(chiavi.values())
            campi = TOLTI_SEMPRE + (TOLTI_SENZA_CHIAVI if senza_chiavi else ())
            for campo in campi:
                config.pop(campo, None)
                if campo in corrente:
                    config[campo] = copy.deepcopy(corrente[campo])
            note.append("il file viene dall'interfaccia, che toglie alcuni dati; mantengo quelli attuali per: " + ", ".join(campi) + ".")
        if isinstance(config.get("apiKeys"), dict):
            config["apiKeys"] = {
                k: v.strip() if isinstance(v, str) else v
                for k, v in config["apiKeys"].items()
                if k != "customDescriptionBlurb"
            }
        if documento["version"] != attuale["version"]:
            note.append("il file viene da un'altra versione di AIOMetadata: controlla bene le differenze.")
        partenza, ora = config.get("configVersion"), corrente.get("configVersion")
        if isinstance(partenza, (int, float)) and isinstance(ora, (int, float)) and partenza < ora:
            note.append("la configurazione è stata salvata altrove dopo questo file: --yes sostituisce anche quelle modifiche.")
        return {**attuale, "config": config}, note

    def confronta(self, prima, dopo):
        return comune.differenze(comune.senza(prima["config"], DEL_SERVER), comune.senza(dopo["config"], DEL_SERVER))

    def scrivi(self, attuale, nuovo):
        corpo = {"config": nuovo["config"], "force": False}
        # Il server risponde 409 se nel frattempo esiste una versione più nuova di questa.
        if attuale["config"].get("configVersion"):
            corpo["baseVersion"] = attuale["config"]["configVersion"]
        self._chiama("PUT", "update", corpo)

    def riassunto(self, stato):
        metadati = stato["metadata"]
        return f"{metadati['totalCatalogs']} cataloghi, {metadati['enabledCatalogs']} attivi."


if __name__ == "__main__":
    sys.exit(comune.esegui(AIOMetadata, __doc__))
