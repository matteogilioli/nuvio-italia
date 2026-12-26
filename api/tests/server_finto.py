"""Server HTTP locale che imita le sole route usate dagli script. Tutti i dati sono inventati."""

import base64
import copy
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

UUID = "00000000-0000-4000-8000-000000000000"
PASSWORD = "password-di-prova"
EMAIL = "utente@example.invalid"
ACCESSO = "gettone-di-prova"
CHIAVE = "chiave-pubblica-di-prova"
SCRITTURE = ("PUT /api/v1/user", "PUT /api/config/update", "rpc/sync_push")


class ServerFinto:
    def __init__(self):
        self.richieste = []
        self.guasto = {}  # percorso -> (stato, corpo)
        self.prima_di_scrivere = None
        self.normalizza = False
        self.aiostreams = {
            "uuid": UUID,
            "trusted": False,
            "presets": [
                {"type": "a", "instanceId": "aaa", "enabled": True, "options": {"name": "Uno", "url": "https://uno.invalid/segreto"}},
                {"type": "b", "instanceId": "bbb", "enabled": True, "options": {"name": "Due"}},
            ],
            "services": [{"id": "servizio", "enabled": True, "credentials": {"apiKey": "valore-riservato-1"}}],
        }
        self.aiometadata = {
            "language": "it-IT",
            "catalogs": [{"id": "c1", "type": "movie", "name": "Film", "enabled": True}],
            "search": {"enabled": True},
            "apiKeys": {"tmdb": "valore-riservato-2"},
            "managers": {"m": {"instanceUrl": "https://m.invalid", "apiKey": "valore-riservato-3"}},
            "mediaServerWebhookKey": "valore-riservato-4",
            "configVersion": 100,
            "configHash": "x",
            "lastModified": 100,
        }
        self.profili = [
            {"profile_index": 1, "name": "Uno", "uses_primary_addons": False, "uses_primary_plugins": False},
            {"profile_index": 2, "name": "Due", "uses_primary_addons": True, "uses_primary_plugins": False},
        ]
        self.addons = [
            {"url": "https://a.invalid/privato/manifest.json", "name": "Addon A", "enabled": True, "sort_order": 0},
            {"url": "https://b.invalid/manifest.json", "name": None, "enabled": False, "sort_order": 5},
        ]
        self.plugins = [{"url": "https://p.invalid/manifest.json", "name": "P", "enabled": True, "sort_order": 0, "repo_type": "NUVIO_JS"}]
        self.collections = [{"id": "x", "title": "Collezione X", "folders": []}]
        self.impostazioni = {"tv": {"version": 1, "features": {"tema": {"amoled": {"type": "boolean", "value": False}}}}}
        self.versioni = {"tv": 1}

        finto = self

        class Gestore(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _gestisci(self):
                lunghezza = int(self.headers.get("Content-Length") or 0)
                corpo = json.loads(self.rfile.read(lunghezza)) if lunghezza else None
                stato, risposta = finto.rispondi(self.command, self.path, self.headers, corpo)
                dati = b"" if risposta is None else json.dumps(risposta).encode()
                self.send_response(stato)
                if stato == 302:
                    self.send_header("Location", "/altrove")
                self.send_header("Content-Length", str(len(dati)))
                self.end_headers()
                self.wfile.write(dati)

            do_GET = do_POST = do_PUT = _gestisci

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Gestore)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def chiudi(self):
        self.http.shutdown()
        self.http.server_close()

    def scritture(self):
        return [r for r in self.richieste if any(s in f"{r[0]} {r[1]}" for s in SCRITTURE)]

    def rispondi(self, metodo, indirizzo, testate, corpo):
        parti = urlsplit(indirizzo)
        percorso, query = unquote(parti.path), parse_qs(parti.query)
        self.richieste.append((metodo, percorso, query, corpo))
        if percorso in self.guasto:
            return self.guasto[percorso]
        if self.prima_di_scrivere and self.scritture():
            azione, self.prima_di_scrivere = self.prima_di_scrivere, None
            azione()
        if percorso == "/api/v1/user":
            return self._aiostreams(metodo, query, testate, corpo)
        if percorso.startswith("/api/config/"):
            return self._aiometadata(metodo, percorso, corpo)
        return self._nuvio(metodo, percorso, query, testate, corpo)

    def _aiostreams(self, metodo, query, testate, corpo):
        atteso = "Basic " + base64.b64encode(f"{UUID}:{PASSWORD}".encode()).decode()
        if testate.get("Authorization") != atteso:
            return 400, {"success": False, "error": {"code": "USER_INVALID_DETAILS", "message": "Invalid UUID or password"}}
        if metodo == "GET" and query == {"raw": ["true"]}:
            return 200, {"success": True, "data": {"userData": self.aiostreams, "encryptedPassword": "cifrata"}}
        if metodo == "PUT":
            self.aiostreams = {**corpo["config"], "uuid": UUID, "trusted": False}
            if self.normalizza:
                self.aiostreams["presets"][0]["enabled"] = True
            return 200, {"success": True, "data": {"uuid": UUID}}
        return 404, {}

    def _aiometadata(self, metodo, percorso, corpo):
        if (metodo, percorso) == ("GET", "/api/config/addon-info"):
            return 200, {"requiresAddonPassword": False, "addonVersion": "4.3.2"}
        if (metodo, percorso) not in (("POST", f"/api/config/load/{UUID}"), ("PUT", f"/api/config/update/{UUID}")):
            return 404, {"error": "Not found"}
        if corpo.get("password") != PASSWORD:
            return 401, {"error": "Invalid UUID or password"}
        if metodo == "POST":
            return 200, {"success": True, "userUUID": UUID, "installUrl": "https://privato.invalid", "config": self.aiometadata}
        if self.aiometadata["configVersion"] > corpo["baseVersion"] and corpo["force"] is not True:
            return 409, {"error": "changed", "code": "CONFIG_CHANGED"}
        versione = self.aiometadata["configVersion"] + 1
        self.aiometadata = {**corpo["config"], "configVersion": versione, "configHash": "y", "lastModified": versione}
        return 200, {"success": True, "configVersion": versione}

    def _nuvio(self, metodo, percorso, query, testate, corpo):
        if percorso == "/.well-known/nuvio":
            return 200, {"publishable_key": CHIAVE}
        if testate.get("apikey") != CHIAVE:
            return 401, {"message": "No API key found"}
        if percorso == "/auth/v1/token":
            if query == {"grant_type": ["password"]} and corpo == {"email": EMAIL, "password": PASSWORD}:
                return 200, {"access_token": ACCESSO, "refresh_token": "r"}
            return 400, {"error_code": "invalid_credentials", "msg": "Invalid login credentials"}
        if testate.get("Authorization") != f"Bearer {ACCESSO}":
            return 401, {"message": "JWT"}
        if percorso == "/auth/v1/logout":
            return 204, None
        if metodo == "GET" and percorso in ("/rest/v1/addons", "/rest/v1/plugins"):
            campi = query["select"][0].split(",")
            righe = getattr(self, percorso.rsplit("/", 1)[1]) if query["profile_id"] == ["eq.1"] else []
            return 200, [{c: r[c] for c in campi} for r in sorted(righe, key=lambda r: r["sort_order"])]
        nome = percorso.rsplit("/", 1)[1]
        corpo = corpo or {}
        if nome == "sync_pull_profiles":
            return 200, self.profili
        if corpo.get("p_profile_id") != 1:
            return 200, []
        if nome == "sync_pull_collections":
            return 200, [{"profile_id": 1, "collections_json": self.collections, "updated_at": "c1"}]
        if nome == "sync_pull_profile_settings_blob":
            p = corpo["p_platform"]
            return 200, [{"settings_json": self.impostazioni[p], "updated_at": f"v{self.versioni[p]}"}] if p in self.impostazioni else []
        if nome in ("sync_push_addons", "sync_push_plugins"):
            tabella = nome.rsplit("_", 1)[1]
            setattr(self, tabella, copy.deepcopy(corpo[f"p_{tabella}"]))
            return 204, None
        if nome == "sync_push_collections":
            self.collections = corpo["p_collections_json"]
            return 204, None
        if nome == "sync_push_profile_settings_blob_guarded":
            p = corpo["p_platform"]
            if corpo["p_expected_updated_at"] != (f"v{self.versioni[p]}" if p in self.versioni else None):
                return 409, {"code": "PT409", "message": "Settings changed on another device. Reload and try again."}
            self.impostazioni[p], self.versioni[p] = corpo["p_settings_json"], self.versioni.get(p, 0) + 1
            return 200, f"v{self.versioni[p]}"
        return 404, {"code": "PGRST202", "message": "function not found"}
