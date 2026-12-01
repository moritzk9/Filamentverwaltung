"""Desktop- und Mobilabnahme für Bestand, Bestellbedarf und Designvorschau."""

import argparse
import csv
from io import StringIO
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from design_browser import no_page_overflow
from http_smoke import TEAM_USERNAME, Client


STOCK_COLUMNS = ["Variante", "Hersteller", "Farbe", "Gewicht", "Barcode", "Lagerort", "Ist", "Soll", "Zu bestellen"]
COMPACT_STOCK_COLUMNS = ["Variante", "Farbe", "Gewicht", "Ist", "Zu bestellen"]


def create_stock(client, marker):
    csrf = client.csrf("/varianten/neu")
    variants = [
        ("ABS", "Bernstein", 20), ("ABS", "Blauton", 9),
        ("ABS", "Carbon", 9), ("PLA", "Azur", 9),
    ]
    links = []
    barcode = "000" + uuid4().hex
    for i, (material, color, target) in enumerate(variants):
        _, headers = client.request("/varianten/neu", 303, {
            "csrf": csrf, "material": material, "color": color, "manufacturer": marker,
            "location": "Schrank 2, Fach B", "diameter": "1,75", "mass_grams": "1250", "stock": "2", "target": target,
            "barcode": barcode if i == 0 else "",
        })
        links.append(headers["Location"])
    return links, barcode


def check_search(page, base, width, marker, links, barcode):
    page.goto(base + "/")
    no_page_overflow(page)
    row = page.locator(".stock-table tbody tr").filter(has=page.locator(f'a[href="{links[0]}"]'))
    expect(row.locator(".inventory-weight")).to_have_text("1.250 g")
    expect(row.locator(".inventory-weight")).to_be_visible()
    tables = page.locator(".stock-table")
    assert tables.count() >= 2
    visible_columns = COMPACT_STOCK_COLUMNS if width == 390 else STOCK_COLUMNS
    for table in tables.all():
        assert table.locator("thead th").all_text_contents() == STOCK_COLUMNS
        assert table.get_by_role("columnheader").all_text_contents() == visible_columns
    boundaries = tables.locator("thead tr").evaluate_all("""rows => rows.map(row => Array.from(row.cells)
        .filter(cell => cell.offsetWidth)
        .map(cell => [cell.getBoundingClientRect().left, cell.getBoundingClientRect().width]))""")
    assert all(row_boundaries == boundaries[0] for row_boundaries in boundaries)
    search = page.get_by_label("Suche", exact=True)
    results = page.locator(".search-count")
    search.fill(marker)
    search.press("Enter")
    expect(results).to_have_text("4 Treffer")
    expect(page.get_by_role("heading", name="ABS · 3 Varianten", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="PLA · 1 Variante", exact=True)).to_be_visible()
    no_page_overflow(page)

    search.fill(barcode)
    search.press("Enter")
    expect(results).to_have_text("1 Treffer")
    row = page.locator(".inventory-table tbody tr")
    assert page.locator(".stock-table thead th").all_text_contents() == STOCK_COLUMNS
    expect(row.get_by_role("link", name="ABS", exact=True)).to_have_attribute("href", links[0])
    expect(row.locator(".inventory-weight")).to_have_text("1.250 g")
    expect(row.locator(".inventory-weight")).to_be_visible()
    expect(row.locator('[data-quantity="stock"]')).to_have_text("2")
    if width == 390:
        expect(row.locator('[data-quantity="target"]')).to_be_hidden()
        expect(row.locator(".inventory-extra").first).to_be_hidden()
        assert page.locator(".inventory-wrap").evaluate("wrap => wrap.scrollWidth <= wrap.clientWidth")
    else:
        expect(row.get_by_text("Schrank 2, Fach B")).to_be_visible()

    search.fill("009999" + marker)
    search.press("Enter")
    expect(results).to_have_text("0 Treffer")
    expect(page.get_by_text("Keine passenden Varianten gefunden.")).to_be_visible()
    clear = page.get_by_role("button", name="Suche leeren")
    clear.focus()
    page.keyboard.press("Enter")
    expect(search).to_have_value("")
    expect(search).to_be_focused()
    expect(clear).to_be_hidden()
    expect(page.locator(f'.inventory-table a[href="{links[0]}"]')).to_be_visible()
    no_page_overflow(page)


