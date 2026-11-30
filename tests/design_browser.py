"""Desktop- und Mobilabnahme in Chromium mit isolierten MSSQL-Testdaten."""

import argparse
import re
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from http_smoke import Client
from navigation_browser import reveal_navigation


def no_page_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), page.url


def accessible_controls(controls):
    for control in controls.all():
        if control.is_visible():
            assert control.bounding_box()["height"] >= 44


def readable_contrast(locator):
    ratio = locator.evaluate("""element => {
        const canvas = document.createElement("canvas");
        canvas.width = canvas.height = 1;
        const context = canvas.getContext("2d", {willReadFrequently: true});
        const luminance = color => {
            context.clearRect(0, 0, 1, 1);
            context.fillStyle = color;
            context.fillRect(0, 0, 1, 1);
            const values = Array.from(context.getImageData(0, 0, 1, 1).data.slice(0, 3), value => {
                const channel = value / 255;
                return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
            });
            return values[0] * 0.2126 + values[1] * 0.7152 + values[2] * 0.0722;
        };
        const foreground = luminance(getComputedStyle(element).color);
        let parent = element;
        let background = getComputedStyle(parent).backgroundColor;
        while (background === 'rgba(0, 0, 0, 0)') {
            parent = parent.parentElement;
            background = getComputedStyle(parent).backgroundColor;
        }
        const panel = luminance(background);
        return (Math.max(panel, foreground) + 0.05) / (Math.min(panel, foreground) + 0.05);
    }""")
    assert ratio >= 4.5, ratio


def check_error(page, control, error_id, message):
    field = page.locator(control)
    error = page.locator("#" + error_id)
    expect(field).to_have_attribute("aria-invalid", "true")
    assert error_id in field.get_attribute("aria-describedby").split()
    expect(error).to_contain_text(message)
    readable_contrast(error)
    no_page_overflow(page)


