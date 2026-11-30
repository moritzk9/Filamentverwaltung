"""Abnahme der Hintergrundgalerie im getrennten Compose-Stack mit vorhandenem Testprofil Lena."""

import argparse
from pathlib import Path
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright

from colors_and_team_password import create_variant, sign_in
from design_browser import no_page_overflow, readable_contrast
from design_settings_browser import login


PRESET_ID = "4k-modern-logo"
PRESET_URL = f"/static/backgrounds/{PRESET_ID}.webp"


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
    selected = page.locator(f'input[name="background_choice"][value="{PRESET_ID}"]')
    expect(selected).to_be_checked()
    for image in page.locator('[data-preview-image="background"]').all():
        expect(image).to_have_attribute("src", PRESET_URL)
    assert_background(page, PRESET_URL)


def save(browser, base, password):
    create_variant(sign_in(base, password), "Weiß")
    editor = browser.new_page(base_url=base, color_scheme="dark", viewport={"width": 390, "height": 850})
    other = browser.new_page(base_url=base, color_scheme="light")
    login(editor, base, password)
    editor.goto("/einstellungen")
    expect(editor.get_by_role("heading", name="Hintergrundbild", exact=True)).to_be_visible()
    expect(editor.get_by_role("radio", name="Kein Hintergrundbild")).to_be_checked()
    thumbs = editor.locator(".background-option img")
    expect(thumbs).to_have_count(7)
    for thumb in thumbs.all():
        thumbnail = thumb.get_attribute("src")
        assert editor.request.get(thumbnail).headers["content-type"] == "image/webp"
        assert editor.request.get(thumbnail.replace("-thumb.webp", ".webp")).ok
    no_page_overflow(editor)

    editor.get_by_role("radio", name="Desktop", exact=True).check()
    expect(editor.locator(".background-selection img")).to_have_attribute("src", "/static/backgrounds/desktop.webp")
    preset = editor.locator(f'input[name="background_choice"][value="{PRESET_ID}"]')
    preset.locator("xpath=ancestor::label").locator("img").click()
    expect(preset).to_be_checked()
    for preview in editor.locator('[data-preview-image="background"]').all():
        expect(preview).to_have_attribute("src", PRESET_URL)
    assert_background(editor, None)
    other.goto("/anmelden")
    assert_background(other, None)

    fields = editor.locator("#design-settings").evaluate(
        "form => Object.fromEntries([...new FormData(form)].filter(([, value]) => typeof value === 'string'))"
    )
    invalid = editor.request.post("/einstellungen", multipart={**fields, "background_choice": "unbekannt"})
    assert invalid.status == 422
    editor.get_by_role("button", name="Speichern", exact=True).click()
    expect(editor.get_by_role("status").filter(has_text="Design für das Team gespeichert.")).to_be_visible()
    assert_active(editor)
    other.reload()
    assert_background(other, PRESET_URL)
    print("OK: sieben Bilddateien mit Vorschaubildern, sofortige Vorschau, ungültige ID abgewiesen, teamweites Speichern")
    editor.close()
    other.close()


def after_recreate(browser, base, password):
    for mode, width in (("light", 1360), ("dark", 390)):
        page = browser.new_page(base_url=base, color_scheme=mode, viewport={"width": width, "height": 900})
        page.goto("/anmelden")
        assert_background(page, PRESET_URL)
        readable_contrast(page.locator("h1"))
        readable_contrast(page.get_by_label("Benutzername"))
        page.get_by_label("Benutzername").fill("team")
        page.get_by_label("Passwort", exact=True).fill(password)
        page.get_by_role("button", name="Anmelden").click()
        expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
        assert_background(page, PRESET_URL)
        readable_contrast(page.get_by_label("Profil", exact=True))
        page.get_by_label("Profil", exact=True).select_option(label="Lena")
        page.get_by_role("button", name="Profil auswählen").click()
        for path in ("/", "/bestellbedarf"):
            page.goto(path)
            assert_background(page, PRESET_URL)
            readable_contrast(page.locator("h1"))
            readable_contrast(page.locator(".inventory-table th").first)
            no_page_overflow(page)
        page.goto("/einstellungen")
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
