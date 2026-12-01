"""Chromium-Abnahme der responsiven Kopfzeile und ihrer beiden Menüs."""

import argparse
from pathlib import Path
from struct import pack
from zlib import compress, crc32

from playwright.sync_api import expect, sync_playwright

from design_browser import no_page_overflow, readable_contrast
from http_smoke import TEAM_USERNAME, Client


TABS = ["Startseite", "Bestellbedarf", "Mitarbeitende", "Variante anlegen", "Einstellungen"]


def logo_png():
    def chunk(kind, data):
        return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))
    width, height = 36, 18
    rows = (b"\0" + b"\x26\x68\xab" * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", compress(rows)) + chunk(b"IEND", b""))


def login(page, base, password):
    page.goto(base + "/anmelden")
    page.get_by_label("Benutzername").fill(TEAM_USERNAME)
    page.get_by_label("Passwort").fill(password)
    page.get_by_role("button", name="Anmelden").click()
    page.get_by_label("Profil", exact=True).select_option(label="Dominik")
    page.get_by_role("button", name="Profil auswählen").click()


def assert_aligned(locators):
    bounds = [element.bounding_box() for element in locators]
    assert all(bounds)
    middles = [box["y"] + box["height"] / 2 for box in bounds]
    assert max(middles) - min(middles) <= 1, middles


def check(page, base, width, scheme, large):
    page.set_viewport_size({"width": width, "height": 850})
    page.emulate_media(color_scheme=scheme)
    page.goto(base + "/")
    expect(page.locator("html")).to_have_attribute("data-theme", scheme)
    expect(page.locator("html")).to_have_css("font-size", "18px" if large else "16px")
    logo = page.locator("header .design-logo")
    image = logo.locator(f'img[data-logo-mode="{scheme}"]')
    expect(image).to_be_visible()
    expect(image).to_have_css("object-fit", "contain")
    expect(image).to_have_js_property("complete", True)
    assert image.evaluate("img => img.naturalWidth / img.naturalHeight") == 2
    box = logo.bounding_box()
    assert box["width"] <= 36
    no_page_overflow(page)

    nav_button = page.get_by_role("button", name="Menü", exact=True)
    nav = page.locator("#primary-nav")
    profile = page.get_by_role("button", name="Aktives Profil: Dominik", exact=True)
    theme = page.get_by_role("switch", name="Dunkelmodus")
    assert_aligned([logo, page.locator(".brand-name"), profile, theme])
    if width == 390 or (large and width == 1024):
        expect(nav_button).to_be_visible()
    if width == 1360 and not large:
        expect(nav_button).to_be_hidden()

    if nav_button.is_visible():
        expect(nav).to_be_hidden()
        nav_button.focus()
        page.keyboard.press("Enter")
        expect(nav_button).to_have_attribute("aria-expanded", "true")
        links = nav.get_by_role("link")
        assert links.all_text_contents() == TABS
        expect(links.first).to_be_focused()
        page.keyboard.press("Tab")
        expect(links.nth(1)).to_be_focused()
        readable_contrast(links.first)
        page.keyboard.press("Escape")
        expect(nav_button).to_be_focused()
        expect(nav).to_be_hidden()
        nav_button.press("Space")
        for _ in range(4):
            page.keyboard.press("Tab")
        expect(links.last).to_be_focused()
        page.keyboard.press("Enter")
        expect(page).to_have_url(base + "/einstellungen")
        page.goto(base + "/")
    else:
        links = nav.get_by_role("link")
        assert links.all_text_contents() == TABS
        assert_aligned([*links.all(), profile, theme])
        expect(links.first).to_have_attribute("aria-current", "page")

    profile.focus()
    page.keyboard.press("Space")
    expect(profile).to_have_attribute("aria-expanded", "true")
    switch_profile = page.get_by_role("link", name="Profil wechseln")
    expect(switch_profile).to_be_focused()
    readable_contrast(switch_profile)
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Abmelden")).to_be_focused()
    page.keyboard.press("Escape")
    expect(profile).to_be_focused()
    expect(profile).to_have_attribute("aria-expanded", "false")
    expect(switch_profile).to_be_hidden()
    profile.press("Enter")
    page.keyboard.press("Enter")
    expect(page).to_have_url(base + "/profil")
    expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
    if width == 390 or (large and width == 1024):
        expect(nav_button).to_be_visible()
    no_page_overflow(page)
    layout = "Menü" if nav_button.is_visible() else "Direktnavigation"
    print(f"OK: {width}px, {scheme}, {'Groß' if large else 'Standard'}, {layout}, Fokus und Escape")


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
    if 'value="Dominik"' not in client.request("/mitarbeitende")[0]:
        client.create_employee("Dominik")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1360, "height": 850})
        login(page, base, password)
        page.goto(base + "/einstellungen")
        for mode in ("light", "dark"):
            page.locator(f"#design-logo-{mode}").set_input_files(
                {"name": "kopf.png", "mimeType": "image/png", "buffer": logo_png()},
            )
        page.get_by_role("button", name="Speichern", exact=True).click()
        expect(page.get_by_text("Design für das Team gespeichert.")).to_be_visible()
        for large in (False, True):
            if large:
                page.goto(base + "/einstellungen")
                page.get_by_label("Schriftart").select_option("mono")
                page.get_by_label("Schriftgröße").select_option("large")
                page.get_by_role("button", name="Speichern", exact=True).click()
                expect(page.get_by_text("Design für das Team gespeichert.")).to_be_visible()
            for scheme in ("light", "dark"):
                for width in (1360, 1024, 390):
                    check(page, base, width, scheme, large)
        browser.close()
