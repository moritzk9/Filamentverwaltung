"""HTTP-Abnahme für Variantenänderungen in einem getrennten MSSQL-Teststack."""

import argparse
from pathlib import Path
import re
from urllib.parse import urlencode
from uuid import uuid4

from http_smoke import Client


def input_value(page, name):
    return re.search(fr'name="{name}" value="([^"]+)"', page).group(1)


def group_links(page):
    sections = re.findall(
        r'<section class="material-group".*?>\s*<h2[^>]*>(.*?)</h2>(.*?)</section>',
        page, re.DOTALL,
    )
    assert len({material for material, _ in sections}) == len(sections)
    return {
        material.split(" <span", 1)[0]: re.findall(r'class="variant" href="([^"]+)"', section)
        for material, section in sections
    }


def exercise(client):
    token = client.csrf("/varianten/neu")
    batch = uuid4().hex
    barcode = "00" + batch
    fields = {
        "csrf": token, "material": "PLA Plus", "manufacturer": batch,
        "color": "Blau", "diameter": "1,75", "mass_grams": "1250", "stock": "3", "target": "8",
    }

    def create(**changes):
        data = dict(fields, **changes)
        _, headers = client.request("/varianten/neu", 303, data)
        return headers["Location"]

    missing_one = create()
    missing_two = create(barcode="", color="Rot", stock="0", target="0")
    removable = create(barcode=barcode, color="Grün")
    abs_variant = create(material="ABS", barcode=barcode + "1", color="Schwarz")
    positions = group_links(client.request("/")[0])
    assert list(positions) == sorted(positions, key=lambda material: (material.casefold(), material))
    assert set(positions["PLA Plus"]) == {missing_one, missing_two, removable}
    assert abs_variant in positions["ABS"]
    client.quantities(missing_one, 3, 8, 5)

    def order_links(path):
        return re.findall(r'class="variant" href="([^"]+)"', client.request(path)[0])

    positions = order_links("/bestellbedarf")
    assert {missing_one, removable, abs_variant} <= set(positions)
    assert missing_two not in positions
    search = "/bestellbedarf?" + urlencode({"barcode": barcode})
    assert order_links(search) == [removable]
    assert order_links("/bestellbedarf?" + urlencode({"barcode": barcode[2:]})) == []

    client.request("/varianten/neu", 409, dict(fields, barcode=barcode))
    client.request(removable + "/bearbeiten", 303, dict(fields, barcode="", color="Grün"))
    assert order_links(search) == []
    edit, _ = client.request(removable + "/bearbeiten")
    assert re.search(r'name="barcode"[^>]*value=""', edit)
    client.request(abs_variant + "/bearbeiten", 303, dict(fields, material="ABS", barcode=barcode))
    assert order_links(search) == [abs_variant]

    delete_url = missing_two + "/loeschen"
    anonymous = Client(client.base)
    anonymous.request(delete_url, 303)
    anonymous.request(delete_url, 303, {})
    client.request(delete_url, 400, {"csrf": token})
    confirmation, _ = client.request(delete_url)
    assert "PLA Plus · Rot" in confirmation and "0 Rollen" in confirmation
    form = {"csrf": token, "confirmation": input_value(confirmation, "confirmation")}
    client.request(delete_url, 400, dict(form, csrf=""))
    client.request(missing_one + "/loeschen", 400, form)
    client.request(missing_one + "/loeschen", 409)
    client.request(missing_two)
    client.request(missing_two + "/bearbeiten", 303, dict(fields, color="Dunkelrot", target="0"))
    refreshed, _ = client.request(delete_url, 409, form)
    assert "PLA Plus · Dunkelrot" in refreshed
    client.quantities(missing_two, 0, 0, 0)

    other_details = {path: client.request(path)[0] for path in (missing_one, removable, abs_variant)}
    client.request(delete_url, 303, dict(form, confirmation=input_value(refreshed, "confirmation")))
    client.request(missing_two, 404)
    client.request("/")
    for path, before in other_details.items():
        assert client.request(path)[0] == before, path
    positions = group_links(client.request("/")[0])
    assert set(positions["PLA Plus"]) == {missing_one, removable}
    assert abs_variant in positions["ABS"]
    print("OK: mehrere leere Barcodes, Barcode entfernen und neu vergeben, doppelte Barcodes abgewiesen")
    print("OK: ABS und PLA Plus gruppiert, einzelne Varianten, Barcode-Suche und Bestellbedarf")
    print("OK: Anmeldung, CSRF, Bestätigung mit aktuellem Bestand, nur gewählte Variante gelöscht")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    client = Client(args.base_url)
    client.login(args.password_file.read_text().strip())
    client.select_test_profile()
    exercise(client)
