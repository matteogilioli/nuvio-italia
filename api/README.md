# Script per AIOStreams, AIOMetadata e Nuvio

Tre script da riga di comando per leggere e aggiornare la configurazione di tre servizi di streaming attraverso le loro API HTTP, senza passare dal browser. Usano solo la libreria standard di Python 3.9 o successivo.

| Script | Che cosa legge e scrive |
| --- | --- |
| `aiostreams.py` | La configurazione completa di AIOStreams |
| `aiometadata.py` | La configurazione completa di AIOMetadata, nel formato di esportazione dell'interfaccia |
| `nuvio.py` | Addon, plugin, collezioni, impostazioni TV e impostazioni mobile di un profilo Nuvio |

Non è un progetto ufficiale di nessuno dei tre servizi.

## Uso

Ogni script ha due comandi:

```sh
python3 aiostreams.py get stato/aiostreams.json        # salva lo stato attuale
python3 aiostreams.py set stato/aiostreams.json        # mostra che cosa cambierebbe
python3 aiostreams.py set stato/aiostreams.json --yes  # scrive e verifica
```

`aiometadata.py` e `nuvio.py` si usano allo stesso modo. Per Nuvio si sceglie il profilo con `get FILE --profile 2` (predefinito: 1); `set` usa il profilo scritto nel file.

`get` non sostituisce un file esistente, a meno di aggiungere `--force`.

`set` procede così:

1. controlla il file;
2. legge lo stato attuale e lo salva in `backups/`, con data e ora nel nome (`--backup-dir` cambia cartella);
3. mostra un riassunto delle modifiche;
4. senza `--yes` si ferma qui, senza scrivere niente;
5. con `--yes` scrive, rilegge e confronta il risultato con quello inviato.

Per tornare indietro si passa un backup a `set`.

Il riassunto mostra i nomi dei campi, i nomi degli elementi e i valori numerici o vero/falso. I testi risultano solo come «cambiato», perché possono contenere chiavi o indirizzi privati.

| Codice di uscita | Significato |
| --- | --- |
| 0 | Riuscito, oppure nessuna modifica da scrivere |
| 1 | Errore |
| 2 | Argomenti sbagliati |
| 3 | Scrittura accettata, ma lo stato riletto è diverso da quello inviato |

## Credenziali

| Servizio | Nomi |
| --- | --- |
| AIOStreams | `AIOSTREAMS_UUID`, `AIOSTREAMS_PASSWORD` |
| AIOMetadata | `AIOMETADATA_UUID`, `AIOMETADATA_PASSWORD` |
| Nuvio | `NUVIO_EMAIL`, `NUVIO_PASSWORD` |

Per ogni nome lo script prova, in quest'ordine:

1. la variabile d'ambiente, per esempio `NUVIO_PASSWORD`;
2. il file indicato dalla variabile con `_FILE` in fondo, per esempio `NUVIO_PASSWORD_FILE`;
3. il Portachiavi di macOS, servizio `streaming-setup-api`, con il nome come account.

Per salvare una voce nel Portachiavi si lascia `-w` in fondo e senza valore: il comando chiede la password e non la lascia nella cronologia.

```sh
security add-generic-password -s streaming-setup-api -a NUVIO_PASSWORD -w
```

Le credenziali non si passano mai come argomenti e gli script non le stampano.

**I file di stato e i backup contengono segreti in chiaro**: chiavi API, indirizzi di installazione, UUID. Gli script li creano leggibili solo dal proprietario e `.gitignore` esclude tutti i `.json`, ma vanno comunque tenuti fuori da repository, chat e log.

Per usare un'altra istanza ci sono `AIOSTREAMS_URL`, `AIOMETADATA_URL` e `NUVIO_API_URL`. È ammesso solo `https`, tranne verso il proprio computer.

## AIOStreams

| Operazione | Richiesta |
| --- | --- |
| Lettura | `GET /api/v1/user?raw=true` |
| Scrittura | `PUT /api/v1/user` con corpo `{"config": …}` |

L'accesso è HTTP Basic con `uuid:password`. `POST /api/v1/user/session`, che l'interfaccia usa per ricordare l'accesso nel browser, qui non serve.

- La scrittura sostituisce l'intera configurazione. Un'esportazione fatta senza credenziali le cancellerebbe: il riassunto lo segnala con «ATTENZIONE».
- Il server convalida la configurazione prima di salvarla e può scaricare i manifest degli addon: serve qualche secondo, e un addon irraggiungibile può far rifiutare la scrittura.
- Non c'è un controllo dei conflitti: se qualcuno salva dall'interfaccia fra la lettura e la scrittura, vince l'ultimo.
- I modelli (template) non sono accettati.
- Le istanze che richiedono una chiave di accesso per salvare non sono gestite: il server rifiuta la scrittura.

