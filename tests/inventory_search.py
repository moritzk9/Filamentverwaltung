"""HTTP-Abnahme der Bestandsuche mit separaten MSSQL-Testdaten."""

import argparse
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from http_smoke import Client
from variant_changes import group_links


def exercise(client):
    token = client.csrf("/varianten/neu")
    suffix = uuid4().hex
    fields = {
        "csrf": token, "material": "ABS", "manufacturer": "Nordwerk " + suffix,
        "color": "Graublau", "diameter": "1,75", "mass_grams": "1250", "stock": "0",
    }

    def create(**changes):
        return client.request("/varianten/neu", 303, fields | changes)[1]["Location"]

    barcode = "001" + suffix
    first = create(barcode=barcode)
    second = create(color="Sonnengelb", manufacturer="Südspule", barcode=barcode + "1")
    third = create(color="Tiefschwarz", manufacturer="Rollenfabrik")
    pla = create(material="PLA", color="Pastellgrün", manufacturer="Druckwerk")

    def search(term):
        page, _ = client.request("/?" + urlencode({"q": term}))
        return page, group_links(page)

    full = group_links(client.request("/")[0])
    assert {first, second, third} <= set(full["ABS"])
    assert pla in full["PLA"]

    _, abs_groups = search("aBs")
    assert set(abs_groups) == {"ABS"}
    assert set(abs_groups["ABS"]) == set(full["ABS"])
    assert search("ORdwER")[1] == {"ABS": [first]}
    assert search("auBLa")[1] == {"ABS": [first]}
    assert search("abs · grau")[1] == {"ABS": [first]}
    assert search("abs sonnen")[1] == {"ABS": [second]}
    assert search("tellGr")[1] == {"PLA": [pla]}

    exact_page, exact_groups = search(barcode)
    assert exact_groups == {"ABS": [first]}
    assert f"<code>{barcode}</code>" in exact_page
    assert search(suffix[5:20].upper())[1] == {"ABS": [first, second]}
    for term in ("009999" + suffix, "unbekannt-" + suffix, "%_[]"):
        page, groups = search(term)
        assert "Keine passenden Varianten gefunden." in page
        assert not groups and 'action="/varianten/neu"' not in page
    assert search("")[1] == full
    assert search("   ")[1] == full
    print("OK: mehrere ABS-Varianten gruppiert, PLA getrennt, Teiltreffer in Name, Hersteller, Farbe und Barcode")
    print("OK: exakter Barcode mit führenden Nullen hat Vorrang; unbekannte Suche bleibt ohne Anlage auf der Startseite")
    print("OK: leere Suche zeigt den vollständigen aktiven Bestand")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    client = Client(args.base_url)
    client.login(args.password_file.read_text().strip())
    client.select_test_profile()
    exercise(client)
