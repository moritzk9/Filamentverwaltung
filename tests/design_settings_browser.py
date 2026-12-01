"""Teamdesign mit zwei Chromium-Sitzungen und einem App-Neustart prüfen."""

import argparse
import re
from io import BytesIO
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright

from http_smoke import TEAM_USERNAME
from navigation_browser import reveal_navigation


PALETTES = {
    "light": {"accent": "#234d81", "page": "#f4e9dd", "surface": "#fffdf7", "text": "#232227"},
    "dark": {"accent": "#a4d6ff", "page": "#23282f", "surface": "#343d46", "text": "#f7f6f2"},
}


def image_file(name, kind, *, size=(80, 40), color=(20, 120, 170)):
    result = BytesIO()
    Image.new("RGB", size, color).save(result, kind)
    types = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/png"}
    return {"name": name, "mimeType": types[kind], "buffer": result.getvalue()}


def login(page, base, password):
    page.goto(base + "/anmelden")
    page.get_by_label("Benutzername").fill(TEAM_USERNAME)
    page.get_by_label("Passwort").fill(password)
    page.get_by_role("button", name="Anmelden").click()
    expect(page.get_by_role("heading", name="Wer arbeitet gerade?")).to_be_visible()
    page.get_by_label("Profil", exact=True).select_option(label="Lena")
    page.get_by_role("button", name="Profil auswählen").click()


def set_color(page, mode, field, value):
    page.locator(f'input[name="{mode}_{field}"]').evaluate(
        """(input, value) => {
            input.value = value;
            input.dispatchEvent(new Event('input', {bubbles: true}));
        }""",
        value,
    )


def assert_background_color(page, hex_color):
    channels = tuple(int(hex_color[index:index + 2], 16) for index in (1, 3, 5))
    expect(page.locator("html")).to_have_css("background-color",
        f"rgb({channels[0]}, {channels[1]}, {channels[2]})",
    )


def assert_assets(page):
    logos = page.locator(".brand .design-logo")
    logo_urls = [logos.locator(f'img[data-logo-mode="{mode}"]').get_attribute("src") for mode in ("light", "dark")]
    expect(logos.locator("img:visible")).to_have_count(1)
    assert logo_urls[0] != logo_urls[1]
    backgrounds = page.locator("link[rel=preload][as=image]").evaluate_all("links => links.map(link => link.href)")
    assert len(backgrounds) == 2 and all("/design-bilder/" in url for url in backgrounds)
    active = 0 if page.locator("html").get_attribute("data-theme") == "light" else 1
    background = page.locator("body").evaluate("el => getComputedStyle(el, '::before').backgroundImage")
    assert background == f'url("{backgrounds[active]}")'
    for variant in (*logo_urls, *backgrounds):
        response = page.request.get(variant)
        assert response.ok and response.headers["content-type"] == "image/webp"
    return (*logo_urls, *backgrounds)


def assert_team_design(page, mode):
    expect(page.locator("html")).to_have_attribute("data-theme", mode)
    assert_background_color(page, PALETTES[mode]["page"])
    assert page.locator("html").evaluate("el => getComputedStyle(el).fontFamily").startswith("Georgia")
    assert page.locator("html").evaluate("el => getComputedStyle(el).fontSize") == "18px"
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    return assert_assets(page)


def save_first(browser, base, password, state):
    a = browser.new_context(base_url=base, color_scheme="light", viewport={"width": 1360, "height": 950})
    b = browser.new_context(base_url=base, color_scheme="light", viewport={"width": 390, "height": 900})
    first = a.new_page()
    second = b.new_page()
    second.goto(base + "/einstellungen")
    expect(second).to_have_url(base + "/anmelden")
    rejected = second.request.post(base + "/einstellungen", multipart={
        "logo_light": image_file("anon.png", "PNG"),
    }, max_redirects=0)
    assert rejected.status == 303 and rejected.headers["location"] == "/anmelden"
    login(first, base, password)
    login(second, base, password)

    switch = first.get_by_role("switch", name="Dunkelmodus")
    switch.click()
    switch.click()
    second.get_by_role("switch", name="Dunkelmodus").click()
    reveal_navigation(first).get_by_role("link", name="Einstellungen", exact=True).click()
    expect(first.get_by_role("link", name="Einstellungen", exact=True)).to_have_attribute("aria-current", "page")

    logo_input = first.locator("#design-logo-light")
    logo_input.set_input_files(image_file("getarnt.png", "GIF"))
    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.locator("#error-logo_light")).to_contain_text("kein lesbares")
    logo_input.set_input_files(image_file("zu-breit.png", "PNG", size=(4100, 4)))
    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.locator("#error-logo_light")).to_contain_text("höchstens 4096")
    logo_input.set_input_files({
        "name": "zu-gross.png", "mimeType": "image/png", "buffer": bytes(5 * 1024 * 1024 + 1),
    })
    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.locator("#error-logo_light")).to_contain_text("höchstens 5 MiB")

    set_color(first, "light", "text", "#ffffff")
    expect(first.locator('[data-preview="light"] .preview-warning')).to_contain_text("Geringer Kontrast")
    for mode, fields in PALETTES.items():
        for key, value in fields.items():
            set_color(first, mode, key, value)
    first.get_by_label("Schriftart").select_option("georgia")
    first.get_by_label("Schriftgröße").select_option("large")
    logo_input.set_input_files(image_file("logo.png", "PNG"))
    first.locator("#design-logo-dark").set_input_files(image_file("dunkel.png", "PNG", size=(40, 80)))
    for mode in ("light", "dark"):
        first.locator(f"#design-background-{mode}").set_input_files(image_file(f"wand-{mode}.jpg", "JPEG"))
    expect(first.locator('[data-preview="light"] .preview-logo')).to_have_attribute("src", re.compile("^blob:"))
    expect(first.locator('[data-preview="dark"] .preview-logo')).to_have_attribute("src", re.compile("^blob:"))
    expect(first.locator('[data-preview="dark"] .preview-background')).to_have_attribute("src", re.compile("^blob:"))
    second.reload()
    assert_background_color(second, "#17191d")
    expect(second.locator(".brand .design-logo img:visible")).to_have_attribute("src", "/static/logos/default-dark.png")
    assert_background_color(first, "#f3f5f8")

    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.get_by_role("status").filter(has_text="Design für das Team gespeichert.")).to_be_visible()
    assert_team_design(first, "light")
    second.reload()
    assert_team_design(second, "dark")
    reveal_navigation(second).get_by_role("link", name="Einstellungen", exact=True).click()
    assert second.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

    a.storage_state(path=state / "light.json")
    b.storage_state(path=state / "dark.json")
    b.close()
    a.close()
    print("OK: echte Dateitypen, Größenlimits, Vorschau, Kontrastwarnung und teamweite Speicherung")


