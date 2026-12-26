# TV Italia

Addon per Nuvio e Stremio con i canali italiani gratuiti in diretta e la guida TV.

Indirizzo: `https://matteogilioli.github.io/nuvio-italia/tv/manifest.json`

- `genera.py` crea l'addon con la guida. Lo lancia GitHub Actions ogni mezz'ora.
- `aggiorna_canali.py`, poi `qualita.py` e `loghi.mjs`: riprovano i flussi e riscrivono `canali.json`. Vanno lanciati dall'Italia.
- `base.json`: i canali nazionali scelti a mano.

Elenchi, loghi e guida vengono dal progetto aperto [Zappr](https://github.com/ZapprTV); la guida di Samsung TV Plus e Pluto TV da [i.mjh.nz](https://github.com/matthuisman/i.mjh.nz). Restano fuori i canali a pagamento, quelli per adulti e i flussi protetti da chiavi.
