# Configuration / Konfiguration

Copy `.env.example` to `.env`, fill in the empty credentials, then run
`docker compose config --quiet`.

| Variable                | Meaning / Bedeutung                                                                                                                      | Default   |
| ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- | --------- |
| `LRTMP2_API_TOKEN`      | Shared server and panel API token; 32–256 ASCII letters/digits, `-` or `_`                                                               | required  |
| `SECRET_KEY`            | Stable panel encryption/session secret; keep with panel database                                                                         | required  |
| `PANEL_PASSWORD`        | Admin password for both panels; at least 12 characters (RTMPPanel) and not `password` (SLSPanel) / Admin-Passwort, mindestens 12 Zeichen | required  |
| `PANEL_USERNAME`        | Panel admin username / Benutzername                                                                                                      | admin     |
| `REQUIRE_LOGIN`         | Panel authentication / Anmeldung                                                                                                         | True      |
| `LRTMP2_DOMAIN`         | Public domain/IP used in stream URLs / Öffentliche Domain/IP                                                                             | localhost |
| `RTMP_PORT`             | Published RTMP port / Host-Port RTMP                                                                                                     | 1935      |
| `RTMP_API_PORT`         | Published API port; internal API stays on 8080 / Host-Port API                                                                           | 8090      |
| `RTMPPANEL_PORT`        | Published panel port; internal panel stays on 8000 / Host-Port Panel                                                                     | 8001      |
| `PANEL_LANG`            | Interface language / Sprache                                                                                                             | en        |
| `TZ`                    | Container timezone / Zeitzone                                                                                                            | UTC       |
| `SESSION_COOKIE_SECURE` | Set True behind HTTPS / Bei HTTPS aktivieren                                                                                             | False     |

Generate the API token and encryption secret separately using `openssl rand -hex 32`. Choose a
strong panel password. `.env` is local configuration and must not be committed. `LRTMP2_API_TOKEN`
seeds a **new** server database; an existing database keeps its stored token. Use that token for the
panel instead of generating another one. Keep `SECRET_KEY` unchanged when reusing the panel
database, or stored stream keys cannot be decrypted.

API-Token und Secret getrennt mit `openssl rand -hex 32` erzeugen. Ein starkes Passwort wählen.
`.env` bleibt lokal. Eine bestehende Server-Datenbank behält ihren Token; diesen auch im Panel
verwenden. Den `SECRET_KEY` bei bestehender Panel-Datenbank unverändert lassen, damit gespeicherte
Stream-Keys entschlüsselt werden können.

## Storage and networking / Daten und Netzwerk

Compose uses project-prefixed named volumes for `/data`. Keep the project name stable
(`docker compose -p NAME ...`) when updating. The shell installer uses volumes named
`rtmp-server-data` and `rtmppanel-data` directly. Compose and the shell installer are separate
deployment methods; do not run them over the same container names or switch without a data
migration.

The server stack connects panel and backend through Docker DNS (`http://rtmp-server:8080`). The
standalone panel uses `LRTMP2_API_URL` (default `http://host.docker.internal:8090`, Docker Engine
20.10+). For another host, set its reachable API URL. `localhost` inside the panel container refers
to the panel itself.

Compose verwendet projektbezogene Volumes. Den Projektnamen bei Updates beibehalten. Shell-Installer
und Compose sind getrennte Installationswege und verwenden unterschiedliche Volume-Namen; beim
Wechsel Daten ausdrücklich migrieren. Im gemeinsamen Stack erreicht das Panel den Server über
`rtmp-server:8080`; beim einzelnen Panel die vom Container erreichbare `LRTMP2_API_URL` setzen.

## Troubleshooting / Fehlerbehebung

- API errors: check `docker compose logs rtmp-server`, the API URL and shared token. Existing
  databases ignore a different token supplied through the environment.
- Panel refuses startup: configure a nonempty `SECRET_KEY`; verify `/data` is writable by the
  image's non-root user.