def check_orders(page, base, links, marker):
    page.goto(base + "/bestellbedarf")
    no_page_overflow(page)
    all_needs = [int(value) for value in page.locator(".inventory-table tbody [data-quantity=order]").all_text_contents()]
    assert all_needs and all(value > 0 for value in all_needs)
    assert all_needs == sorted(all_needs, reverse=True)
    all_links = page.locator(".inventory-table tbody a").evaluate_all("rows => rows.map(link => link.getAttribute('href'))")
    assert [link for link in all_links if link in links] == links
    expect(page.locator(".inventory-table tbody [data-quantity=target]").first).to_be_visible()
    with page.expect_download() as result:
        page.get_by_role("link", name="CSV exportieren").click()
    payload = result.value.path().read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(StringIO(payload), delimiter=";"))
    own_rows = [row for row in rows if row["Hersteller"] == marker]
    assert [row["Farbe"] for row in own_rows] == ["Bernstein", "Blauton", "Carbon", "Azur"]
    page.goto(base + "/bestellbedarf?" + urlencode({"barcode": "unbekannt-" + marker}))
    expect(page.get_by_text("Aktuell besteht kein Bestellbedarf.")).to_be_visible()


def check_detail(page, base, link, *, book=False):
    page.goto(base + link)
    no_page_overflow(page)
    inventory = page.locator(".summary")
    booking = page.locator(".booking-form")
    history = page.locator(".detail-history")
    actions = page.locator(".detail-actions")
    areas = [inventory, booking, history, actions]
    positions = [area.bounding_box()["y"] for area in areas]
    assert positions == sorted(positions)
    if book:
        page.get_by_label("Menge in Rollen").fill("1")
        page.get_by_role("button", name="Buchen", exact=True).click()
        expect(inventory.locator('[data-quantity="stock"]')).to_have_text("3")
        expect(history.locator("tr.movement").first).to_contain_text("Lena")


def check_preview(page, base, width):
    page.goto(base + "/einstellungen")
    no_page_overflow(page)
    light = page.locator('[data-preview="light"]')
    dark = page.locator('[data-preview="dark"]')
    for panel in (light, dark):
        expect(panel.locator(".preview-search")).to_contain_text("Suche")
        expect(panel.locator(".preview-stock")).to_contain_text("Zu bestellen")
    if width == 390:
        assert page.locator(".settings-preview").bounding_box()["y"] > page.locator("#design-logo-dark").bounding_box()["y"]
    page.locator('[name="light_text"]').fill("#ffffff")
    expect(light.locator(".preview-warning")).to_contain_text("Text und Fläche")
    page.locator('[name="light_text"]').fill("#19212e")


def save_large(page, base):
    page.goto(base + "/einstellungen")
    page.get_by_label("Schriftgröße").select_option("large")
    expect(page.locator('[data-preview="light"] .preview-canvas')).to_have_css("font-size", "18px")
    expect(page.locator("html")).to_have_css("font-size", "16px")
    page.get_by_role("button", name="Speichern", exact=True).click()
    expect(page.get_by_text("Design für das Team gespeichert.")).to_be_visible()
    expect(page.locator("html")).to_have_css("font-size", "18px")


def login(page, base, password):
    page.goto(base + "/anmelden")
    page.get_by_label("Benutzername").fill(TEAM_USERNAME)
    page.get_by_label("Passwort").fill(password)
    page.get_by_role("button", name="Anmelden").click()
    page.get_by_label("Profil", exact=True).select_option(label="Lena")
    page.get_by_role("button", name="Profil auswählen").click()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    password = args.password_file.read_text().strip()
    client = Client(base)
    client.login(password)
    client.select_test_profile()
    marker = "Layoutprobe-" + uuid4().hex[:8]
    links, barcode = create_stock(client, marker)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1360, "height": 950}, color_scheme="light")
        login(page, base, password)
        for size in ("Standard", "Groß"):
            if size == "Groß":
                save_large(page, base)
            for width in (1360, 390):
                page.set_viewport_size({"width": width, "height": 900})
                for mode in ("light", "dark"):
                    page.emulate_media(color_scheme=mode)
                    check_search(page, base, width, marker, links, barcode)
                    expect(page.locator("html")).to_have_attribute("data-theme", mode)
                    check_orders(page, base, links, marker)
                    check_detail(page, base, links[0])
                    check_preview(page, base, width)
                    print(f"OK: {width}px, {mode}, {size}, Suche, Leeren, Bestellreihenfolge, CSV, Details und Vorschau")
        check_detail(page, base, links[0], book=True)
        print("OK: Buchung mit aktivem Profil und Speichern der großen Schriftgröße")
        browser.close()
