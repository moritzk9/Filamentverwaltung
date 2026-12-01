"""Abnahme der Hintergrundauswahl im getrennten Compose-Stack mit vorhandenem Testprofil Lena."""

import argparse
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

from colors_and_team_password import create_variant, sign_in
from design_browser import no_page_overflow, readable_contrast
from design_settings_browser import login
from http_smoke import TEAM_USERNAME


DEFAULTS = {mode: f"/static/backgrounds/default-{mode}.webp" for mode in ("light", "dark")}
SAVED = {"light": DEFAULTS["light"], "dark": None}


def assert_background(page, expected):
    image = f'url("{urljoin(page.url, expected)}")' if expected else "none"
    page.wait_for_function(
        "expected => getComputedStyle(document.body, '::before').backgroundImage === expected",
        arg=image,
    )
    if expected:
        opacity = page.locator("body").evaluate("el => getComputedStyle(el, '::before').opacity")
        assert float(opacity) <= 0.2


def assert_active(page):
    expect(page.locator('input[name="background_light_choice"][value="default"]')).to_be_checked()
    expect(page.locator('input[name="background_dark_choice"][value="none"]')).to_be_checked()
    for image in page.locator('[data-preview-image="background_light"]').all():
        expect(image).to_have_attribute("src", DEFAULTS["light"])
    for image in page.locator('[data-preview-image="background_dark"]').all():
        expect(image).to_be_hidden()
    assert_background(page, SAVED[page.locator("html").get_attribute("data-theme")])


def save(browser, base, password):
    create_variant(sign_in(base, password), "Weiß")
    editor = browser.new_page(base_url=base, color_scheme="dark", viewport={"width": 390, "height": 850})
    other = browser.new_page(base_url=base, color_scheme="light")
    for page, initial in ((editor, "dark"), (other, "light")):
        page.goto("/anmelden")
        assert_background(page, DEFAULTS[initial])
        readable_contrast(page.get_by_role("heading", name="Anmelden"))
        readable_contrast(page.get_by_label("Benutzername"))
        for url in DEFAULTS.values():
            response = page.request.get(url)
            assert response.ok and response.headers["content-type"] == "image/webp"
        opposite = "light" if initial == "dark" else "dark"
        switch = page.get_by_role("switch", name="Dunkelmodus")
        switch.click()
        assert_background(page, DEFAULTS[opposite])
        page.reload()
        assert_background(page, DEFAULTS[opposite])
        switch.click()
        assert_background(page, DEFAULTS[initial])
    login(editor, base, password)
    editor.goto("/")
    switch = editor.get_by_role("switch", name="Dunkelmodus")
    for mode in ("dark", "light"):
        assert_background(editor, DEFAULTS[mode])
        readable_contrast(editor.locator("h1"))
        readable_contrast(editor.locator(".inventory-table th").first)
        switch.click()
    editor.goto("/einstellungen")
    expect(editor.get_by_role("heading", name="Hintergrundbild", exact=True)).to_be_visible()
    for fieldset in editor.locator(".background-mode").all():
        radios = fieldset.get_by_role("radio")
        assert radios.evaluate_all("options => options.map(option => option.value)") == ["default", "none", "upload"]
        expect(fieldset.get_by_role("radio", name="Standardbild")).to_be_checked()
    assert editor.request.get("/static/backgrounds/4k-modern-logo.webp").status == 404
    no_page_overflow(editor)

    dark_options = editor.locator('[data-background-mode="background_dark"]')
    dark_options.get_by_role("radio", name="Kein Hintergrundbild").check()
    for preview in editor.locator('[data-preview-image="background_dark"]').all():
        expect(preview).to_be_hidden()
    assert_background(editor, DEFAULTS["dark"])
    other.reload()
    assert_background(other, DEFAULTS["light"])

    fields = editor.locator("#design-settings").evaluate(
        "form => Object.fromEntries([...new FormData(form)].filter(([, value]) => typeof value === 'string'))"
    )
    invalid = editor.request.post("/einstellungen", multipart={**fields, "background_dark_choice": "4k-modern-logo"})
    assert invalid.status == 422
    editor.get_by_role("button", name="Speichern", exact=True).click()
    expect(editor.get_by_role("status").filter(has_text="Design für das Team gespeichert.")).to_be_visible()
    assert_active(editor)
    other.reload()
    assert_background(other, DEFAULTS["light"])
    print("OK: Standards wechseln beim Umschalten und Neuladen. Alte Motive entfernt. Ausblenden, Vorschau und teamweites Speichern geprüft.")
    editor.close()
    other.close()


def after_recreate(browser, base, password):
    for mode, width in (("light", 1360), ("dark", 390)):
        page = browser.new_page(base_url=base, color_scheme=mode, viewport={"width": width, "height": 900})
        page.goto("/anmelden")
        assert_background(page, SAVED[mode])
        readable_contrast(page.locator("h1"))
        readable_contrast(page.get_by_label("Benutzername"))
        page.get_by_label("Benutzername").fill(TEAM_USERNAME)
        page.get_by_label("Passwort", exact=True).fill(password)
        page.get_by_role("button", name="Anmelden").click()
        expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
        assert_background(page, SAVED[mode])
        readable_contrast(page.get_by_label("Profil", exact=True))
        page.get_by_label("Profil", exact=True).select_option(label="Lena")
        page.get_by_role("button", name="Profil auswählen").click()
        for path in ("/", "/bestellbedarf"):
            page.goto(path)
            assert_background(page, SAVED[mode])
            readable_contrast(page.locator("h1"))
            readable_contrast(page.locator(".inventory-table th").first)
            no_page_overflow(page)
        page.goto("/einstellungen")
        assert_active(page)
        page.get_by_role("switch", name="Dunkelmodus").click()
        opposite = "light" if mode == "dark" else "dark"
        assert_background(page, SAVED[opposite])
        page.reload()
        assert_active(page)
        page.close()
    print("OK: Auswahl nach Neuerstellung erhalten, Hintergrund und Kontrast in Login, Profil und Tabellen")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("save", "after-recreate"))
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("--chromium-executable", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium_executable)
        run = save if args.phase == "save" else after_recreate
        run(browser, args.base_url, args.password_file.read_text().strip())
        browser.close()


if __name__ == "__main__":
    main()
