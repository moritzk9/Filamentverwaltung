"""Abnahme beider Farbschemata und ihrer Browserspeicherung in Chromium."""

import argparse
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

from design_browser import check_error, no_page_overflow, readable_contrast
from http_smoke import TEAM_USERNAME, Client


def assert_mode(page, mode):
    expect(page.locator("html")).to_have_attribute("data-theme", mode)
    switch = page.get_by_role("switch", name="Dunkelmodus")
    expect(switch).to_have_attribute("aria-checked", "true" if mode == "dark" else "false")
    expect(switch.locator("[data-theme-label]")).to_have_text("Dunkel" if mode == "dark" else "Hell")
    assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == mode
    for placement in page.locator(".design-logo").all():
        visible = placement.locator(f'img[data-logo-mode="{mode}"]')
        expect(placement.locator("img:visible")).to_have_count(1)
        expect(visible).to_be_visible()
        expect(visible).to_have_attribute("src", f"/static/logos/default-{mode}.png")
        expect(visible).to_have_css("object-fit", "contain")
        expect(visible).to_have_js_property("complete", True)
        assert visible.evaluate("img => img.naturalWidth > 0")
    box = switch.bounding_box()
    assert box["height"] >= 44 and box["x"] + box["width"] <= page.viewport_size["width"]
    readable_contrast(switch)
    no_page_overflow(page)


def assert_mode_before_paint(page, mode):
    page.wait_for_function("performance.getEntriesByName('first-paint').length === 1")
    assert page.evaluate("""mode => {
        const firstPaint = performance.getEntriesByName('first-paint')[0].startTime;
        return window.initialTheme.mode === mode && window.initialTheme.time <= firstPaint;
    }""", mode)


def check_views(page, base, detail, mode):
    for path in ("/", "/bestellbedarf", "/mitarbeitende", "/varianten/neu", "/profil", detail):
        page.goto(base + path)
        assert_mode(page, mode)
    readable_contrast(page.locator(".summary th").first)
    readable_contrast(page.locator(".summary .reorder-quantity"))
    readable_contrast(page.locator("#booking-amount"))
    page.get_by_label("Buchungsart").select_option("usage")
    page.get_by_label("Menge in Rollen").fill("100")
    page.get_by_role("button", name="Buchen", exact=True).click()
    check_error(page, "#booking-amount", "error-amount", "übersteigt")
    page.goto(base + "/bestellbedarf")
    assert_mode(page, mode)
    readable_contrast(page.locator(".inventory-table th").first)
    readable_contrast(page.locator(".inventory-table .reorder-quantity").first)


def exercise(page, base, password, profile, detail, initial_mode, screenshots):
    page.add_init_script("""new MutationObserver((records, observer) => {
        const mode = document.documentElement?.dataset.theme;
        if (mode) {
            window.initialTheme = { mode, time: performance.now() };
            observer.disconnect();
        }
    }).observe(document, { subtree: true, attributes: true, attributeFilter: ['data-theme'] });""")
    page.goto(base + "/anmelden")
    assert_mode(page, initial_mode)
    assert_mode_before_paint(page, initial_mode)
    assert page.evaluate("localStorage.getItem('filament-theme')") is None
    initial_logo_sizes = [logo.bounding_box() for logo in page.locator(".design-logo").all()]

    switch = page.get_by_role("switch", name="Dunkelmodus")
    for _ in range(15):
        page.keyboard.press("Tab")
        if switch.evaluate('element => element.matches(":focus")'):
            break
    else:
        raise AssertionError("Schalter war per Tab nicht erreichbar")
    assert switch.evaluate("""element => {
        const style = getComputedStyle(element);
        return style.outlineStyle === 'solid' && parseFloat(style.outlineWidth) >= 2;
    }""")
    page.keyboard.press("Space")
    other_mode = "light" if initial_mode == "dark" else "dark"
    assert_mode(page, other_mode)
    assert [logo.bounding_box() for logo in page.locator(".design-logo").all()] == initial_logo_sizes
    assert page.evaluate("localStorage.getItem('filament-theme')") == other_mode
    page.reload()
    assert_mode(page, other_mode)
    assert_mode_before_paint(page, other_mode)

    page.get_by_label("Benutzername").fill(TEAM_USERNAME)
    page.get_by_label("Passwort").fill(password)
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
    assert_mode(page, other_mode)
    switch.click()
    assert_mode(page, initial_mode)
    page.reload()
    assert_mode(page, initial_mode)
    assert_mode_before_paint(page, initial_mode)
    switch.click()
    assert_mode(page, other_mode)
    page.get_by_label("Profil", exact=True).select_option(label="Lena")
    page.get_by_role("button", name="Profil auswählen").click()
    assert_mode(page, other_mode)

    check_views(page, base, detail, other_mode)
    page.get_by_role("switch", name="Dunkelmodus").click()
    check_views(page, base, detail, initial_mode)
    if screenshots:
        for mode in (other_mode, initial_mode):
            if page.locator("html").get_attribute("data-theme") != mode:
                page.get_by_role("switch", name="Dunkelmodus").click()
            page.screenshot(path=str(screenshots / f"{mode}-{page.viewport_size['width']}.png"), full_page=True)

    if page.locator("html").get_attribute("data-theme") != "dark":
        page.get_by_role("switch", name="Dunkelmodus").click()
    page.emulate_media(color_scheme="light")
    page.reload()
    assert_mode(page, "dark")
    assert_mode_before_paint(page, "dark")
    page.locator("#profile-toggle").click()
    page.get_by_role("link", name="Profil wechseln").click()
    assert_mode(page, "dark")
    page.get_by_label("Profil", exact=True).select_option(label=profile)
    page.get_by_role("button", name="Profil auswählen").click()
    expect(page.get_by_role("button", name=f"Aktives Profil: {profile}", exact=True)).to_be_visible()
    assert_mode(page, "dark")
    page.locator("#profile-toggle").click()
    page.get_by_role("button", name="Abmelden").click()
    expect(page.get_by_role("heading", name="Anmelden")).to_be_visible()
    assert_mode(page, "dark")
    assert_mode_before_paint(page, "dark")
    assert page.evaluate("localStorage.getItem('filament-theme')") == "dark"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()

    base = args.base_url.rstrip("/")
    password = args.password_file.read_text().strip()
    client = Client(base)
    client.login(password)
    client.select_test_profile()
    profile = "Farbschema " + uuid4().hex[:8]
    client.create_employee(profile)
    _, headers = client.request("/varianten/neu", 303, {
        "csrf": client.csrf("/varianten/neu"), "barcode": "00" + uuid4().hex,
        "material": "ABS", "manufacturer": "Testwerk", "color": "Blau",
        "diameter": "1,75", "mass_grams": "1250", "stock": "3", "target": "8",
    })

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for width, initial in ((1360, "light"), (390, "dark")):
            page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme=initial)
            exercise(page, base, password, profile, headers["Location"], initial, args.screenshots)
            print(f"OK bei {width}px: Systemmodus, Tastaturschalter, Kontraste, Felder, Fokus und Speicherung bis Logout")
            page.close()
        browser.close()
