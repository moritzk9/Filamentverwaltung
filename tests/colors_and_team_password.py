"""Abnahme mit einem separaten Compose-Projekt und Testpasswörtern aus Dateien."""

import argparse
from html import escape
import json
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from http_smoke import TEAM_USERNAME, Client


SETTINGS = "/einstellungen"
CHANGE_PASSWORD = SETTINGS + "/team-passwort"
BOOKING_NOTE = "Buchung vor der Passwortmigration"


def sign_in(base, password):
    client = Client(base)
    client.login(password)
    client.select_test_profile()
    return client


def create_variant(client, color, *, material="PLA"):
    fields = {
        "material": material, "manufacturer": "Farbtest", "color": color,
        "diameter": "1,75", "mass_grams": "1250", "barcode": uuid4().hex, "stock": "3", "target": "8",
    }
    _, headers = client.request("/varianten/neu", 303, {
        **fields, "csrf": client.csrf("/varianten/neu"),
    })
    return {"detail": headers["Location"], "fields": fields}


def seed(client):
    existing = create_variant(client, "Blau")
    detail = existing["detail"]
    client.request(detail + "/buchen", 303, {
        "kind": "receipt", "amount": "2", "note": BOOKING_NOTE, "csrf": client.csrf(detail),
    })
    return existing


def check_preserved(client, existing):
    page = client.quantities(existing["detail"], 5, 8, 3)
    assert BOOKING_NOTE in page
    assert existing["fields"]["barcode"] in page


def views(variant):
    query = "?" + urlencode({"barcode": variant["fields"]["barcode"]})
    return ("/" + query, "/bestellbedarf" + query, variant["detail"])


def check_color(client, variant, swatch):
    for path in views(variant):
        page, _ = client.request(path)
        assert variant["fields"]["color"].strip() in page
        if path != variant["detail"]:
            material = escape(variant["fields"]["material"])
            assert f'href="{variant["detail"]}">{material}</a>' in page
        if swatch:
            assert f"color-swatch--{swatch}" in page, path
        else:
            assert 'class="color-swatch ' not in page, path


def check_colors(client, existing):
    check_preserved(client, existing)
    check_color(client, existing, "blue")
    variant = create_variant(client, " blau ")
    check_color(client, variant, "blue")
    edit = variant["detail"] + "/bearbeiten"
    variant["fields"]["color"] = "Rot"
    client.request(edit, 303, {**variant["fields"], "csrf": client.csrf(edit)})
    check_color(client, variant, "red")
    white = create_variant(client, "Weiß", material="PLA+")
    black = create_variant(client, "Schwarz", material="ABS")
    check_color(client, white, "white")
    check_color(client, black, "black")
    check_color(client, create_variant(client, "Nebelschimmer", material="ABS · Sondername"), None)
    print("OK: bestehende und neue Varianten, Farbwechsel und unbekannter Farbname in allen drei Ansichten")
    return white, black


def check_old_password(base, old):
    client = Client(base)
    client.request("/anmelden", 401, {
        "username": TEAM_USERNAME, "password": old, "csrf": client.csrf("/anmelden"),
    })
    _, headers = client.request("/profil", 303)
    assert headers["Location"] == "/anmelden"


def rotate(client, base, old, new):
    other = sign_in(base, old)
    page, _ = client.request(SETTINGS)
    for label in ("Team-Passwort ändern", "Aktuelles Passwort", "Neues Passwort wiederholen"):
        assert label in page
    form = {
        "current_password": old, "new_password": new, "confirm_password": new,
        "csrf": client.csrf(SETTINGS),
    }
    client.request(CHANGE_PASSWORD, 400, dict(form, csrf=""))
    for field, value, message in (
        ("current_password", uuid4().hex, "Das aktuelle Passwort ist falsch."),
        ("confirm_password", uuid4().hex, "Die neuen Passwörter stimmen nicht überein."),
    ):
        page, _ = client.request(CHANGE_PASSWORD, 422, {**form, field: value})
        assert message in page
        assert all(secret not in page for secret in (old, new, value))
    page, _ = client.request(CHANGE_PASSWORD, 422, dict(form, new_password=old, confirm_password=old))
    assert "Das neue Passwort muss sich vom aktuellen unterscheiden." in page
    sign_in(base, old)
    _, headers = client.request(CHANGE_PASSWORD, 303, form)
    assert headers["Location"].split("#")[0] == "/anmelden"
    for session in (client, other):
        _, headers = session.request("/", 303)
        assert headers["Location"] == "/anmelden"
    check_old_password(base, old)
    Client(base).login(new)
    print("OK: Formularschutz, Validierung, Widerruf beider Sitzungen und Profilauswahl mit neuem Passwort")


