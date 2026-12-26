"""Test senza rete: tutto passa da un server su 127.0.0.1. Il Portachiavi vero non viene mai letto."""

import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]

import aiometadata
import aiostreams
import comune
import nuvio
import server_finto as sf

RISERVATI = [sf.UUID, sf.PASSWORD, sf.EMAIL, sf.ACCESSO, "valore-riservato", ".invalid"]


class Base(unittest.TestCase):
    def setUp(self):
        comune._segreti.clear()
        self.server = sf.ServerFinto()
        self.addCleanup(self.server.chiudi)
        temporanea = tempfile.TemporaryDirectory()
        self.addCleanup(temporanea.cleanup)
        self.cartella = Path(temporanea.name)
        self.backup = self.cartella / "backups"
        ambiente = {
            "AIOSTREAMS_URL": self.server.url, "AIOSTREAMS_UUID": sf.UUID, "AIOSTREAMS_PASSWORD": sf.PASSWORD,
            "AIOMETADATA_URL": self.server.url, "AIOMETADATA_UUID": sf.UUID, "AIOMETADATA_PASSWORD": sf.PASSWORD,
            "NUVIO_API_URL": self.server.url, "NUVIO_EMAIL": sf.EMAIL, "NUVIO_PASSWORD": sf.PASSWORD,
            "no_proxy": "*",
        }
        for rattoppo in (mock.patch.dict(os.environ, ambiente, clear=True), mock.patch.object(comune, "SECURITY", "/nessuno")):
            rattoppo.start()
            self.addCleanup(rattoppo.stop)

    def lancia(self, modulo, *argomenti):
        classe = {aiostreams: "AIOStreams", aiometadata: "AIOMetadata", nuvio: "Nuvio"}[modulo]
        testo = io.StringIO()
        if argomenti[0] == "set":
            argomenti += ("--backup-dir", str(self.backup))
        with contextlib.redirect_stdout(testo), contextlib.redirect_stderr(testo):
            codice = comune.esegui(getattr(modulo, classe), "", [str(a) for a in argomenti], getattr(modulo, "_opzioni_get", None))
        uscita = testo.getvalue()
        for valore in RISERVATI:
            self.assertNotIn(valore, uscita)
        return codice, uscita

    def scarica(self, modulo, nome="stato.json", *altri):
        percorso = self.cartella / nome
        codice, uscita = self.lancia(modulo, "get", percorso, *altri)
        self.assertEqual(codice, 0, uscita)
        return percorso, json.loads(percorso.read_text())

    def salva(self, dati, nome="nuovo.json"):
        percorso = self.cartella / nome
        percorso.write_text(json.dumps(dati))
        return percorso

    def file_backup(self):
        return sorted(self.backup.glob("*.json")) if self.backup.exists() else []