def exercise(page, base, password, barcode, profile, width, screenshots):
    page.goto(base)
    no_page_overflow(page)
    page.get_by_label("Benutzername").fill("team")
    page.get_by_label("Passwort").fill("ungueltig")
    page.get_by_role("button", name="Anmelden").click()
    check_error(page, "#login-password", "error-password", "ungültig")
    page.get_by_label("Passwort").fill(password)
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
    no_page_overflow(page)
    page.get_by_label("Profil", exact=True).select_option(label="Lena")
    page.get_by_role("button", name="Profil auswählen").click()
    nav = reveal_navigation(page)
    expect(page.get_by_role("button", name="Aktives Profil: Lena", exact=True)).to_be_visible()

    accessible_controls(nav.get_by_role("link"))
    accessible_controls(page.locator(".header-actions a, .header-actions button, .search-controls button"))
    readable_contrast(nav.locator('[aria-current="page"]'))
    readable_contrast(page.get_by_role("button", name="Suchen", exact=True))
    for _ in range(40):
        if nav.get_by_role("link", name="Bestellbedarf").evaluate('element => element.matches(":focus")'):
            break
        page.keyboard.press("Tab")
    else:
        raise AssertionError("Bestellbedarf per Tab nicht erreichbar")
    assert nav.get_by_role("link", name="Bestellbedarf").evaluate(
        """element => getComputedStyle(element).outlineStyle === "solid"
                   && parseFloat(getComputedStyle(element).outlineWidth) >= 2"""
    )

    page.locator("#profile-toggle").click()
    page.get_by_role("link", name="Profil wechseln").click()
    expect(page.get_by_label("Profil", exact=True)).to_have_value("")
    no_page_overflow(page)
    page.get_by_label("Profil", exact=True).select_option(label=profile)
    page.get_by_role("button", name="Profil auswählen").click()
    expect(page.get_by_role("button", name="Aktives Profil: " + profile, exact=True)).to_be_visible()

    search = page.get_by_label("Suche", exact=True)
    search.press_sequentially(barcode)
    search.press("Enter")
    expect(page.get_by_role("heading", name=re.compile(r"^ABS ·"))).to_be_visible()
    expect(page.get_by_text(barcode, exact=True)).to_have_count(1)
    no_page_overflow(page)
    if screenshots:
        page.screenshot(path=str(screenshots / f"bestand-{width}.png"), full_page=True)
    table = page.locator(".material-group .table-wrap")
    if width == 390:
        assert table.evaluate("element => element.scrollWidth <= element.clientWidth")
        expect(table.locator(".inventory-extra").first).to_be_hidden()
        no_page_overflow(page)

    table.get_by_role("row").filter(has_text="Designprobe").get_by_role("link", name="ABS", exact=True).click()
    no_page_overflow(page)
    if screenshots:
        page.screenshot(path=str(screenshots / f"detail-{width}.png"), full_page=True)
    stock = page.locator('[data-quantity="stock"]')
    previous = int(stock.inner_text())
    page.get_by_label("Buchungsart").select_option("usage")
    page.get_by_label("Menge in Rollen").fill("99")
    page.get_by_role("button", name="Buchen", exact=True).click()
    check_error(page, "#booking-amount", "error-amount", "übersteigt")
    expect(stock).to_have_text(str(previous))
    kind = page.get_by_label("Buchungsart")
    mass = page.get_by_label("Gesamtmasse je Rolle (g)")
    expect(mass).to_be_hidden()
    kind.select_option("adjustment")
    expect(mass).to_be_hidden()
    kind.select_option("receipt")
    expect(mass).to_be_visible()
    page.get_by_label("Menge in Rollen").fill("1")
    submit = page.get_by_role("button", name="Buchen", exact=True)
    submit.click()
    assert "Gesamtmasse je Rolle" in mass.evaluate("(input) => input.validationMessage")
    expect(stock).to_have_text(str(previous))
    mass.fill("0")
    assert "positive ganze Grammzahl" in mass.evaluate("(input) => input.validationMessage")
    mass.fill("1.250")
    assert mass.evaluate("(input) => input.checkValidity()")
    submit.click()
    expect(stock).to_have_text(str(previous + 1))
    expect(page.get_by_role("status")).to_have_text("Bestand gebucht.")
    readable_contrast(page.get_by_role("status"))

    reveal_navigation(page).get_by_role("link", name="Bestellbedarf").click()
    no_page_overflow(page)
    assert page.locator(".reorder-quantity").count() > 0
    readable_contrast(page.locator(".reorder-quantity").first)
    with page.expect_download() as result:
        page.get_by_role("link", name="CSV exportieren").click()
    content = result.value.path().read_bytes()
    assert content.startswith(b"\xef\xbb\xbf") and barcode.encode() in content

    reveal_navigation(page).get_by_role("link", name="Mitarbeitende").click()
    no_page_overflow(page)
    page.locator("#new-display-name").fill("   ")
    page.get_by_role("button", name="Profil anlegen", exact=True).click()
    check_error(page, "#new-display-name", "error-display_name", "druckbare Zeichen")

    reveal_navigation(page).get_by_role("link", name="Variante anlegen").click()
    no_page_overflow(page)
    page.get_by_label("Barcode (optional)").fill(barcode)
    page.get_by_label("Materialtyp").fill("ABS")
    page.get_by_label("Hersteller").fill("Abnahme")
    page.get_by_label("Farbe").fill("Blau")
    page.get_by_label("Durchmesser (mm)").fill("1,75")
    page.get_by_role("button", name="Variante speichern").click()
    check_error(page, "#variant-barcode", "error-barcode", "bereits einer Variante zugeordnet")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    password = args.password_file.read_text().strip()
    base = args.base_url.rstrip("/")
    client = Client(base)
    client.login(password)
    client.select_test_profile()
    profile = "Designabnahme " + uuid4().hex[:6]
    client.create_employee(profile)
    barcode = "000390" + uuid4().hex
    client.request("/varianten/neu", 303, {
        "csrf": client.csrf("/varianten/neu"), "barcode": barcode, "material": "ABS",
        "manufacturer": "Abnahme", "color": "Designprobe", "diameter": "1,75", "stock": "2",
        "target": "6",
    })
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in (1360, 390):
            page = browser.new_page(viewport={"width": width, "height": 900})
            exercise(page, base, password, barcode, profile, width, args.screenshots)
            print(f"OK bei {width}px: Layout, Fokus, Klickflächen, Kontraste, Feldfehler, Login, Profil, Scan, Buchung und CSV")
            page.close()
        browser.close()
