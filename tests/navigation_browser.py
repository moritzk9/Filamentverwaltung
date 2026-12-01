"""Chromium-Abnahme der Navigation über Maus und Tastatur."""

import argparse
import re
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from http_smoke import TEAM_USERNAME


def reveal_navigation(page):
    page.wait_for_load_state("load")
    page.evaluate("new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    toggle = page.locator("#nav-toggle")
    if toggle.is_visible() and toggle.get_attribute("aria-expanded") == "false":
        toggle.click()
    return page.get_by_role("navigation", name="Hauptnavigation")


def exercise(page, base, password, names):
    page.goto(base)
    page.locator('input[name="username"]').fill(TEAM_USERNAME)
    page.locator('input[name="password"]').fill(password)
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
    expect(page.locator('select[name="employee_id"]')).to_have_value("")
    page.locator('select[name="employee_id"]').select_option(label="Lena")
    page.get_by_role("button", name="Profil auswählen").click()
    nav = reveal_navigation(page)
    expect(nav.get_by_role("link")).to_have_count(5)

    for name, path in names:
        reveal_navigation(page).get_by_role("link", name=name, exact=True).click()
        expect(page).to_have_url(base + path)
        expect(reveal_navigation(page).get_by_role("link", name=name, exact=True)).to_have_attribute("aria-current", "page")
        expect(page.get_by_role("button", name="Aktives Profil: Lena", exact=True)).to_be_visible()

    for name, path in names:
        link = reveal_navigation(page).get_by_role("link", name=name, exact=True)
        for _ in range(40):
            if link.evaluate('element => element.matches(":focus")'):
                break
            page.keyboard.press("Tab")
        else:
            raise AssertionError(f"Tab erreicht {name} nicht")
        page.keyboard.press("Enter")
        expect(page).to_have_url(base + path)
        expect(reveal_navigation(page).get_by_role("link", name=name, exact=True)).to_have_attribute("aria-current", "page")
        expect(page.get_by_role("button", name="Aktives Profil: Lena", exact=True)).to_be_visible()

    reveal_navigation(page).get_by_role("link", name="Bestellbedarf", exact=True).click()
    quantities = page.locator('[data-quantity="order"]').all_text_contents()
    assert quantities and all(int(qty) > 0 for qty in quantities)
    expect(page.get_by_role("link", name="CSV exportieren")).to_be_visible()

    reveal_navigation(page).get_by_role("link", name="Startseite").click()
    barcode = "00" + uuid4().hex
    search = page.get_by_label("Suche", exact=True)
    search.fill(barcode)
    page.keyboard.press("Enter")
    expect(page).to_have_url(base + "/?q=" + barcode)
    expect(page.get_by_text("Keine passenden Varianten gefunden.")).to_be_visible()
    expect(search).to_have_value(barcode)
    expect(reveal_navigation(page).get_by_role("link", name="Startseite")).to_have_attribute("aria-current", "page")
    if page.locator("#nav-toggle").is_visible():
        page.keyboard.press("Escape")
    search.fill("")
    page.get_by_role("button", name="Suchen", exact=True).click()
    expect(page).to_have_url(base + "/?q=")
    expect(page.locator(".material-group").first).to_be_visible()
    search.fill("aBs")
    button = page.get_by_role("button", name="Suchen", exact=True)
    assert search.bounding_box()["x"] < button.bounding_box()["x"]
    assert search.bounding_box()["y"] == button.bounding_box()["y"]
    button.click()
    expect(page.get_by_role("heading", name=re.compile(r"^ABS ·"))).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    args = parser.parse_args()
    password = args.password_file.read_text().strip()
    base = args.base_url.rstrip("/")
    names = [("Startseite", "/"), ("Bestellbedarf", "/bestellbedarf"),
             ("Mitarbeitende", "/mitarbeitende"), ("Variante anlegen", "/varianten/neu"),
             ("Einstellungen", "/einstellungen")]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width in (1280, 320):
            page = browser.new_page(viewport={"width": width, "height": 800})
            exercise(page, base, password, names)
            print(f"OK: Maus und Tastatur für alle fünf Reiter, aktive Markierung, Profil und Barcode bei {width} Pixeln")
            page.close()
        browser.close()
