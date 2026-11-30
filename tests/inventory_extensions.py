"""HTTP-Abnahme der Bestandserweiterungen im getrennten Compose-Stack."""

import argparse
import csv
from io import StringIO
from pathlib import Path
import re
from urllib.parse import urlencode
from uuid import uuid4
from xml.etree import ElementTree

from http_smoke import Client


def history(page):
    return re.findall(r'<tr class="movement">(.*?)</tr>', page, re.DOTALL)


def csv_rows(client, barcode=None):
    path = "/bestellbedarf.csv"
    if barcode:
        path += "?" + urlencode({"barcode": barcode})
    text, headers = client.request(path)
    assert text.startswith("\ufeff") and headers.get_content_type() == "text/csv"
    assert 'filename="bestellbedarf.csv"' in headers["Content-Disposition"]
    rows = list(csv.reader(StringIO(text[1:]), delimiter=";"))
    assert rows.pop(0) == [
        "Materialtyp", "Hersteller", "Farbe", "Barcode", "Lagerort",
        "Istbestand", "Sollbestand", "Bestellmenge",
    ]
    return rows


def exercise(client):
    token = client.csrf("/varianten/neu")
    marker = uuid4().hex
    existing_barcode = "00" + marker
    fields = {
        "csrf": token, "material": "PLA Plus", "manufacturer": '=1+2;"Werk"',
        "color": "Blau", "diameter": "1,75", "stock": "6", "target": "8",
        "location": "Schrank 2, Fach B",
    }

    def create(**updates):
        return client.request("/varianten/neu", 303, fields | updates)[1]["Location"]

    variant = create()
    other = create(barcode=existing_barcode, material="ABS", stock="0", target="0")
    disposable = create(stock="0", target="")
    client.request("/varianten/neu", 409, fields | {"barcode": existing_barcode})
    assert "Schrank 2, Fach B" in client.request("/")[0]
    assert "Schrank 2, Fach B" in client.quantities(variant, 6, 8, 2)

    def book(kind, amount, note="", status=303, **fields):
        return client.request(variant + "/buchen", status, {
            "csrf": token, "kind": kind, "amount": amount, "note": note, **fields,
        })[0]

    book("usage", "2", "Geprüfter Verbrauch")
    rows = history(client.quantities(variant, 4, 8, 4))
    assert len(rows) == 2
    assert re.search(r"\d{2}\.\d{2}\.\d{4}, \d{2}:\d{2}:\d{2}", rows[0])
    assert re.search(r"Verbrauch</td>\s*<td>-2</td>\s*<td>6</td>\s*<td>4</td>", rows[0])
    assert "Geprüfter Verbrauch" in rows[0] and "Anfangsbestand" in rows[1]
    book("usage", "5", "Abgewiesene Buchung", 422)
    assert history(client.quantities(variant, 4, 8, 4)) == rows
    book("receipt", "2", "Wareneingang geprüft", mass_grams="1.250")
    assert "Wareneingang" in history(client.quantities(variant, 6, 8, 2))[0]
    book("adjustment", "4")
    baseline_history = history(client.quantities(variant, 4, 8, 4))
    assert "Inventurkorrektur" in baseline_history[0]
    assert "Variante löschen" not in client.request(variant)[0]
    client.request(variant + "/loeschen", 409)

    label_path = client.request(variant + "/barcode", 303, {"csrf": token})[1]["Location"]
    label, _ = client.request(label_path)
    barcode = re.search(r"<code>(FV[0-9A-F]{12})</code>", label)[1]
    assert "PLA Plus" in label and "Blau" in label and "Code-128-Barcode" in label
    image, headers = client.request(label_path + ".svg")
    svg = ElementTree.fromstring(image)
    assert headers.get_content_type() == "image/svg+xml"
    assert len(svg.findall(".//{http://www.w3.org/2000/svg}rect")) > 10
    client.request(variant + "/barcode", 303, {"csrf": token})
    assert barcode in client.request(label_path)[0]
    client.request(other + "/barcode", 303, {"csrf": token})
    assert f"<code>{existing_barcode}</code>" in client.request(other + "/etikett")[0]
    client.request(other + "/etikett.svg")
    assert variant in client.request("/?" + urlencode({"barcode": barcode}))[0]

    client.request(variant + "/bearbeiten", 303, fields | {
        "barcode": barcode, "location": '+1; "Fach B"',
    })
    assert "Fach B" in client.request(variant)[0]
    order_page, _ = client.request("/bestellbedarf?" + urlencode({"barcode": barcode}))
    assert "CSV exportieren" in order_page and "bestellbedarf.csv?barcode=" + barcode in order_page
    assert csv_rows(client, barcode) == [[
        "PLA Plus", '\t=1+2;"Werk"', "Blau", barcode, '\t+1; "Fach B"', "4", "8", "4",
    ]]
    assert csv_rows(client, existing_barcode) == []
    assert {barcode, existing_barcode} & {row[3] for row in csv_rows(client)} == {barcode}

    client.request(variant + "/archivieren", 303, {"csrf": token})
    assert variant not in client.request("/")[0]
    assert variant not in client.request("/bestellbedarf")[0]
    assert variant in client.request("/archiv")[0]
    archived_search, _ = client.request("/?" + urlencode({"barcode": barcode}))
    assert "archivierten Variante" in archived_search and variant in archived_search
    assert csv_rows(client, barcode) == []
    assert barcode not in {row[3] for row in csv_rows(client)}
    block = client.quantities(variant, 4, 8, 4)
    assert "Diese Variante ist archiviert" in block and barcode in block
    assert history(block) == baseline_history
    book("usage", "1", status=409)
    client.request(variant + "/wiederherstellen", 303, {"csrf": token})
    assert variant not in client.request("/archiv")[0]
    assert variant in client.request("/bestellbedarf")[0]
    assert history(client.quantities(variant, 4, 8, 4)) == baseline_history
    assert csv_rows(client, barcode)[0][-3:] == ["4", "8", "4"]

    confirm, _ = client.request(disposable + "/loeschen")
    confirmation = re.search(r'name="confirmation" value="([^"]+)"', confirm)[1]
    client.request(disposable + "/loeschen", 303, {"csrf": token, "confirmation": confirmation})
    client.request(disposable, 404)
    client.quantities(other, 0, 0, 0)
    print("OK: 6 auf 4 mit Notiz, Zeitstempel und Historie; kein Eintrag für Überentnahme")
    print("OK: Lagerort, Bestellbedarf-CSV, Filter, BOM, Semikolon und Formelschutz")
    print("OK: Code-128-SVG, vorhandener Barcode, erzeugter Code und Suche")
    print("OK: Archiv, Barcode-Status, Wiederherstellung und Löschschutz für Historie")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    anonymous = Client(args.base_url)
    anonymous.request("/archiv", 303)
    anonymous.request("/bestellbedarf.csv", 303)
    client = Client(args.base_url)
    client.login(args.password_file.read_text().strip())
    client.select_test_profile()
    exercise(client)