class Comuni:
    """Le stesse prove per i tre servizi."""

    modulo = None
    variabile_password = ""

    def modifica(self, dati):
        raise NotImplementedError

    def test_get_crea_un_file_privato(self):
        percorso, _ = self.scarica(self.modulo)
        self.assertEqual(stat.S_IMODE(percorso.stat().st_mode), 0o600)
        self.assertEqual(self.server.scritture(), [])

    def test_get_non_sostituisce_senza_force(self):
        percorso = self.salva({"mio": 1}, "stato.json")
        self.assertEqual(self.lancia(self.modulo, "get", percorso)[0], 1)
        self.assertEqual(json.loads(percorso.read_text()), {"mio": 1})
        self.assertEqual(self.lancia(self.modulo, "get", percorso, "--force")[0], 0)
        self.assertNotEqual(json.loads(percorso.read_text()), {"mio": 1})

    def test_set_senza_yes_fa_il_backup_e_non_scrive(self):
        originale, dati = self.scarica(self.modulo)
        self.modifica(dati)
        codice, uscita = self.lancia(self.modulo, "set", self.salva(dati))
        self.assertEqual(codice, 0, uscita)
        self.assertIn("Modifiche (", uscita)
        self.assertIn("--yes", uscita)
        self.assertEqual(self.server.scritture(), [])
        self.assertEqual(len(self.file_backup()), 1)
        self.assertEqual(stat.S_IMODE(self.file_backup()[0].stat().st_mode), 0o600)

    def test_set_con_yes_scrive_verifica_e_il_backup_ripristina(self):
        _, dati = self.scarica(self.modulo)
        self.modifica(dati)
        nuovo = self.salva(dati)
        codice, uscita = self.lancia(self.modulo, "set", nuovo, "--yes")
        self.assertEqual(codice, 0, uscita)
        self.assertIn("Scritto e verificato", uscita)
        self.assertTrue(self.server.scritture())
        self.assertIn("Nessuna differenza", self.lancia(self.modulo, "set", nuovo, "--yes")[1])
        codice, uscita = self.lancia(self.modulo, "set", self.file_backup()[0], "--yes")
        self.assertEqual(codice, 0, uscita)
        self.assertIn("Scritto e verificato", uscita)

    def test_accesso_rifiutato(self):
        percorso, _ = self.scarica(self.modulo)
        os.environ[self.variabile_password] = "password-sbagliata"
        for argomenti in (("get", self.cartella / "altro.json"), ("set", percorso, "--yes")):
            codice, uscita = self.lancia(self.modulo, *argomenti)
            self.assertEqual(codice, 1)
            self.assertIn("rifiutato", uscita)
            self.assertNotIn("password-sbagliata", uscita)
        self.assertFalse((self.cartella / "altro.json").exists())
        self.assertEqual((self.server.scritture(), self.file_backup()), ([], []))

    def test_backup_impossibile_blocca_la_scrittura(self):
        _, dati = self.scarica(self.modulo)
        self.modifica(dati)
        self.backup.write_text("non è una cartella")
        self.assertEqual(self.lancia(self.modulo, "set", self.salva(dati), "--yes")[0], 1)
        self.assertEqual(self.server.scritture(), [])

    def test_file_sbagliato_rifiutato_prima_della_rete(self):
        self.assertEqual(self.lancia(self.modulo, "set", self.salva({"altro": 1}), "--yes")[0], 1)
        self.assertEqual(self.server.richieste, [])


class TestAIOStreams(Comuni, Base):
    modulo = aiostreams
    variabile_password = "AIOSTREAMS_PASSWORD"

    def modifica(self, dati):
        dati["presets"][0]["enabled"] = False

    def test_non_salva_la_password_cifrata(self):
        percorso, dati = self.scarica(aiostreams)
        self.assertNotIn("cifrata", percorso.read_text())
        self.assertNotIn("trusted", dati)

    def test_avvisa_se_spariscono_credenziali(self):
        _, dati = self.scarica(aiostreams)
        del dati["services"][0]["credentials"]["apiKey"]
        self.assertIn("ATTENZIONE: credenziale", self.lancia(aiostreams, "set", self.salva(dati))[1])

    def test_scrittura_normalizzata_dal_server(self):
        _, dati = self.scarica(aiostreams)
        self.modifica(dati)
        dati["presets"].pop()
        self.server.normalizza = True
        codice, uscita = self.lancia(aiostreams, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 3)
        self.assertIn("diverso da quello inviato", uscita)

    def test_gli_errori_del_server_non_mostrano_segreti(self):
        _, dati = self.scarica(aiostreams)
        dati["services"][0]["credentials"]["apiKey"] = "chiave-nuova"
        testo = f"Failed https://x.invalid/abc chiave-nuova {sf.UUID}"
        risposta = (400, {"success": False, "error": {"code": "USER_INVALID_CONFIG", "message": testo}})
        originale = self.server._aiostreams
        self.server._aiostreams = lambda m, *a: risposta if m == "PUT" else originale(m, *a)
        codice, uscita = self.lancia(aiostreams, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 1)
        self.assertIn("Failed <url> <riservato> <riservato>", uscita)
        self.assertNotIn("chiave-nuova", uscita)

    def test_rifiuta_i_template(self):
        self.assertIn("template", self.lancia(aiostreams, "set", self.salva({"config": {}, "metadata": {}}))[1])


