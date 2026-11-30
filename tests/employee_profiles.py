"""HTTP-Abnahme für Mitarbeitendenprofile mit separaten MSSQL-Testdaten."""

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
from uuid import uuid4

from http_smoke import Client
from inventory_extensions import history


def options(page):
    select = re.search(r'<select[^>]+name="employee_id" required[^>]*>(.*?)</select>', page, re.DOTALL)[1]
    assert '<option value="" disabled selected>' in select
    return dict(re.findall(r'<option value="(\d+)">(.*?)</option>', select))


def assert_movement(row, kind, change, previous, balance, name, since):
    assert re.search(
        fr"{kind}</td>\s*<td>{change}</td>\s*<td>{previous}</td>\s*<td>{balance}</td>\s*<td>{name}</td>",
        row,
    )
    timestamp = datetime.fromisoformat(re.search(r'<time datetime="([^"]+)"', row)[1])
    assert since - timedelta(seconds=1) <= timestamp <= datetime.now(timezone.utc) + timedelta(seconds=1)


def exercise(client, password):
    page, _ = client.request("/profil")
    assert "Wer arbeitet gerade?" in page and "Erstes Profil anlegen" in page
    client.request("/", 303)
    _, headers = client.request("/profil", 303, {
        "csrf": client.csrf("/profil"), "action": "create", "display_name": "Moritz",
    })
    assert headers["Location"] == "/profil"
    page, _ = client.request("/profil")
    first = next(employee_id for employee_id, name in options(page).items() if name == "Moritz")
    client.select_employee(first)
    assert "Aktives Profil: Moritz" in client.request("/")[0]
    second = client.create_employee("Lena")

    stale_session = Client(client.base)
    stale_session.login(password)
    stale_session.select_employee(first)
    stale_token = stale_session.csrf("/")
    unselected_session = Client(client.base)
    unselected_session.login(password)
    unselected_token = unselected_session.csrf("/profil")

    token = client.csrf("/varianten/neu")
    detail = client.request("/varianten/neu", 303, {
        "csrf": token, "material": "PLA", "manufacturer": uuid4().hex,
        "color": "Grün", "diameter": "1,75", "stock": "0", "target": "8",
    })[1]["Location"]
    fulfilled = client.request("/varianten/neu", 303, {
        "csrf": token, "material": "ABS", "manufacturer": uuid4().hex,
        "color": "Rot", "diameter": "1,75", "stock": "1", "target": "1",
    })[1]["Location"]

    def book(kind, amount, note="", expected=303, **fields):
        return client.request(detail + "/buchen", expected, {
            "csrf": token, "kind": kind, "amount": amount, "note": note, **fields,
        })[0]

    since = datetime.now(timezone.utc)
    assert 'name="employee_id"' not in client.request(detail)[0]
    book("receipt", "2", "Lieferung", mass_grams="1250")
    assert options(client.request("/profil")[0]) == {first: "Moritz", second: "Lena"}
    client.select_employee(second)
    assert "Aktives Profil: Lena" in client.request(detail)[0]
    book("usage", "1", "Werkstatt")
    before = history(client.quantities(detail, 1, 8, 7))
    assert len(before) == 2
    assert_movement(before[0], "Verbrauch", "-1", 2, 1, "Lena", since)
    assert "Werkstatt" in before[0]
    assert_movement(before[1], "Wareneingang", r"\+2 Rollen · 1\.250 g je Rolle", 0, 2, "Moritz", since)
    assert "Lieferung" in before[1]

    orders = client.request("/bestellbedarf")[0]
    assert detail in orders and fulfilled not in orders
    assert "CSV exportieren" in orders
    assert "übersteigt" in book("usage", "2", expected=422)
    _, headers = unselected_session.request(detail + "/buchen", 303, {
        "csrf": unselected_token, "kind": "receipt", "amount": "4", "mass_grams": "1250",
    })
    assert headers["Location"] == "/profil"
    assert history(client.quantities(detail, 1, 8, 7)) == before

    client.request(f"/mitarbeitende/{first}/umbenennen", 303, {
        "csrf": token, "display_name": "Moritz Neu",
    })
    assert "Aktives Profil: Moritz Neu" in stale_session.request(detail)[0]
    assert history(client.quantities(detail, 1, 8, 7)) == before
    delete_path = f"/mitarbeitende/{first}/loeschen"
    page, _ = client.request(delete_path)
    assert "Moritz Neu" in page
    confirm = re.search(r'name="confirmation" value="([^"]+)"', page)[1]
    client.request(delete_path, 303, {"csrf": token, "confirmation": confirm})
    assert options(client.request("/profil")[0]) == {second: "Lena"}

    _, headers = stale_session.request(detail + "/buchen", 303, {
        "csrf": stale_token, "kind": "receipt", "amount": "4", "mass_grams": "1250",
    })
    assert headers["Location"] == "/profil"
    page, _ = stale_session.request("/profil")
    assert "Buchung anschließend erneut ein" in page and options(page) == {second: "Lena"}
    stale_session.select_employee(second)
    assert history(stale_session.quantities(detail, 1, 8, 7)) == before

    book("adjustment", "3")
    rows = history(client.quantities(detail, 3, 8, 5))
    assert_movement(rows[0], "Inventurkorrektur", r"\+2", 1, 3, "Lena", since)
    assert rows[1:] == before
    client.request("/abmelden", 303, {"csrf": token})
    client.login(password)
    _, headers = client.request("/", 303)
    assert headers["Location"] == "/profil"
    assert "Aktives Profil: Lena" not in client.request("/profil")[0]
    print("OK: erstes Profil, Team-Login und Wechsel ohne erneute Anmeldung")
    print("OK: Wareneingang Moritz, Verbrauch Lena und Inventur mit Namen, Zeiten und Mengen")
    print("OK: Umbenennen, Löschen, getrennte Sitzung, erneute Eingabe und Logout")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    password = args.password_file.read_text().strip()
    anonymous = Client(args.base_url)
    anonymous.request("/mitarbeitende", 303)
    csrf = anonymous.csrf("/anmelden")
    anonymous.request("/anmelden", 401, {"csrf": csrf, "username": "Moritz", "password": password})
    client = Client(args.base_url)
    client.login(password)
    exercise(client, password)