def check_browser(base, password, white, black, executable):
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=executable)
        for mode in ("light", "dark"):
            for width in (1200, 390):
                page = browser.new_page(color_scheme=mode, viewport={"width": width, "height": 850})
                page.goto(base + "/anmelden")
                page.get_by_label("Benutzername").fill(TEAM_USERNAME)
                page.get_by_label("Passwort", exact=True).fill(password)
                page.get_by_role("button", name="Anmelden").click()
                page.get_by_label("Profil", exact=True).select_option(index=1)
                page.get_by_role("button", name="Profil auswählen").click()
                for variant, name, color in ((white, "white", "255"), (black, "black", "0")):
                    material = variant["fields"]["material"]
                    color_name = variant["fields"]["color"]
                    for path in views(variant)[:2]:
                        page.goto(base + path)
                        expect(page.locator("html")).to_have_attribute("data-theme", mode)
                        table = page.locator(".inventory-table")
                        expect(table.get_by_role("columnheader", name="Farbe", exact=True)).to_be_visible()
                        variant_link = page.get_by_role("link", name=material, exact=True)
                        row = table.get_by_role("row").filter(has=variant_link)
                        link = row.get_by_role("link", name=material, exact=True)
                        expect(link).to_have_attribute("href", variant["detail"])
                        cell = row.get_by_role("cell", name=color_name, exact=True)
                        expect(cell).to_have_count(1)
                        expect(cell).to_be_visible()
                        swatch = cell.locator(f".color-swatch--{name}:visible")
                        expect(swatch).to_have_count(1)
                        expect(swatch).to_have_css("background-color", f"rgb({color}, {color}, {color})")
                        assert swatch.evaluate("""el => {
                            const style = getComputedStyle(el);
                            const stripe = el.getBoundingClientRect();
                            const label = el.nextElementSibling.getBoundingClientRect();
                            return style.borderLeftStyle === 'solid' && parseFloat(style.borderLeftWidth) >= 1
                                && style.borderLeftColor !== style.backgroundColor
                                && stripe.width === 10 && stripe.height === 26
                                && Math.abs(label.left - stripe.right - 8) < 1
                                && Math.abs(stripe.top + stripe.height / 2 - label.top - label.height / 2) < 1;
                        }""")
                        assert table.evaluate("el => el.parentElement.scrollWidth <= el.parentElement.clientWidth")
                        link.click()
                        expect(page).to_have_url(base + variant["detail"])
                        expect(page.get_by_role("heading", level=1)).to_have_text(f"{material} · {color_name}")
                        expect(page.locator(f".detail-meta .color-swatch--{name}")).to_be_visible()
                page.close()
        browser.close()
    print("OK: Farbnamen, Balken und Detail-Links für ABS und PLA+ in beiden Ansichten und Anzeigemodi")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("seed", "exercise", "after-recreate", "browser"))
    parser.add_argument("base_url")
    parser.add_argument("old_password_file", type=Path)
    parser.add_argument("new_password_file", type=Path)
    parser.add_argument("state_file", type=Path)
    parser.add_argument("--chromium-executable", type=Path)
    args = parser.parse_args()

    old = args.old_password_file.read_text().rstrip("\n")
    new = args.new_password_file.read_text().rstrip("\n")
    assert old and new and old != new
    if args.phase == "seed":
        args.state_file.write_text(json.dumps({"existing": seed(sign_in(args.base_url, old))}))
        return
    state = json.loads(args.state_file.read_text())
    if args.phase == "exercise":
        client = sign_in(args.base_url, old)
        state["white"], state["black"] = check_colors(client, state["existing"])
        rotate(client, args.base_url, old, new)
        args.state_file.write_text(json.dumps(state))
    elif args.phase == "after-recreate":
        check_old_password(args.base_url, old)
        check_preserved(sign_in(args.base_url, new), state["existing"])
        print("OK: Passwortwechsel, Variante, Bestand und Buchung nach App-Neuerstellung erhalten")
    else:
        check_browser(args.base_url, new, state["white"], state["black"], args.chromium_executable)


if __name__ == "__main__":
    main()
