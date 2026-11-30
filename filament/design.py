"""Teamweite Darstellung und validierte Designbilder."""

import json
import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template
from flask import request, send_from_directory, url_for
from PIL import Image, ImageOps, UnidentifiedImageError

from .db import transaction

design = Blueprint("design", __name__)
ASSET_ROOT = Path("/var/lib/filament-design")
UPLOAD_BYTES = 5 * 1024 * 1024
ASSET_NAME = re.compile(r"[a-f0-9]{32}\.webp")
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
MODES = {"light": "Hell", "dark": "Dunkel"}
COLORS = {"accent": "Akzentfarbe", "page": "Seitenhintergrund", "surface": "Flächen", "text": "Text"}
DEFAULT_PALETTES = {
    "light": {"accent": "#075ab6", "page": "#f3f5f8", "surface": "#ffffff", "text": "#19212e"},
    "dark": {"accent": "#90c2ff", "page": "#17191d", "surface": "#22262e", "text": "#edf1f8"},
}
FONTS = {
    "system": ("Systemschrift", '-apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif'),
    "arial": ("Arial", "Arial, Helvetica, sans-serif"),
    "georgia": ("Georgia", 'Georgia, "Times New Roman", serif'),
    "mono": ("System-Monospace", 'ui-monospace, "SFMono-Regular", Consolas, monospace'),
}
SIZES = {"small": ("Klein", "93.75%"), "normal": ("Standard", "100%"), "large": ("Groß", "112.5%")}
LOGO_FIELDS = ("logo_light", "logo_dark")
ASSETS = ("background", *LOGO_FIELDS)
DESIGN_UPLOAD_LIMIT = len(ASSETS) * UPLOAD_BYTES + 64 * 1024
BACKGROUNDS = {
    "desktop": "Desktop",
    "full-hd": "Full HD",
    "full-hd-aktuell": "Full HD · Aktuell",
    "full-hd-wiweb": "Full HD · WIWeB",
    "full-hd-modern": "Full HD · Modern",
    "full-hd-modern-logo": "Full HD · Modern mit Logo",
    "4k-modern-logo": "4K · Modern mit Logo",
}


class DesignError(ValueError):
    pass


class StaleDesign(DesignError):
    pass


def select_design(cursor, *, lock=False):
    hint = " WITH (UPDLOCK, HOLDLOCK)" if lock else ""
    return cursor.execute(
        f"SELECT settings, background, logo AS logo_light, logo_dark, revision FROM dbo.TeamDesign{hint} WHERE id = 1"
    ).fetchone()


def get_design():
    if "team_design" not in g:
        with transaction() as cursor:
            g.team_design = select_design(cursor)
    return g.team_design


@design.app_template_global()
def design_logo_url(mode):
    filename = getattr(get_design(), f"logo_{mode}")
    if filename:
        return url_for("design.asset", filename=filename)
    return url_for("static", filename=f"logos/default-{mode}.png")


def background_url(name):
    if name in BACKGROUNDS:
        return url_for("static", filename=f"backgrounds/{name}.webp")
    if name and ASSET_NAME.fullmatch(name):
        return url_for("design.asset", filename=name)
    return None


def settings_values(form):
    palettes = {}
    for mode in MODES:
        palettes[mode] = {}
        for field in COLORS:
            value = form.get(f"{mode}_{field}", "")
            if not HEX_COLOR.fullmatch(value):
                raise DesignError("Bitte wähle für alle Felder gültige Farben.")
            palettes[mode][field] = value.lower()
    font = form.get("font")
    size = form.get("size")
    if font not in FONTS or size not in SIZES:
        raise DesignError("Bitte wähle eine verfügbare Schrift und Schriftgröße.")
    return {"palettes": palettes, "font": font, "size": size}