class TestAIOMetadata(Comuni, Base):
    modulo = aiometadata
    variabile_password = "AIOMETADATA_PASSWORD"

    def modifica(self, dati):
        dati["config"]["catalogs"].append({"id": "c2", "type": "series", "name": "Serie", "enabled": True})

    def test_formato_uguale_all_esportazione(self):
        _, dati = self.scarica(aiometadata)
        self.assertEqual(list(dati), ["version", "exportedAt", "config", "metadata"])
        self.assertEqual(dati["version"], "4.3.2")

    def test_esportazione_dell_interfaccia_non_cancella_le_chiavi(self):
        _, dati = self.scarica(aiometadata)
        self.modifica(dati)
        dati["metadata"] = {"apiKeysExcluded": True}
        dati["config"]["apiKeys"] = {"tmdb": ""}
        dati["config"]["managers"] = {"m": {"instanceUrl": "https://m.invalid"}}
        del dati["config"]["mediaServerWebhookKey"]
        codice, uscita = self.lancia(aiometadata, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 0, uscita)
        config = self.server.aiometadata
        self.assertEqual(config["apiKeys"]["tmdb"], "valore-riservato-2")
        self.assertEqual(config["managers"]["m"]["apiKey"], "valore-riservato-3")
        self.assertEqual(config["mediaServerWebhookKey"], "valore-riservato-4")
        self.assertEqual(len(config["catalogs"]), 2)

    def test_conflitto_fra_lettura_e_scrittura(self):
        _, dati = self.scarica(aiometadata)
        self.modifica(dati)

        def altrove():
            self.server.aiometadata["configVersion"] = 200

        self.server.prima_di_scrivere = altrove
        codice, uscita = self.lancia(aiometadata, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 1)
        self.assertIn("cambiata altrove", uscita)
        self.assertEqual(len(self.server.aiometadata["catalogs"]), 1)


class TestNuvio(Comuni, Base):
    modulo = nuvio
    variabile_password = "NUVIO_PASSWORD"

    def modifica(self, dati):
        dati["sections"]["addons"].reverse()
        dati["sections"]["plugins"][0]["enabled"] = False
        dati["sections"]["collections"].append({"id": "y", "title": "Collezione Y"})
        dati["sections"]["settings_tv"]["features"]["tema"]["amoled"]["value"] = True

    def test_scrive_solo_le_sezioni_cambiate_e_chiude_la_sessione(self):
        _, dati = self.scarica(nuvio)
        dati["sections"] = {"addons": dati["sections"]["addons"][::-1]}
        codice, uscita = self.lancia(nuvio, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 0, uscita)
        self.assertEqual([r[1] for r in self.server.scritture()], ["/rest/v1/rpc/sync_push_addons"])
        self.assertEqual([a["sort_order"] for a in self.server.scritture()[0][3]["p_addons"]], [0, 1])
        self.assertEqual(self.server.richieste[-1][1:3], ("/auth/v1/logout", {"scope": ["local"]}))

    def test_crea_le_impostazioni_mobile(self):
        _, dati = self.scarica(nuvio)
        self.assertIsNone(dati["sections"]["settings_mobile"])
        dati["sections"]["settings_mobile"] = {"version": 1, "features": {}}
        self.assertEqual(self.lancia(nuvio, "set", self.salva(dati), "--yes")[0], 0)
        self.assertIn("mobile", self.server.impostazioni)

    def test_conflitto_sulle_impostazioni_e_scrittura_parziale(self):
        _, dati = self.scarica(nuvio)
        self.modifica(dati)

        def altrove():
            self.server.versioni["tv"] = 9

        self.server.prima_di_scrivere = altrove
        codice, uscita = self.lancia(nuvio, "set", self.salva(dati), "--yes")
        self.assertEqual(codice, 1)
        self.assertIn("Sezione non riuscita: settings_tv. Già scritte: addons, plugins, collections", uscita)

    def test_profilo_che_eredita_gli_addon(self):
        _, dati = self.scarica(nuvio, "due.json", "--profile", "2")
        self.assertEqual((dati["inherited"], "addons" in dati["sections"]), (["addons"], False))
        dati["sections"]["addons"] = []
        codice, uscita = self.lancia(nuvio, "set", self.salva(dati), "--yes")
        self.assertEqual((codice, self.server.scritture()), (1, []))
        self.assertIn("profilo principale", uscita)

    def test_profilo_inesistente(self):
        self.assertEqual(self.lancia(nuvio, "get", self.cartella / "x.json", "--profile", "3")[0], 1)

    def test_url_doppio_rifiutato(self):
        _, dati = self.scarica(nuvio)
        dati["sections"]["addons"] *= 2
        self.assertIn("due volte", self.lancia(nuvio, "set", self.salva(dati), "--yes")[1])