def finish(browser, base, state):
    a = browser.new_context(base_url=base, storage_state=state / "light.json")
    b = browser.new_context(base_url=base, storage_state=state / "dark.json",
                            viewport={"width": 390, "height": 900})
    first, second = a.new_page(), b.new_page()
    first.goto(base + "/einstellungen")
    second.goto(base + "/profil")
    old_assets = assert_team_design(first, "light")
    assert assert_team_design(second, "dark") == old_assets
    expect(second.locator(".auth-card .design-logo")).to_be_visible()
    print("OK: Farben, Schrift, Logo und Hintergrund nach Neuerstellen des App-Containers")

    for key in ("background-light", "background-dark", "logo-light", "logo-dark"):
        first.locator("#design-" + key).set_input_files(image_file(key + ".webp", "WEBP", color=(230, 80, 60)))
    first.get_by_role("button", name="Speichern", exact=True).click()
    new_assets = assert_team_design(first, "light")
    assert set(old_assets).isdisjoint(new_assets)
    assert all(first.request.get(url).status == 404 for url in old_assets)

    second.locator("#profile-toggle").click()
    second.get_by_role("button", name="Abmelden").click()
    expect(second.get_by_role("heading", name="Anmelden")).to_be_visible()
    assert assert_team_design(second, "dark") == new_assets
    expect(second.locator(".auth-card .design-logo")).to_be_visible()

    first.locator('input[name="remove_logo_light"]').check()
    expect(first.locator('[data-preview="light"] .preview-logo')).to_have_attribute("src", "/static/logos/default-light.png")
    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.locator(".brand .design-logo img:visible")).to_have_attribute("src", "/static/logos/default-light.png")
    expect(first.locator('.brand img[data-logo-mode="dark"]')).to_have_attribute("src", new_assets[1])
    assert first.request.get(new_assets[0]).status == 404
    assert first.request.get(new_assets[1]).ok
    for radio in first.get_by_role("radio", name="Kein Hintergrundbild", exact=True).all():
        radio.check()
    first.locator('input[name="remove_logo_dark"]').check()
    first.get_by_role("button", name="Speichern", exact=True).click()
    expect(first.locator('.brand img[data-logo-mode="dark"]')).to_have_attribute("src", "/static/logos/default-dark.png")
    assert first.locator("body").evaluate("el => getComputedStyle(el, '::before').backgroundImage") == "none"
    assert all(first.request.get(url).status == 404 for url in new_assets)

    first.get_by_role("link", name="Standardeinstellungen wiederherstellen").click()
    expect(first.get_by_role("heading", name="Standardeinstellungen wiederherstellen?")).to_be_visible()
    second.reload()
    assert_background_color(second, PALETTES["dark"]["page"])
    first.get_by_role("button", name="Standardeinstellungen wiederherstellen").click()
    expect(first.get_by_role("status").filter(has_text="Standardeinstellungen wiederhergestellt.")).to_be_visible()
    assert_background_color(first, "#f3f5f8")
    assert first.locator("html").evaluate("el => getComputedStyle(el).fontSize") == "16px"
    second.reload()
    assert_background_color(second, "#17191d")
    expect(second.locator("html")).to_have_attribute("data-theme", "dark")
    print("OK: Bilder ersetzen und entfernen, Login-Vorschau, bestätigtes Zurücksetzen, eigener Modus bleibt")
    b.close()
    a.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("save", "after-recreate"))
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("state_dir", type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        if args.phase == "save":
            save_first(browser, args.base_url, args.password_file.read_text().strip(), args.state_dir)
        else:
            finish(browser, args.base_url, args.state_dir)
        browser.close()