- Login: check `REQUIRE_LOGIN`, `PANEL_USERNAME`, `PANEL_PASSWORD` and HTTPS cookie settings.
- Existing host volume: back up first and make it writable for the image's `openrtmp` user. Do not
  make the database world-writable.
- Bei API-Fehlern URL, Token und Server-Logs prüfen; bei Login-Problemen Zugangsdaten und
  HTTPS-Cookies prüfen. Datenvolumes müssen für den Container-Benutzer schreibbar sein.

## Optional SRTLA / SLSPanel stack

The default Compose deployment starts RTMP and RTMPPanel. Add SRTLA using:

```bash
# New database: choose the admin API key yourself (at least 24 characters).
echo "SLS_ADMIN_KEY=ak_$(openssl rand -hex 32)" >> .env
docker compose --profile srtla up -d
```

The SRTLA server is [sls-srtla](https://github.com/AlexanderWagnerDev/sls-srtla) with the `/api/v1`
API and requires the matching SLSPanel beta. `SLS_ADMIN_KEY` only seeds an empty database and
SLSPanel uses it unless `SLS_API_KEY` is set. Without `SLS_ADMIN_KEY`, sls-srtla prints a generated
key once (`docker compose logs srtla-server`, line `generated admin API key: ak_…`); copy it into
`SLS_API_KEY` and recreate SLSPanel with `docker compose --profile srtla up -d slspanel` so it picks
up the key. An existing SLS `streams.db` in the volume is backed up and imported on the first start
and keeps its API keys, so keep using the existing `SLS_API_KEY`. Statistics URLs use the per-stream
stats key shown by SLSPanel: `http://host:8789/stats?key=sk_…`.

SLSPanel uses host port 8000, SRTLA stats 8789, SRT publishing 4001/UDP, playback 4000/UDP and SRTLA
5000/UDP. Both panels use PANEL_USERNAME/PANEL_PASSWORD, mapped to SLSPanel v0.0.21
USERNAME/PASSWORD. With REQUIRE_LOGIN=True, the password must not be empty or literally `password`.
Use Docker Compose v2, and single-quote `.env` passwords containing `$`. Optionally set
SLS_STATS_PUBLIC_DOMAIN_IP for browser-visible statistics URLs and SLS_STATS_SCHEME for http/https;
the internal API address stays unchanged. WUD is available through the interactive installer; it is
not part of this Compose stack.

Der SRTLA-Server ist sls-srtla mit der `/api/v1`-API und benötigt das passende SLSPanel-Beta. Bei
einer neuen Datenbank `SLS_ADMIN_KEY` (mindestens 24 Zeichen) in `.env` setzen und
`docker compose --profile srtla up -d` ausführen; SLSPanel verwendet diesen Key, sofern
`SLS_API_KEY` leer ist. Ohne `SLS_ADMIN_KEY` gibt sls-srtla einmalig einen Key im Log aus
(`generated admin API key: ak_…`), der nach `SLS_API_KEY` übernommen wird; danach SLSPanel mit
`docker compose --profile srtla up -d slspanel` neu erstellen, damit es den Key übernimmt. Eine
bestehende SLS-`streams.db` wird beim ersten Start gesichert und importiert und behält ihre
API-Keys. Statistik-URLs verwenden den Stats-Key pro Stream aus SLSPanel:
`http://host:8789/stats?key=sk_…`. SLSPanel läuft auf Port 8000. Bei aktivem Login ist ein
nicht-leeres Passwort ungleich `password` erforderlich. Docker Compose v2 verwenden; Passwörter mit
`$` in `.env` in einfache Anführungszeichen setzen. `SLS_STATS_PUBLIC_DOMAIN_IP` und
`SLS_STATS_SCHEME` erlauben eine öffentliche Statistik-Domain mit HTTP/HTTPS unabhängig vom internen
API-Endpunkt. WUD ist optional im interaktiven Installer enthalten. Die Compose-Volumes sind
projektbezogen und unterscheiden sich von denen des Shell-Installers.

The shell installer accepts `SLS_STATS_PUBLIC_DOMAIN_IP` and `SLS_STATS_SCHEME` as process
environment overrides (for example,
`SLS_STATS_PUBLIC_DOMAIN_IP=stats.example.com SLS_STATS_SCHEME=https bash install.sh`). On updates,
legacy WEB_USERNAME/WEB_PASSWORD values migrate to USERNAME/PASSWORD unless current variables
already exist. Invalid SLSPanel credentials abort an update before the running container is stopped.

Der Shell-Installer akzeptiert Statistik-Einstellungen über seine Prozessumgebung. Updates migrieren
alte `WEB_USERNAME`/`WEB_PASSWORD`-Werte zu `USERNAME`/`PASSWORD`; aktuelle Variablen haben Vorrang.
Ungültige Anmeldedaten verhindern den Austausch des laufenden Containers.

### Old publisher keys and your own sls-srtla configuration

| Variable                       | Values                                         | Meaning                                                                |
| ------------------------------ | ---------------------------------------------- | ---------------------------------------------------------------------- |
| `SLS_LEGACY_PUBLISHER_ALIASES` | `true`, `false`                                | Keep accepting old publisher keys with a slash, such as `live/stream1` |
| `SLS_LEGACY_STATS_MODE`        | `disabled`, `legacy_sls_1_5`, `legacy_sls_1_0` | Serve the old `/stats/{id}` addresses; they need no key                |

Both are off by default and override the configuration file. Set them before the first start with an
old SLS database, so the import keeps the old keys. If the database is already imported, add the old
keys in SLSPanel.

For all other settings, copy
[`config.toml`](https://github.com/AlexanderWagnerDev/srtla-server-docker/blob/main/conf/config.toml),
edit it and make it readable (`chmod 644 config.toml`). Keep the ports in it unchanged.

- **Compose:** set the variables in `.env`. To use your own file, enable the prepared line in
  `docker-compose.yml`, then run `docker compose --profile srtla up -d`:

```yaml
volumes:
  - srtla-server-data:/var/lib/sls
  - ./config.toml:/etc/sls-srtla/config.toml:ro
```

- **Shell installer:** a new installation asks for the old keys and for the path to your file. For
  an existing installation, pass the settings and choose option 4 (update):

```bash
SLS_LEGACY_PUBLISHER_ALIASES=true SLS_CONFIG_FILE=/path/to/config.toml bash install.sh
```

Leave out what you do not need. Later updates keep these settings. Invalid settings abort an update
before the running container is stopped. Do not edit the file during an update. If the new container
cannot start, the installer restores the old one; after an interrupted update, choose option 4
again. After editing the file, run `docker restart srtla-server`.

### Alte Publisher-Keys und eigene sls-srtla-Konfiguration

`SLS_LEGACY_PUBLISHER_ALIASES=true` nimmt alte Publisher-Keys mit Schrägstrich wie `live/stream1`
weiter an. `SLS_LEGACY_STATS_MODE` (`legacy_sls_1_5` oder `legacy_sls_1_0`) stellt die alten
Adressen `/stats/{id}` bereit, die keinen Key brauchen. Beides ist standardmäßig aus und hat Vorrang
vor der Konfigurationsdatei. Vor dem ersten Start mit einer alten SLS-Datenbank setzen, damit der
Import die alten Keys übernimmt. Ist die Datenbank schon importiert, die alten Keys im SLSPanel
anlegen.

Für alles andere die
[`config.toml`](https://github.com/AlexanderWagnerDev/srtla-server-docker/blob/main/conf/config.toml)
kopieren, anpassen und lesbar machen (`chmod 644 config.toml`). Die Ports darin nicht ändern.

- **Compose:** Die Variablen in `.env` setzen. Für eine eigene Datei die vorbereitete Zeile in der
  `docker-compose.yml` aktivieren (siehe oben) und `docker compose --profile srtla up -d` ausführen.
- **Shell-Installer:** Eine Neuinstallation fragt nach den alten Keys und nach dem Pfad zur eigenen
  Datei. Bei einer bestehenden Installation den Befehl oben verwenden und Option 4 (Aktualisieren)
  wählen. Nicht benötigte Angaben weglassen.

Spätere Updates behalten diese Einstellungen. Ungültige Einstellungen brechen ein Update ab, bevor
der laufende Container gestoppt wird. Die Datei während eines Updates nicht ändern. Startet der neue
Container nicht, stellt der Installer den alten wieder her; nach einem abgebrochenen Update erneut
Option 4 wählen. Nach Änderungen an der Datei `docker restart srtla-server` ausführen.

## Installer networking / Installer-Netzwerk

The shell installer creates the user-defined `openrtmp` network and connects RTMP server and panel
to it. Panel API requests use `http://rtmp-server:8080`, independently of the public address and
published host port. Browser stats links continue to use the public address. Container updates
preserve all network memberships. RTMP services on host/none networks require explicit migration to
the user-defined network before updating.

Der Installer verbindet RTMP-Server und Panel über das Docker-Netz `openrtmp`; API-Aufrufe bleiben
bei `rtmp-server:8080`. Öffentliche Adresse und eigene Ports gelten weiterhin für
Browser-Statistiklinks. Netzmitgliedschaften bleiben bei Updates erhalten. Host-/None-Netze vor dem
Update ausdrücklich auf das gemeinsame Netz umstellen.

## Browser stats and worker settings / Browser-Statistiken und Worker

The panel's API URL stays internal (`http://rtmp-server:8080`). Set `LRTMP2_STATS_URL` to a
browser-reachable backend URL, including a custom port. When left blank, the example uses localhost
and `RTMP_API_PORT`; replace it with a public domain for remote viewers. API requests and browser
stats URLs are independent.

The default `GUNICORN_WORKERS=1` works with `RATELIMIT_STORAGE_URI=memory://`. Multiple workers
require a separately deployed shared session/rate-limit backend, for example Redis. To intentionally
disable login, set both `REQUIRE_LOGIN=False` and `ALLOW_INSECURE_NO_LOGIN=1`; the default
acknowledgement is 0.

Die API bleibt im Docker-Netz. `LRTMP2_STATS_URL` erhält die im Browser erreichbare Backend-Adresse
einschließlich eines eigenen Ports. Leer verwendet das Beispiel localhost und `RTMP_API_PORT`; für
entfernte Zuschauer eine öffentliche Domain eintragen. Ein Worker funktioniert mit `memory://`;
mehrere Worker benötigen einen gemeinsamen Session-/Rate-Limit-Backend. Zum bewussten Abschalten der
Anmeldung zusätzlich `ALLOW_INSECURE_NO_LOGIN=1` setzen.

The shell installer runs RTMPPanel over plain HTTP and therefore sets `SESSION_COOKIE_SECURE=False`;
with secure cookies the browser drops the login cookie and every login fails. If the panel is only
reachable through an HTTPS reverse proxy, run `SESSION_COOKIE_SECURE=True bash install.sh`. Updates
(option 4) add the missing setting to older installations and keep existing cookie, public URL and
proxy settings.

Der Shell-Installer betreibt RTMPPanel über HTTP und setzt deshalb `SESSION_COOKIE_SECURE=False`;
mit sicheren Cookies verwirft der Browser das Login-Cookie und jede Anmeldung schlägt fehl. Ist das
Panel nur über einen HTTPS-Reverse-Proxy erreichbar, `SESSION_COOKIE_SECURE=True bash install.sh`
verwenden. Updates (Option 4) ergänzen die fehlende Einstellung bei älteren Installationen und
behalten vorhandene Cookie-, URL- und Proxy-Einstellungen bei.