class TestComune(Base):
    def test_credenziale_da_file(self):
        percorso = self.cartella / "segreto"
        percorso.write_text("con spazi \n")
        with mock.patch.dict(os.environ, {"PROVA_FILE": str(percorso)}):
            self.assertEqual(comune.credenziale("PROVA"), "con spazi ")

    def test_credenziale_dal_portachiavi_finto(self):
        comando = self.cartella / "security"
        for riga, atteso in (('password: "a\\"b c"', 'a"b c'), ('password: 0x70C3A8  "p\\\\303\\\\250"', "pè")):
            comando.write_text(f"#!/bin/sh\n[ \"$5\" = PROVA ] || exit 44\nprintf '%s\\n' '{riga}' >&2\n".replace('\\"', '"'))
            comando.chmod(0o700)
            with mock.patch.object(comune, "SECURITY", str(comando)):
                self.assertEqual(comune.credenziale("PROVA"), atteso)
        with self.assertRaisesRegex(comune.Errore, "Manca la credenziale"):
            comune.credenziale("PROVA")

    def test_http_solo_in_locale(self):
        for indirizzo in ("http://example.invalid", "file:///etc/hosts", "https://u:p@example.invalid"):
            with mock.patch.dict(os.environ, {"X": indirizzo}), self.assertRaises(comune.Errore):
                comune.indirizzo_base("X", "")

    def test_non_segue_i_rinvii(self):
        self.server.guasto["/api/v1/user"] = (302, {})
        self.assertEqual(self.lancia(aiostreams, "get", self.cartella / "x.json")[0], 1)
        self.assertNotIn("/altrove", [r[1] for r in self.server.richieste])

    def test_differenze(self):
        self.assertFalse(comune.uguali(True, 1))
        self.assertTrue(comune.uguali({"a": [1]}, {"a": [1.0]}))
        prima = [{"id": 1, "name": "A"}, {"id": 2, "name": "B"}]
        self.assertEqual(comune.differenze(prima, prima[::-1], "voci"), ["~ voci: ordine cambiato"])
        self.assertEqual(comune.differenze({"pin": 1234}, {"pin": 5678}), ["~ pin: cambiato"])
        self.assertEqual(comune.differenze({"token": {"n": 1}}, {"token": {"n": 2}}), ["~ token.n: cambiato"])

    def test_oscura(self):
        self.assertEqual(comune.oscura("next_episode_threshold_minutes_before_end_v2"), "next_episode_threshold_minutes_before_end_v2")
        self.assertEqual(comune.oscura("abc_vDEF0123456789abcdefXYZ"), "<token>")
        self.assertEqual(comune.oscura(f"{sf.UUID} {sf.EMAIL}"), "<uuid> <email>")


if __name__ == "__main__":
    unittest.main()
