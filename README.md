# Filamentverwaltung

Interne Flask-Anwendung für Filamentvarianten und Bestände in ganzen Rollen. Der Teststack besteht aus Gunicorn, Microsoft SQL Server 2025 Standard Developer und einem einmalig ausgeführten Initialisierungsdienst. SQL Server speichert seine Daten im Compose-Volume `sql_data`. Der Datenbankport ist nur im Compose-Netz erreichbar.

## Erstinstallation vom Release

Auf dem Server werden Linux x86-64, Docker Engine mit Compose v2 und ein freier Webport (standardmäßig 8080) benötigt. Für den lokalen SQL-Server kommen mindestens 2 GiB RAM plus Speicher für System und App hinzu. Das Release-Image enthält die App und den ODBC-Treiber. Die serverseitige Compose-Datei nutzt standardmäßig SQL Server 2025 Standard Developer für Entwicklung und Test. [Microsoft Quickstart für SQL-Server-Container](https://learn.microsoft.com/sql/linux/install-upgrade/quickstart-install-docker) · [Docker Engine auf Debian](https://docs.docker.com/engine/install/debian/)

1. Das Installationsarchiv `filamentverwaltung-vX.Y.Z.tar.gz` und seine Prüfsumme aus der gewünschten GitHub Release herunterladen. Falls der Serverbetreiber ausschließlich Paketleserechte hat, stellt der Repository-Inhaber die beiden Dateien privat bereit. Im Download-Ordner die Prüfsumme prüfen und das Archiv in einen eigenen Installationsordner entpacken. In den folgenden Befehlen `vX.Y.Z` durch die heruntergeladene Version ersetzen.

   ```bash
   sha256sum -c filamentverwaltung-vX.Y.Z.tar.gz.sha256
   mkdir filamentverwaltung
   tar -xzf filamentverwaltung-vX.Y.Z.tar.gz -C filamentverwaltung
   cd filamentverwaltung
   ```

2. Bei einer Erstinstallation die Vorlage als `.env` anlegen und die SQL-Zugangsdaten ergänzen. Für einen lokalen SQL-Container starke eigene Kennwörter für `MSSQL_SA_PASSWORD` und `DB_APP_PASSWORD` wählen. Nach Zustimmung zu den Lizenzbedingungen `ACCEPT_EULA=Y` setzen. Bei externem MSSQL gelten die Einstellungen im Abschnitt „Externer SQL Server“. [Microsoft Softwarelizenzbedingungen](https://aka.ms/useterms) · [Microsoft ODBC Driver 18](https://learn.microsoft.com/sql/connect/odbc/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server)

   ```bash
   [ -e .env ] || install -m 600 .env.example .env
   ```

   Die Vorlage enthält den Hash für das Startpasswort `1234`. Der Schlüssel für Sitzungen wird bei der MSSQL-Einrichtung zufällig erzeugt und bleibt in der Datenbank gespeichert. Ein bereits gesetzter `APP_SECRET_KEY` hat Vorrang. `compose.yaml` legt für `app` und `init` das Image `ghcr.io/moritzk9/filamentverwaltung:latest` fest. Alte Werte für `FILAMENT_IMAGE_TAG` und `FILAMENT_IMAGE_REPOSITORY` können aus `.env` und der Shell entfernt werden.

3. Wie unten beschrieben bei `ghcr.io` anmelden, dann den Stack starten. Docker-Befehle samt Registry-Anmeldung unter demselben Betriebssystemkonto ausführen. Wer Compose mit `sudo` betreibt, verwendet auch bei `docker login` dieses Konto.

   ```bash
   docker compose pull app init
   docker compose up -d --no-build --wait
   docker compose ps -a
   curl -fsS http://127.0.0.1:8080/gesund
   ```

   `db` und `app` sollen `healthy` melden. `init` beendet sich nach erfolgreicher Schema-Einrichtung mit Code 0. Bei einem Fehler zeigt `docker compose logs --tail=50 db init app` die Dienstprotokolle.

4. Auf dem Server `http://127.0.0.1:8080` öffnen. Für den Zugriff von einem anderen Rechner einen SSH-Tunnel aufbauen und dieselbe Adresse im lokalen Browser öffnen. `SERVER` und den SSH-Benutzer entsprechend ersetzen.

   ```bash
   ssh -N -L 127.0.0.1:8080:127.0.0.1:8080 moritz@SERVER
   ```

   Melde dich bei einer neuen Installation mit `3duser` und `1234` an. Beim ersten Login musst du ein neues Passwort festlegen. Danach wählst du dein Profil und gelangst zur Bestandsübersicht. Das neue Passwort wird in MSSQL gespeichert. Bei Updates die bestehende `.env` und Datenbank weiterverwenden, damit Benutzername und Passwort erhalten bleiben.

   Einen anderen App-Benutzernamen kannst du mit `TEAM_USERNAME` in `.env` setzen. Die Änderung wird nach Neuerstellung des App-Containers wirksam.

### Ports und Bind-Adresse

| Variable in `.env` | Standard | Verwendung |
| --- | --- | --- |
| `APP_PORT` | `8080` | Veröffentlichter Web-Port auf dem Docker-Host |
| `APP_BIND_ADDRESS` | `127.0.0.1` | Bind-Adresse auf dem Docker-Host |
| `APP_CONTAINER_PORT` | `8000` | Interner Web-Port für Gunicorn, Portweiterleitung und Healthcheck |
| `MSSQL_HOST` | erforderlich bei externem MSSQL | Adresse des externen SQL Servers |
| `MSSQL_PORT` | `1433` | TCP-Port des externen SQL Servers |

Die drei Web-Einstellungen werden nach Neuerstellung des App-Containers wirksam. Bei einem anderen `APP_PORT` die Browseradresse, den SSH-Tunnel und gegebenenfalls den Reverse Proxy entsprechend anpassen. Bei Updates die bisherigen Werte in der lokalen `.env` beibehalten. Compose veröffentlicht keinen SQL-Port auf dem Docker-Host. Für Docker Engine vor Version 28 gilt die dokumentierte Einschränkung der Loopback-Portbindung. [Docker-Portbindung](https://docs.docker.com/engine/network/port-publishing/)

### Privates Paket und Registry-Anmeldung

Der Workflow veröffentlicht unter `ghcr.io/moritzk9/filamentverwaltung` mit dem `GITHUB_TOKEN` des Repositorys und der OCI-Quellangabe. GitHub legt neue Containerpakete privat an und verknüpft dieses Paket beim ersten Push mit dem Repository. [GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)

Nach der ersten freigegebenen Veröffentlichung öffnet der Repository-Inhaber die Einstellungen des Pakets `filamentverwaltung` im GitHub-Profil `moritzk9`. Die Sichtbarkeit bleibt **Private**. Für reinen Paketlesezugriff unter **Manage access** die Vererbung abschalten und den GitHub-Benutzer des Ausbilders mit der Rolle **Read** hinzufügen. Die Repository-Verknüpfung bleibt bestehen. Unter **Manage Actions access** muss `moritzk9/Filamentverwaltung` als berechtigtes Repository eingetragen sein. Für Zugriff auf die private Release-Seite sind zusätzlich Repository-Rechte erforderlich. Bei einem persönlichen privaten Repository erhalten Collaborators auch Schreibrechte, deshalb kann der Inhaber das Installationsarchiv stattdessen privat weitergeben. [Paketberechtigungen in GitHub](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility) · [Rechte persönlicher Repositorys](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/repository-access-and-collaboration/permission-levels-for-a-personal-account-repository)

Der Ausbilder erstellt in seinem GitHub-Konto einen **Personal Access Token (classic)** mit `read:packages`. Auf dem Server einmal pro Docker-Konto anmelden. Den Token bei der verdeckten Passwortabfrage eingeben. Bei Ablauf oder Widerruf des Tokens erneut anmelden. [Authentifizierung bei GitHub Container Registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry#authenticating-to-the-container-registry)

```bash
docker login ghcr.io --username GITHUB_BENUTZER_DES_AUSBILDERS
```

### Externer SQL Server

Im Installationsordner die lokale `.env` um die folgenden Zeilen ergänzen. Die Beispieladresse durch die IP-Adresse oder den DNS-Namen des externen MSSQL-Servers ersetzen und bei Bedarf den TCP-Port anpassen. Beide Compose-Dateien liegen nebeneinander. `docker compose config --services` soll in diesem Betrieb `init` und `app` ausgeben. [Compose-Dateien zusammenführen](https://docs.docker.com/reference/compose-file/merge/)

```dotenv
COMPOSE_FILE=compose.yaml:compose.external.yaml
MSSQL_HOST=192.168.1.50
MSSQL_PORT=1433
MSSQL_DATABASE=Filamentverwaltung
MSSQL_ADMIN_USER=sa
MSSQL_TRUST_SERVER_CERTIFICATE=no
```

Die Einstellung für `COMPOSE_FILE` gilt auch bei einer Installation aus dem Git-Klon. Der externe SQL-Port wird nur für die ausgehende Verbindung der App und von `init` verwendet.

`MSSQL_SA_PASSWORD` auf das SQL-Passwort des unter `MSSQL_ADMIN_USER` angegebenen Kontos setzen. Den Namen der vorhandenen Datenbank unter `MSSQL_DATABASE` eintragen. Standardmäßig heißt die Datenbank `Filamentverwaltung`. `init` braucht die passenden Rechte, um die konfigurierte Datenbank bei Bedarf anzulegen und ihr Schema einzurichten oder zu migrieren. Für den SQL-Login der App den Benutzernamen unter `DB_APP_USER` und das Passwort unter `DB_APP_PASSWORD` eintragen. Standardmäßig heißt der Login `filament_app`. Existiert der Login bereits, muss das konfigurierte Passwort dazu passen. TCP/IP und der gewählte Port müssen vom Docker-Host aus erreichbar sein. Bei Zertifikatsprüfung muss das Zertifikat für die eingetragene Adresse gültig und im Container vertrauenswürdig sein. Für ein bewusst akzeptiertes selbstsigniertes Testzertifikat lässt sich `MSSQL_TRUST_SERVER_CERTIFICATE=yes` setzen. Die Verbindung bleibt dabei verschlüsselt. [Microsoft ODBC-Verbindung und Zertifikatsprüfung](https://learn.microsoft.com/en-us/sql/connect/odbc/linux-mac/connection-string-keywords-and-data-source-names-dsns)

Bei der Erstinstallation `docker compose pull app init` und `docker compose up -d --no-build --wait` ausführen. Ein neuer externer Server übernimmt vorhandene Daten aus dem lokalen SQL-Volume durch eine gesicherte und geprüfte Wiederherstellung der Datenbank vor dem Wechsel. Die Uploads liegen weiterhin im App-Volume `design_assets`. Bei einem Wechsel eines bisher lokalen Stacks dessen Datenbankdienst nach der Sicherung mit der bisherigen Compose-Konfiguration stoppen. Sicherung und Wartung des externen SQL Servers werden auf diesem Server durchgeführt.

Bei nur einem SQL-Login denselben Namen unter `MSSQL_ADMIN_USER` und `DB_APP_USER` eintragen. Dessen Passwort steht dann in `MSSQL_SA_PASSWORD` und `DB_APP_PASSWORD`. Die Datenbank muss bereits angelegt und der Login ihr zugeordnet sein. Für Einrichtung und Updates benötigt er die Rechte für Schemaänderungen in dieser Datenbank, etwa über `db_owner`. [MSSQL-Datenbankrollen](https://learn.microsoft.com/de-de/sql/relational-databases/security/authentication-access/database-level-roles)

## Bedienung

- Die obere Navigation enthält „Startseite“, „Bestellbedarf“, „Mitarbeitende“ und „Variante anlegen“. Das Feld „Suche“ auf der Startseite findet Teiltreffer in Materialtyp, Variantenbezeichnung (Material und Farbe), Hersteller, Farbe und Barcode. Ein exakt passender Barcode hat Vorrang. Gesucht wird per Enter oder „Suchen“, und führende Nullen bleiben erhalten. Eine leere Suche zeigt den aktiven Bestand. Neue Varianten werden über „Variante anlegen“ erfasst.
- Unter „Einstellungen“ lassen sich Farben für Hell und Dunkel, Schriftart, Schriftgröße sowie je ein Hintergrundbild und Logo für beide Modi in der Vorschau ausprobieren. Pro Modus stehen das Standardbild, ein eigenes Bild oder „Kein Hintergrundbild“ zur Auswahl. „Speichern“ übernimmt die Einstellungen teamweit. Wird ein eigenes Logo entfernt, erscheint das Standardlogo für diesen Modus. Bisher gemeinsam gespeicherte eigene Bilder werden für beide Modi übernommen. Alte Galerie-Auswahlen werden beim Update auf das Standardbild des jeweiligen Modus zurückgesetzt. Der Hell-/Dunkel-Schalter speichert die Moduswahl pro Browser. Das Zurücksetzen erfordert eine Bestätigung.
- Designbilder dürfen als PNG, JPEG oder WebP hochgeladen werden, bis 5 MiB je Datei, 4096 Pixel je Seite und 12 Megapixel insgesamt je Bild. Das Logo des aktiven Modus und der gewählte Hintergrund erscheinen bereits beim Login. Einstellungen und Dateiverweise stehen in MSSQL, eigene Bilder liegen im Compose-Volume `design_assets`.
- Der Reiter „Bestellbedarf“ zeigt aktive Varianten mit positivem Bestellbedarf. „CSV exportieren“ berücksichtigt denselben Barcodesuchwert. Die Datei verwendet UTF-8 mit BOM, Semikolon und Excel-taugliche Maskierung möglicher Formeleingaben. Zum Erhalt führender Nullen beim Excel-Import die Barcode-Spalte als Text importieren.
- Beim Anlegen liegt der Fokus im Barcodefeld. Ein Scanner mit Enter-Suffix wechselt danach zum Materialtyp. USB- und Bluetooth-Scanner dafür in den Tastaturmodus stellen und das Tastaturlayout des Rechners verwenden.
- Barcode und Lagerort sind optional. Der Lagerort erscheint in der Bestandsliste und in den Variantendetails.
- „Internen Barcode erzeugen“ vergibt bei Bedarf einen eindeutigen Code. „Barcode-Etikett drucken“ öffnet die Druckansicht mit Code 128, Variantenbezeichnung und lesbarem Code. Verwende für scannbare Etiketten druckbare ASCII-Zeichen. Bereits gespeicherte Barcodes mit anderen Zeichen erscheinen auf dem Etikett als Text und bleiben über die Suche auffindbar.
- „Archivieren“ blendet die Variante aus Bestand, Bestellbedarf und Export aus. Das Archiv ermöglicht die Wiederherstellung. Eine Suche nach ihrem Barcode zeigt den Archivstatus und einen Link zur Variante. Bestand, Barcode und Buchungen bleiben erhalten. Vor dem Bearbeiten oder Buchen die Variante wiederherstellen.
- „Variante löschen“ steht für Varianten ohne Buchungen zur Verfügung und zeigt eine Bestätigung mit Variante und Istbestand.
- Ein leeres Ist-Feld ergibt beim Anlegen 0. Ein leeres Soll-Feld lässt die Bestellmenge offen. Bei einem Sollwert entspricht die Bestellmenge dem Fehlbestand. Bei erfülltem Soll ist sie 0.
- Nach der Anmeldung mit dem Teamkonto auf „Wer arbeitet gerade?“ das eigene Profil auswählen. Sind noch keine Profile vorhanden, dort das erste anlegen. Die Kopfzeile zeigt das aktive Profil. „Profil wechseln“ öffnet die Auswahl in derselben Sitzung, „Abmelden“ beendet sie.
- Unter „Mitarbeitende“ lassen sich Profile anlegen, umbenennen und nach Bestätigung löschen. Wareneingang, Verbrauch und Inventur verwenden automatisch das aktive Profil. Wenn es gelöscht wurde, das Profil erneut wählen und die Buchung neu eingeben. SQL Server speichert Bestand, Buchung und den zum Buchungszeitpunkt gültigen Anzeigenamen gemeinsam.
- Die Detailansicht zeigt die neueste Buchung zuerst, mit Zeitpunkt in UTC, Buchungsart, Änderung, Bestand vor und nach der Buchung, Anzeigename und optionaler Notiz. Eine Umbenennung oder Löschung wirkt sich auf künftige Buchungen aus. Für Buchungen ohne gespeicherten Namen steht dort „Keine Angabe“, etwa beim automatisch erfassten Anfangsbestand oder bei älteren Buchungen.

## Umstieg von der bisherigen Installation mit lokalem Build

Im selben Installationsordner arbeiten und `.env`, Compose-Projektnamen, Dienstnamen sowie die vorhandenen Volumes weiterverwenden. Vor dem Wechsel den tatsächlichen Projektnamen mit `docker compose ls` ermitteln. Wurde der Stack bisher mit `-p` oder `COMPOSE_PROJECT_NAME` gestartet, dieselbe Einstellung für alle folgenden Befehle verwenden. Mit `docker compose ps -a` prüfen, dass `db` zum bisherigen Projekt gehört. Die SQL-Daten liegen im Volume `sql_data`, die Uploads in `design_assets`.

1. Die laufende App anhalten und SQL-Datenbank, Upload-Volume und `.env` wie unten sichern. Die bisherige Compose-Datei für eine Rückkehr zum lokalen Build aufbewahren, ebenso dessen App-Image.
2. Aus dem entpackten Release-Archiv **nur** dessen `compose.yaml` über die bisherige Datei im vorhandenen Installationsordner kopieren. Die vorhandene `.env` behalten. Bei Bedarf einen festen Tag ergänzen. Mit `docker compose config --images` lassen sich die aufgelösten Imagenamen prüfen.
3. Den nachfolgenden Update-Ablauf ausführen. Bei der Prüfung von `docker compose ps -a` muss derselbe Datenbankdienst zum selben Projekt sichtbar sein. Anschließend Anmeldung, Profile, Bestand und Design prüfen.

Git-Klon und Release-Archiv verwenden dieselbe `compose.yaml`. `docker compose pull app init` kann direkt im Installationsordner ausgeführt werden. Alle Befehle für eine Installation müssen dieselbe Compose-Konfiguration und denselben Projektnamen verwenden.

## App-Updates und Rückkehr zur vorherigen Version

Vor dem Update die Release-Hinweise und die README aus dem neuen Archiv prüfen. Neue Compose- oder `.env`-Einstellungen gegebenenfalls übernehmen und die vorhandenen Ports, Zugangsdaten, Einstellungen und Volumes beibehalten. Für die Rückkehr die bisher eingesetzte Release-Version festhalten. Bei `latest` und `stable` zeigt `docker inspect --format '{{ index .Config.Labels "org.opencontainers.image.version" }}' "$(docker compose ps -q app)"` die Version des laufenden Images an. Vor der Migration eine SQL-Sicherung und die dazu passende Sicherung der Uploads erstellen.

Der fest eingetragene Tag `latest` lädt die neueste freigegebene stabile Version. Vor dem Update mit `docker compose config --images` prüfen, dass beide App-Dienste `ghcr.io/moritzk9/filamentverwaltung:latest` verwenden. Den Ablauf im Installationsordner ausführen.

```bash
docker compose pull app init &&
docker compose stop app &&
docker compose up --no-build --no-deps --pull never --force-recreate --exit-code-from init init &&
docker compose up -d --no-build --no-deps --pull never --wait app
```

Der Pull aktualisiert nur die Images von `app` und `init`. `--no-deps` lässt den vorhandenen `db`-Container unabhängig von lokal verfügbaren SQL-Images weiterlaufen. Erst wenn `init` die Migration erfolgreich abgeschlossen hat, startet `app` mit dem geladenen Image. Mit `docker compose ps -a` und `curl -fsS http://127.0.0.1:8080/gesund` prüfen. Bei einem Migrationsfehler zuerst `docker compose logs init` prüfen.

Für ein Rollback eine separate `compose.rollback.yaml` anlegen und für beide Dienste denselben früheren Versionstag eintragen:

```yaml
services:
  app:
    image: ghcr.io/moritzk9/filamentverwaltung:v1.0.2
  init:
    image: ghcr.io/moritzk9/filamentverwaltung:v1.0.2
```

In `.env` vorübergehend `COMPOSE_FILE=compose.yaml:compose.rollback.yaml` setzen. Bei externem MSSQL `COMPOSE_FILE=compose.yaml:compose.external.yaml:compose.rollback.yaml` verwenden. Anschließend dieselben vier Update-Befehle ausführen. Für die Rückkehr zu `latest` die Rollback-Datei wieder aus `COMPOSE_FILE` entfernen und erneut aktualisieren.

Ein reiner Image-Wechsel funktioniert, wenn die vorherige App das aktuelle SQL-Schema, die vorhandenen Daten und das Uploadformat unterstützt. Das Init-Image führt keine Abwärtsmigration durch. Bei einer inkompatiblen Migration App und Schreiber anhalten, die SQL-Sicherung und bei geänderten Uploads deren zusammengehörige Sicherung vom Stand vor dem Update wiederherstellen und dann die vorherige Version starten. Änderungen nach dem Sicherungszeitpunkt sind in diesem alten Stand nicht enthalten. Für die Rückkehr zum früheren lokalen Build die gesicherte Compose-Datei und das passende lokale Image im selben Projekt verwenden, ebenfalls erst nach Prüfung der Datenkompatibilität.

SQL-Server-Updates getrennt planen, sichern und testen. `MSSQL_IMAGE` kann einen geprüften SQL-Server-Tag oder -Digest enthalten. Nur bei der bewussten SQL-Wartung `docker compose pull db` und anschließend `docker compose up -d --no-build --wait db` verwenden. Nach der Wartung den App-Zugriff prüfen.

## Sicherung

Vor einer Migration zuerst `docker compose stop app` ausführen, damit SQL-Daten und Uploads denselben Stand haben. Die lokale `.env` separat geschützt sichern.

Für eine native Vollsicherung SQL Server den Dump schreiben lassen, prüfen und aus dem Container kopieren. Die Zugangsdaten werden aus der lokalen Containerkonfiguration verwendet.

```bash
umask 077
mkdir -p backups
backup="filament-$(date -u +%Y%m%dT%H%M%SZ).bak"
database=$(docker compose config --format json | python3 -c 'import json, sys; print(json.load(sys.stdin)["services"]["init"]["environment"]["MSSQL_DATABASE"])') &&
docker compose exec -T db sh -c '
  path="/var/opt/mssql/data/$1"
  quote=$(printf "\047")
  export SQLCMDPASSWORD="$MSSQL_SA_PASSWORD"
  /opt/mssql-tools18/bin/sqlcmd -S localhost -d "$2" -U sa -C -b -Q "
    DECLARE @database sysname = DB_NAME();
    BACKUP DATABASE @database TO DISK = N${quote}${path}${quote} WITH COPY_ONLY, CHECKSUM;
    RESTORE VERIFYONLY FROM DISK = N${quote}${path}${quote} WITH CHECKSUM;"
' sh "$backup" "$database" &&
docker compose exec -T db cat "/var/opt/mssql/data/$backup" > "backups/$backup" &&
chmod 600 "backups/$backup" &&
docker compose exec -T db rm -- "/var/opt/mssql/data/$backup"
```

Sicherungen verschlüsselt außerhalb des Hosts aufbewahren und Wiederherstellungen regelmäßig an einer separaten SQL-Instanz testen. Nach einem Restore den Datenbankbenutzer bei Bedarf mit `ALTER USER [Datenbankbenutzer] WITH LOGIN = [SQL-Login]` auf den Server-Login abbilden. Passwortänderungen auf einem bestehenden Volume erfordern die entsprechende SQL-Login-Änderung und Aktualisierung der lokalen Konfiguration. [Microsoft SQL Server-Backup und Wiederherstellung](https://learn.microsoft.com/sql/relational-databases/backup-restore/back-up-and-restore-of-sql-server-databases)

Das Upload-Volume parallel zur SQL-Sicherung bei angehaltener App sichern. Den zuvor im SQL-Beispiel gesetzten Dateinamen `backup` als gemeinsamen Bezug verwenden. Die Sicherung nutzt das vorhandene lokale App-Image.

```bash
docker compose run --rm -T --no-deps --entrypoint tar app \
  -C /var/lib/filament-design -cf - . > "backups/${backup%.bak}-uploads.tar"
tar -tf "backups/${backup%.bak}-uploads.tar"
```

Zum Wiederherstellen eines Teamdesigns die zusammengehörige SQL-Sicherung und das Upload-Archiv verwenden. Das Archiv in ein leeres, für den App-Benutzer beschreibbares Ersatzvolume einspielen. Im laufenden Projekt die vorhandenen Volumes behalten. `docker compose down -v` löscht beide Volumes.

## HTTPS im Intranet und SQL-Server-Edition

Für den Intranetbetrieb einen Reverse Proxy auf demselben Host mit internem DNS-Namen und einem von den Clients als vertrauenswürdig eingestuften TLS-Zertifikat konfigurieren. Der Proxy leitet HTTPS-Anfragen an `http://127.0.0.1:8080` weiter. `COOKIE_SECURE=true` in `.env` setzen, den App-Container mit Compose aktualisieren und den Zugriff über die HTTPS-Adresse prüfen. Die SQL-Verbindung im Teststack verschlüsselt den Verkehr mit dem Containerzertifikat. Für einen produktiven Datenbankdienst ein vertrauenswürdiges Zertifikat vorsehen und die Zertifikatsprüfung im ODBC-Verbindungsstring aktivieren.

SQL Server Developer ist für Entwicklung und Test lizenziert. Für den produktiven Einsatz kann Express bei ausreichenden Ressourcen- und Datenbankgrößenlimits passen. Bei höheren Anforderungen Standard oder Enterprise anhand der benötigten Funktionen und Lizenzierung wählen. Die Edition vor einer Produktionsmigration festlegen, eine Wiederherstellung mit der gewählten Edition testen und die App-Berechtigungen prüfen. [Microsoft SQL Server 2025 Editionen](https://learn.microsoft.com/sql/sql-server/editions-and-components-of-sql-server-2025) · [Microsoft Lizenzierungsleitfaden](https://www.microsoft.com/licensing/guidance/SQL)

## Releases

Die GitHub-Actions-Datei `.github/workflows/release.yml` startet bei einem gepushten stabilen Versionstag im Format `vMAJOR.MINOR.PATCH`. Sie testet das gebaute Linux-amd64-Image mit MSSQL, veröffentlicht den festen Versionstag und erstellt danach eine GitHub Release mit Änderungsübersicht, Image-Digest, Installationsarchiv und SHA-256-Prüfsumme. `stable` und `latest` übernehmen den Digest des höchsten veröffentlichten stabilen Versionstags. Entwürfe und Vorabversionen werden bei der Auswahl übersprungen. Ein manueller Lauf des Workflows aktualisiert die beiden Tags auf Basis der bestehenden Releases. Commits auf dem Projektbranch erstellen keine Release.

Für neue Versionen die für den Server relevanten Compose- oder `.env`-Änderungen und die SQL-/Upload-Kompatibilität in der mitgelieferten README festhalten. Bereits veröffentlichte Versionstags beibehalten.

## HTTP-Abnahmetest

Der Workflow verwendet `bash tests/release_smoke.sh IMAGE:TAG` mit einem vorgebauten Image, einem separaten Compose-Projekt, leeren Volumes und einem eigenen Port. Die Abnahme prüft die Einrichtung aus der Vorlage, den erzwungenen Passwortwechsel und den Login nach Neuerstellung der App. Sie prüft auch den Erhalt von Bestand, Profilen, Einstellungen und Uploads. `tests/http_smoke.py` kann mit `--after-recreate` die zuvor geschriebenen Buchungen erneut prüfen. Für Tests gegen eine bestehende Installation lässt sich der Benutzername mit `TEST_TEAM_USERNAME` setzen. Für den physischen Scanner den Ablauf beim Anlegen und Suchen mit einem Gerät im Tastaturmodus prüfen.

`python3 tests/inventory_extensions.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` prüft Historie, Lagerort, CSV, Etikett, Archiv und Wiederherstellung im getrennten Teststack. Für die praktische Etikettenprüfung ein Etikett drucken und den Code im Barcode-Suchfeld mit dem Scanner einlesen.

`python3 tests/employee_profiles.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` prüft die Profilauswahl und Buchungszuordnung in einem frischen Teststack. Danach prüft `python3 tests/navigation_browser.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` Maus, Tastatur und mobile Breite mit Playwright und Chromium. Der Browsertest verwendet das zuvor angelegte Profil Lena.
