# Filamentverwaltung

Interne Flask-Anwendung für Filamentvarianten und Bestände in ganzen Rollen. Der Teststack besteht aus Gunicorn, Microsoft SQL Server 2025 Standard Developer und einem einmalig ausgeführten Initialisierungsdienst. SQL Server speichert seine Daten im Compose-Volume `sql_data`. Der Datenbankport ist nur im Compose-Netz erreichbar.

## Installation 

Voraussetzungen sind ein Linux-Host mit x86-64, Docker Engine mit Compose v2, Python 3, freier Port 8080 und Lesezugriff auf das private Repository. Für SQL Server stehen mindestens 2 GiB RAM sowie zusätzlicher Speicher für das Betriebssystem und die App bereit. [Microsoft Quickstart für SQL-Server-Container](https://learn.microsoft.com/sql/linux/install-upgrade/quickstart-install-docker) · [Docker Engine auf Debian](https://docs.docker.com/engine/install/debian/)

1. Repository klonen und in das Projekt wechseln.

   ```bash
   git clone https://github.com/moritzk9/Filamentverwaltung.git
   cd Filamentverwaltung
   ```

2. Die Microsoft-Lizenzbedingungen für die Testedition und den ODBC-Treiber prüfen. Nach der Zustimmung eine eigene Konfiguration erzeugen. Das Skript erzeugt zufällige Zugangsdaten, schreibt die Konfiguration mit Dateimodus 600 und überschreibt keine vorhandene Installation. `.env.example` dokumentiert die Felder. [Microsoft Softwarelizenzbedingungen](https://aka.ms/useterms) · [Microsoft ODBC Driver 18](https://learn.microsoft.com/sql/connect/odbc/linux-mac/installing-the-microsoft-odbc-driver-for-sql-server)

   ```bash
   python3 configure.py --accept-eula
   ```

3. Stack starten und prüfen. Alle Docker-Kommandos setzen Zugriff auf den Docker-Dienst voraus. Bei einer Einrichtung mit sudo die Docker-Kommandos entsprechend mit `sudo` ausführen.

   ```bash
   docker compose up -d --build --wait
   docker compose ps -a
   docker compose logs --tail=50 db init app
   curl -fsS http://127.0.0.1:8080/gesund
   ```

   `db` und `app` sollen `healthy` melden. `init` beendet sich nach erfolgreicher Schema-Einrichtung mit Code 0. Der Init-Dienst setzt das App-Konto auf. Der Webdienst verwendet ausschließlich dieses Konto mit Schreibrechten auf Varianten und Buchungen.

4. Auf dem Server `http://127.0.0.1:8080` öffnen. Für den Zugriff von einem anderen Rechner einen SSH-Tunnel einrichten und danach dieselbe Adresse lokal im Browser öffnen. `SERVER` und den SSH-Benutzer entsprechend ersetzen.

   ```bash
   ssh -N -L 127.0.0.1:8080:127.0.0.1:8080 moritz@SERVER
   ```

   Der Benutzername lautet `team`. Das einmalig erzeugte Passwort steht lokal in `.secrets/team-passwort`. Nach Übernahme in den Passwortmanager kann die Passwortdatei entfernt werden. Die App erhält den scrypt-Hash, der in `.env` steht. Beide Dateien gehören ausschließlich in die lokale Installation. Ein abweichender Webport lässt sich bei der Einrichtung mit `--port` oder später über `APP_PORT` in `.env` festlegen.

   Docker weist für Engine-Versionen vor 28 auf möglichen Zugriff benachbarter Rechner im selben Layer-2-Segment trotz Loopback-Portbindung hin. Auf solchen Hosts die Erreichbarkeit vom Nachbarrechner prüfen und den Zugriff bei Bedarf über die Host-Firewall begrenzen oder Engine aktualisieren. [Docker-Portbindung](https://docs.docker.com/engine/network/port-publishing/)

## Bedienung

- Die obere Navigation enthält „Startseite“, „Bestellbedarf“, „Mitarbeitende“ und „Variante anlegen“. Das Feld „Suche“ auf der Startseite findet Teiltreffer in Materialtyp, Variantenbezeichnung (Material und Farbe), Hersteller, Farbe und Barcode. Ein exakt passender Barcode hat Vorrang. Gesucht wird per Enter oder „Suchen“, und führende Nullen bleiben erhalten. Eine leere Suche zeigt den aktiven Bestand. Neue Varianten werden über „Variante anlegen“ erfasst.
- Unter „Einstellungen“ lassen sich Farben für Hell und Dunkel, Schriftart, Schriftgröße, Hintergrundbild und Logo in der Vorschau ausprobieren. „Speichern“ übernimmt die Einstellungen teamweit. Der Hell-/Dunkel-Schalter speichert die Moduswahl weiterhin pro Browser. Das Zurücksetzen erfordert eine Bestätigung.
- Designbilder dürfen als PNG, JPEG oder WebP hochgeladen werden, bis 5 MiB je Datei, 4096 Pixel je Seite und 12 Megapixel insgesamt je Bild. Alle gespeicherten Designbilder erscheinen bereits beim Login. Einstellungen und Dateiverweise stehen in MSSQL, die Bilder liegen im Compose-Volume `design_assets`.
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

## Updates und Sicherung

Vor Updates eine SQL-Sicherung erstellen. Danach den Repository-Stand per Fast-Forward aktualisieren, die Images bauen und den Stack neu starten. Der Init-Dienst ergänzt nach Bedarf Lagerort, Archivstatus, Buchungsnotizen, Mitarbeitendenprofile und den gespeicherten Buchungsnamen im vorhandenen Schema. Der alte Bestand einer bereits protokollierten Buchung ergibt sich aus dem gespeicherten Endbestand minus Änderung. Die wiederholbare Migration erhält Varianten, Bestände und vorhandene Buchungen. Das Volume bleibt beim Austausch der Container erhalten. `docker compose down -v` löscht es.

```bash
git pull --ff-only
docker compose up -d --build --wait
docker compose ps -a
```

SQL-Server-Patches separat sichern und testen. Mit `docker compose pull db` einen neuen Stand des konfigurierten Tags holen. Für reproduzierbare Updates im Betrieb einen geprüften SQL-Server-Image-Digest hinterlegen.

Für eine native Vollsicherung SQL Server den Dump schreiben lassen, prüfen und aus dem Container kopieren. Die Zugangsdaten werden aus der lokalen Containerkonfiguration verwendet.

```bash
umask 077
mkdir -p backups
backup="filament-$(date -u +%Y%m%dT%H%M%SZ).bak"
docker compose exec -T db sh -c '
  path="/var/opt/mssql/data/$1"
  quote=$(printf "\047")
  export SQLCMDPASSWORD="$MSSQL_SA_PASSWORD"
  /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -Q "
    BACKUP DATABASE [Filamentverwaltung] TO DISK = N${quote}${path}${quote} WITH COPY_ONLY, CHECKSUM;
    RESTORE VERIFYONLY FROM DISK = N${quote}${path}${quote} WITH CHECKSUM;"
' sh "$backup" &&
docker compose exec -T db cat "/var/opt/mssql/data/$backup" > "backups/$backup" &&
chmod 600 "backups/$backup" &&
docker compose exec -T db rm -- "/var/opt/mssql/data/$backup"
```

Sicherungen verschlüsselt außerhalb des Hosts aufbewahren und Wiederherstellungen regelmäßig an einer separaten SQL-Instanz testen. Nach einem Restore den Datenbankbenutzer bei Bedarf mit `ALTER USER filament_app WITH LOGIN = filament_app` auf den Server-Login abbilden. Die lokale `.env` separat geschützt sichern. Passwortänderungen auf einem bestehenden Volume erfordern die entsprechende SQL-Login-Änderung und Aktualisierung der lokalen Konfiguration. [Microsoft SQL Server-Backup und Wiederherstellung](https://learn.microsoft.com/sql/relational-databases/backup-restore/back-up-and-restore-of-sql-server-databases)

Zum Wiederherstellen eines Teamdesigns dieselbe SQL-Sicherung und das dazugehörige Bilder-Volume verwenden. Das Volume parallel zur SQL-Sicherung bei ruhender App sichern. `docker compose down -v` entfernt sowohl SQL- als auch Bilder-Volume.

## HTTPS im Intranet und SQL-Server-Edition

Für den Intranetbetrieb einen Reverse Proxy auf demselben Host mit internem DNS-Namen und einem von den Clients als vertrauenswürdig eingestuften TLS-Zertifikat konfigurieren. Der Proxy leitet HTTPS-Anfragen an `http://127.0.0.1:8080` weiter. `COOKIE_SECURE=true` in `.env` setzen, den App-Container mit Compose aktualisieren und den Zugriff über die HTTPS-Adresse prüfen. Die SQL-Verbindung im Teststack verschlüsselt den Verkehr mit dem Containerzertifikat. Für einen produktiven Datenbankdienst ein vertrauenswürdiges Zertifikat vorsehen und die Zertifikatsprüfung im ODBC-Verbindungsstring aktivieren.

SQL Server Developer ist für Entwicklung und Test lizenziert. Für den produktiven Einsatz kann Express bei ausreichenden Ressourcen- und Datenbankgrößenlimits passen. Bei höheren Anforderungen Standard oder Enterprise anhand der benötigten Funktionen und Lizenzierung wählen. Die Edition vor einer Produktionsmigration festlegen, eine Wiederherstellung mit der gewählten Edition testen und die App-Berechtigungen prüfen. [Microsoft SQL Server 2025 Editionen](https://learn.microsoft.com/sql/sql-server/editions-and-components-of-sql-server-2025) · [Microsoft Lizenzierungsleitfaden](https://www.microsoft.com/licensing/guidance/SQL)

## HTTP-Abnahmetest

Den Test gegen einen separaten Compose-Projektnamen, ein leeres SQL-Volume und einen eigenen Port ausführen. `tests/http_smoke.py` erzeugt zufällige Testvarianten und prüft die HTTP-Oberfläche sowie deren SQL-Server-Anbindung. Mit `--after-recreate` prüft dasselbe Skript die zuvor geschriebenen Daten nach einem `docker compose up -d --no-deps --force-recreate --wait app`. Für den physischen Scanner den Ablauf beim Anlegen und Suchen mit einem Gerät im Tastaturmodus prüfen.

`python3 tests/inventory_extensions.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` prüft Historie, Lagerort, CSV, Etikett, Archiv und Wiederherstellung im getrennten Teststack. Für die praktische Etikettenprüfung ein Etikett drucken und den Code im Barcode-Suchfeld mit dem Scanner einlesen.

`python3 tests/employee_profiles.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` prüft die Profilauswahl und Buchungszuordnung in einem frischen Teststack. Danach prüft `python3 tests/navigation_browser.py http://127.0.0.1:18080 /pfad/zum/test-team-passwort` Maus, Tastatur und mobile Breite mit Playwright und Chromium. Der Browsertest verwendet das zuvor angelegte Profil Lena.
