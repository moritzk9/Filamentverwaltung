"""HTTP-Abnahmetest für einen separaten Compose-Stack mit leerer Datenbank."""

import argparse
from http.cookiejar import CookieJar
from html import unescape
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, build_opener
from uuid import uuid4


TEAM_USERNAME = os.environ.get("TEST_TEAM_USERNAME", "3duser")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()), NoRedirect())

    def request(self, path, expected=200, data=None):
        encoded = urlencode(data).encode() if data is not None else None
        try:
            response = self.opener.open(self.base + path, encoded, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            body = response.read().decode()
            assert response.code == expected, (path, response.code, expected)
            return body, response.headers

    def csrf(self, path):
        page, _ = self.request(path)
        return re.search(r'name="csrf" value="([^"]+)"', page).group(1)

    def login(self, password, destination="/profil"):
        token = self.csrf("/anmelden")
        self.request("/anmelden", 401, {"username": TEAM_USERNAME, "password": "", "csrf": token})
        _, headers = self.request("/anmelden", 303, {"username": TEAM_USERNAME, "password": password, "csrf": token})
        assert headers["Location"] == destination

    def select_employee(self, employee_id):
        csrf = self.csrf("/profil")
        _, headers = self.request("/profil", 303, {"csrf": csrf, "employee_id": employee_id})
        assert headers["Location"] == "/"

    def select_test_profile(self):
        page, _ = self.request("/profil")
        if "Erstes Profil anlegen" in page:
            self.request("/profil", 303, {
                "csrf": self.csrf("/profil"), "action": "create", "display_name": "Abnahme " + uuid4().hex,
            })
            page, _ = self.request("/profil")
        self.select_employee(re.search(r'<option value="(\d+)">', page)[1])

    def create_employee(self, name):
        csrf = self.csrf("/mitarbeitende")
        self.request("/mitarbeitende", 303, {"csrf": csrf, "display_name": name})
        page, _ = self.request("/mitarbeitende")
        matches = re.findall(r'id="display-name-(\d+)" name="display_name" value="([^"]*)"', page)
        return next(employee_id for employee_id, display_name in matches if unescape(display_name) == name)

    def quantities(self, path, stock, target, order):
        page, _ = self.request(path)
        for key, value in (("stock", stock), ("target", target), ("order", order)):
            assert f'data-quantity="{key}">{value}<' in page, (key, value)
        return page


def exercise(client):
    token = client.csrf("/varianten/neu")
    barcode = "00" + uuid4().hex
    fields = {
        "csrf": token, "barcode": barcode, "material": "PLA",
        "manufacturer": "HTTP-" + uuid4().hex[:8], "color": "Blau",
        "diameter": "1,75", "stock": "3", "target": "8",
    }
    client.request("/varianten/neu", 400, dict(fields, csrf=""))
    missing, _ = client.request("/varianten/neu", 422, fields)
    assert "Gesamtmasse je Rolle inklusive Spule" in missing
    for value in ("0", "-10", "1,5", "1.5", "2147483648"):
        invalid, _ = client.request("/varianten/neu", 422, dict(fields, mass_grams=value))
        assert "positive ganze Grammzahl" in invalid
    search_path = "/?" + urlencode({"barcode": barcode})
    assert "Keine passenden Varianten gefunden." in client.request(search_path)[0]
    fields["mass_grams"] = "1.250"
    _, headers = client.request("/varianten/neu", 303, fields)
    detail = headers["Location"]
    page = client.quantities(detail, 3, 8, 5)
    assert "Gesamtmasse je Rolle (g)</dt><dd>1.250 g</dd>" in page
    assert 'name="mass_grams"' not in page
    search = client.quantities(search_path, 3, 8, 5)
    assert f"<code>{barcode}</code>" in search
    stripped, _ = client.request("/?" + urlencode({"q": barcode[2:]}))
    assert f"<code>{barcode}</code>" in stripped

    duplicate, _ = client.request("/varianten/neu", 409, fields)
    assert "bereits einer Variante zugeordnet" in duplicate
    second_fields = dict(fields, barcode=barcode + "0", stock="", target="")
    _, headers = client.request("/varianten/neu", 303, second_fields)
    second_detail = headers["Location"]
    client.quantities(second_detail, 0, "—", "—")
    client.request("/varianten/neu", 422, dict(second_fields, stock="1.5"))

    edit = detail + "/bearbeiten"
    edit_page, _ = client.request(edit)
    assert re.search(r'name="mass_grams"[^>]*value="1250"', edit_page)
    client.request(edit, 409, dict(fields, barcode=second_fields["barcode"]))
    client.request(edit, 303, dict(fields, color="Dunkelblau"))
    assert "Dunkelblau" in client.quantities(detail, 3, 8, 5)

    def book(kind, amount, status=303):
        return client.request(detail + "/buchen", status, {
            "csrf": token, "kind": kind, "amount": str(amount),
        })[0]

    book("receipt", 3)
    page = client.quantities(detail, 6, 8, 2)
    assert re.search(r"Wareneingang</td>\s*<td>\+3</td>", page)
    assert "Gesamtmasse je Rolle (g)</dt><dd>1.250 g</dd>" in page
    assert "übersteigt den verfügbaren Bestand" in book("usage", 7, 422)
    client.quantities(detail, 6, 8, 2)
    book("usage", 1)
    page = client.quantities(detail, 5, 8, 3)
    assert re.search(r"Verbrauch</td>\s*<td>-1</td>", page)
    book("adjustment", 9)
    client.request(edit, 422, dict(fields, color="Dunkelblau", mass_grams="0"))
    assert "1.250 g</dd>" in client.quantities(detail, 9, 8, 0)
    client.request(edit, 303, dict(fields, color="Dunkelblau", mass_grams="1300"))
    assert "1.300 g</dd>" in client.quantities(detail, 9, 8, 0)
    print("OK: Anlage, Bearbeitung, Barcode-Treffer mit führenden Nullen, Eindeutigkeit")
    print("OK: Pflichtmasse 1.250 g an der Variante, ungültige Masse abgewiesen, Masse bearbeitbar, Buchung ohne Grammwert")
    print("OK: Ist 0 und Soll offen, Bedarf 5 → 3, Überentnahme abgewiesen, Verbrauch und Inventur")
    return detail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("state_file", type=Path)
    parser.add_argument("--after-recreate", action="store_true")
    args = parser.parse_args()
    client = Client(args.base_url)
    client.request("/gesund")
    _, headers = client.request("/", 303)
    assert headers["Location"] == "/anmelden"
    client.request("/varianten/neu", 303, {"barcode": "00"})
    client.login(args.password_file.read_text().strip())
    client.select_test_profile()
    print("OK: Login, ungültiges Passwort und gesperrte Zugriffe ohne Login")

    if args.after_recreate:
        detail = args.state_file.read_text().strip()
        page = client.quantities(detail, 9, 8, 0)
        assert "Dunkelblau" in page and "+4" in page and "1.300 g</dd>" in page
        print("OK: Variante, Bestände und Buchungsverlauf nach Neuerstellung erhalten")
    else:
        args.state_file.write_text(exercise(client) + "\n")
    client.request("/abmelden", 303, {"csrf": client.csrf("/")})
    client.request("/", 303)


if __name__ == "__main__":
    main()