def luminance(color):
    channels = [int(color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return sum(weight * c for weight, c in zip((0.2126, 0.7152, 0.0722), channels))


def decode_image(upload, *, logo):
    try:
        content = upload.stream.read(UPLOAD_BYTES + 1)
        if len(content) > UPLOAD_BYTES:
            raise DesignError("Das Bild darf höchstens 5 MiB groß sein.")
        with Image.open(BytesIO(content), formats=("PNG", "JPEG", "WEBP")) as source:
            width, height = source.size
            if max(width, height) > 4096 or width * height > 12_000_000:
                raise DesignError("Das Bild darf höchstens 4096 Pixel pro Seite und 12 Megapixel haben.")
            if getattr(source, "n_frames", 1) != 1:
                raise DesignError("Bitte verwende ein Einzelbild ohne Animation.")
            oriented = ImageOps.exif_transpose(source)
            if logo or "A" in oriented.getbands() or "transparency" in oriented.info:
                image = oriented.convert("RGBA")
            else:
                image = oriented.convert("RGB")
            image.info.clear()
            bound = 1024 if logo else 2560
            image.thumbnail((bound, bound), Image.Resampling.LANCZOS)
            encoded = BytesIO()
            image.save(encoded, format="WEBP", quality=88)
            return encoded.getvalue()
    except Image.DecompressionBombError as error:
        raise DesignError("Die Bildabmessungen sind zu groß.") from error
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as error:
        if isinstance(error, DesignError):
            raise
        raise DesignError("Die Datei ist kein lesbares PNG-, JPEG- oder WebP-Bild.") from error


def remove_file(name):
    if name and ASSET_NAME.fullmatch(name):
        try:
            (ASSET_ROOT / name).unlink(missing_ok=True)
        except OSError:
            current_app.logger.warning("Designbild konnte nicht entfernt werden: %s", name)


def save_design(settings, changes):
    staged = []
    try:
        with transaction() as cursor:
            previous = select_design(cursor, lock=True)
            if bytes(previous.revision).hex() != request.form.get("revision"):
                raise StaleDesign("Das Design wurde in einer anderen Sitzung geändert. Bitte prüfe den aktuellen Stand.")
            previous_names = {key: getattr(previous, key) for key in ASSETS}
            names = previous_names.copy()
            for key, content in changes.items():
                name = content
                if isinstance(content, bytes):
                    name = uuid4().hex + ".webp"
                    file = ASSET_ROOT / name
                    with file.open("xb") as output:
                        staged.append(name)
                        output.write(content)
                names[key] = name
            cursor.execute(
                "UPDATE dbo.TeamDesign SET settings = ?, background = ?, logo = ?, logo_dark = ? WHERE id = 1",
                json.dumps(settings), names["background"], names["logo_light"], names["logo_dark"],
            )
    except Exception as error:
        for name in staged:
            remove_file(name)
        if isinstance(error, OSError):
            raise DesignError("Die Bilder konnten nicht gespeichert werden.") from error
        raise

    for name in set(previous_names.values()) - set(names.values()):
        remove_file(name)


def settings_page(*, values=None, error=None, field_errors=None, password_errors=None,
                  background_choice=None, status=200):
    current = get_design()
    saved = json.loads(current.settings)
    saved_upload = current.background and ASSET_NAME.fullmatch(current.background)
    if background_choice is None:
        background_choice = current.background if current.background in BACKGROUNDS else (
            "upload" if saved_upload else "none"
        )
    upload_url = background_url(current.background) if saved_upload else None
    preview_background = upload_url if background_choice == "upload" else background_url(background_choice)
    return render_template(
        "design_settings.html", values=values or saved, revision=bytes(current.revision).hex(),
        modes=MODES, colors=COLORS, defaults=DEFAULT_PALETTES, fonts=FONTS, sizes=SIZES,
        saved_size=SIZES[saved.get("size", "normal")][1],
        error=error, field_errors=field_errors, password_errors=password_errors,
        backgrounds=BACKGROUNDS, background_choice=background_choice,
        upload_url=upload_url, preview_background=preview_background,
    ), status


@design.route("/einstellungen", methods=["GET", "POST"])
def settings():
    if request.method == "GET":
        return settings_page()

    try:
        values = settings_values(request.form)
    except DesignError as error:
        return settings_page(error=str(error), status=422)

    changes = {}
    errors = {}
    choice = request.form.get("background_choice")
    current = get_design()
    if choice == "none" or choice in BACKGROUNDS:
        selected = None if choice == "none" else choice
        if selected != current.background:
            changes["background"] = selected
    elif choice != "upload":
        errors["background_choice"] = "Wähle einen Hintergrund aus der Galerie oder lade ein eigenes Bild hoch."
        choice = None

    for key in ASSETS:
        if key == "background" and choice != "upload":
            continue
        upload = request.files.get(key)
        if key in LOGO_FIELDS and request.form.get(f"remove_{key}"):
            changes[key] = None
        elif upload and upload.filename:
            try:
                changes[key] = decode_image(upload, logo=key in LOGO_FIELDS)
            except DesignError as error:
                errors[key] = str(error)
        elif key == "background" and not (current.background and ASSET_NAME.fullmatch(current.background)):
            errors[key] = "Wähle eine Bilddatei für den eigenen Hintergrund."
    if errors:
        return settings_page(
            values=values, error="Das Design wurde nicht gespeichert. Bitte wähle etwaige Bilddateien erneut aus.",
            field_errors=errors, background_choice=choice, status=422,
        )

    try:
        save_design(values, changes)
    except StaleDesign as error:
        return settings_page(error=str(error), status=409)
    except DesignError as error:
        return settings_page(values=values, error=str(error), background_choice=choice, status=422)

    flash("Design für das Team gespeichert.", "success")
    return redirect(url_for("design.settings"), code=303)


@design.route("/einstellungen/zuruecksetzen", methods=["GET", "POST"])
def reset():
    if request.method == "POST":
        try:
            save_design({}, dict.fromkeys(ASSETS))
        except DesignError as error:
            return settings_page(error=str(error), status=409)
        flash("Standardeinstellungen wiederhergestellt.", "success")
        return redirect(url_for("design.settings"), code=303)
    return render_template("design_reset.html", revision=bytes(get_design().revision).hex())


@design.get("/design.css")
def styles():
    current = get_design()
    settings = json.loads(current.settings)
    declarations = []
    palettes = settings.get("palettes")
    if palettes and all(
        HEX_COLOR.fullmatch(palettes[mode][field]) for mode in MODES for field in COLORS
    ):
        for field in COLORS:
            declarations.append(f"--{field}: light-dark({palettes['light'][field]}, {palettes['dark'][field]})")
        action_text = [
            "#000" if luminance(palettes[mode]["accent"]) > 0.179 else "#fff" for mode in MODES
        ]
        declarations.extend((
            "--muted: var(--text)", "--table-heading: var(--text)", "--secondary-ink: var(--text)",
            "--placeholder: var(--text)", "--input-fill: var(--surface)",
            "--subtle: color-mix(in srgb, var(--surface) 92%, var(--text))",
            "--secondary-hover: var(--subtle)", "--accent-ink: var(--accent)", "--focus: var(--accent)",
            "--accent-quiet: color-mix(in srgb, var(--accent) 12%, var(--surface))",
            "--primary-fill: var(--accent)",
            "--primary-hover: color-mix(in srgb, var(--accent) 92%, var(--action-ink))",
            f"--action-ink: light-dark({action_text[0]}, {action_text[1]})",
        ))
    if settings.get("font") in FONTS:
        declarations.append(f"--design-family: {FONTS[settings['font']][1]}")
    if settings.get("size") in SIZES:
        declarations.append(f"--design-size: {SIZES[settings['size']][1]}")
    url = background_url(current.background)
    if url:
        declarations.append(f'--design-background: url("{url}")')
    return Response(":root {" + ";".join(declarations) + ";}", mimetype="text/css")


@design.get("/design-bilder/<filename>")
def asset(filename):
    if not ASSET_NAME.fullmatch(filename):
        abort(404)
    current = get_design()
    if filename not in (current.logo_light, current.logo_dark, current.background):
        abort(404)
    return send_from_directory(ASSET_ROOT, filename, mimetype="image/webp")