Sorgente: [Viren070/AIOStreams, v2.39.1](https://github.com/Viren070/AIOStreams/tree/v2.39.1), file `packages/server/src/routes/api/user.ts`, `packages/server/src/utils/basic-auth.ts` e `packages/core/src/db/repositories/users.ts`.

## AIOMetadata

| Operazione | Richiesta |
| --- | --- |
| Lettura | `POST /api/config/load/{uuid}` con corpo `{"password": …}` |
| Scrittura | `PUT /api/config/update/{uuid}` con corpo `{"config", "password", "baseVersion", "force": false}` |
| Versione | `GET /api/config/addon-info` |

- `get` produce il formato `{version, exportedAt, config, metadata}` dell'interfaccia, ma completo di ogni chiave.
- `set` accetta anche i file esportati dall'interfaccia, che toglie alcuni dati. In quel caso mantiene dal server `managers`, `managerAccounts` e `mediaServerWebhookKey`. Se mancano anche le chiavi API, mantiene pure `apiKeys`, `jellyfinUserPin`, `jellyfinUsers` e `notificationLinks`.
- Se la configurazione cambia fra la lettura e la scrittura, il server risponde 409 e lo script si ferma.
- Il server limita le letture al minuto per ogni UUID; un `set --yes` ne fa due.
- Le istanze con una password dell'addon non sono gestite. Quella predefinita non la richiede.

Sorgente: [cedya77/aiometadata, v4.3.2](https://github.com/cedya77/aiometadata/tree/v4.3.2), file `addon/index.ts`, `addon/lib/configApi.js`, `addon/lib/databaseCore.ts`, `configure/src/contexts/SaveContext.tsx` e `configure/src/lib/exportConfigFile.ts`.

## Nuvio

| Operazione | Richiesta |
| --- | --- |
| Chiave pubblica del client | `GET /.well-known/nuvio` |
| Accesso | `POST /auth/v1/token?grant_type=password` |
| Uscita | `POST /auth/v1/logout?scope=local` |
| Profili | `POST /rest/v1/rpc/sync_pull_profiles` |
| Lettura di addon e plugin | `GET /rest/v1/addons`, `GET /rest/v1/plugins` |
| Scrittura di addon e plugin | `POST /rest/v1/rpc/sync_push_addons`, `sync_push_plugins` |
| Collezioni | `POST /rest/v1/rpc/sync_pull_collections`, `sync_push_collections` |
| Impostazioni | `POST /rest/v1/rpc/sync_pull_profile_settings_blob`, `sync_push_profile_settings_blob_guarded` |

Il servizio è basato su Supabase: ogni richiesta porta la chiave pubblica in `apikey` e la sessione dell'utente in `Authorization: Bearer`. Lo script apre una sessione e alla fine chiude solo quella. Le impostazioni usano `p_platform` `tv` o `mobile`.

Nel file, `sections` contiene `addons`, `plugins`, `collections`, `settings_tv` e `settings_mobile`:

- le sezioni tolte dal file restano come sono; quelle uguali non vengono riscritte;
- ogni sezione presente sostituisce quella sul server: un addon tolto dall'elenco viene tolto dall'account;
- l'ordine degli addon e dei plugin è quello dell'elenco;
- una sezione che il profilo eredita dal profilo principale non compare e non si può scrivere: si modifica il profilo 1;
- le sezioni si scrivono una alla volta. Se una fallisce, le precedenti restano scritte e il messaggio dice quali;
- solo le impostazioni hanno un controllo dei conflitti (409). Per addon, plugin e collezioni vince l'ultimo che salva;
- un'app già aperta può risincronizzare il proprio stato: dopo una scrittura conviene riavviarla e ricontrollare con `get`.

Restano fuori le impostazioni desktop, l'ordine dei cataloghi nella schermata iniziale, le credenziali dei provider, la libreria e la cronologia.

Sorgenti: [NuvioMedia/self-host](https://github.com/NuvioMedia/self-host) (`database/migrations`), [NuvioMedia/NuvioTV](https://github.com/NuvioMedia/NuvioTV) (`core/sync`), [NuvioMedia/NuvioMobile](https://github.com/NuvioMedia/NuvioMobile) (`AddonRepository.kt`, `ProfileSettingsSync.kt`) e il JavaScript pubblico di nuvio.tv.

## Che cosa è verificato

Controlli del 26 dicembre 2026.

**Sul servizio reale, senza accesso e in sola lettura:**

- AIOStreams dichiara la versione 2.39.1; `GET /api/v1/user?raw=true` senza credenziali risponde che serve l'intestazione Basic.
- AIOMetadata dichiara la versione 4.3.2 e nessuna password dell'addon.
- `https://api.nuvio.tv/.well-known/nuvio` pubblica la chiave client e l'accesso con email e password.
- Il JavaScript di nuvio.tv contiene le chiamate di lettura elencate sopra e quelle di scrittura per collezioni e impostazioni.

**Solo dal sorgente:**

- accesso, lettura e scrittura con credenziali vere, per tutti e tre i servizi;
- `sync_push_addons` e `sync_push_plugins`: le usano le app TV e mobile e sono nel backend pubblicato, ma il sito modifica le tabelle direttamente;
- che il backend di api.nuvio.tv coincida con quello pubblicato in `self-host`;
- la lettura dal Portachiavi, provata solo con un comando finto.

Per la prima prova conviene fare un `get`, poi un `set` dello stesso file senza `--yes`: deve rispondere che non ci sono differenze.

## Test

```sh
python3 -m unittest discover -s tests
```

I test non usano la rete né il Portachiavi: parlano con un server finto su `127.0.0.1`. Coprono `get`, `set` con e senza `--yes`, backup e ripristino, accesso rifiutato, conflitti e assenza di segreti nei messaggi.
