import csv
import os
import re
from decimal import Decimal
from hmac import compare_digest
from io import BytesIO, StringIO
from secrets import token_hex, token_urlsafe
from unicodedata import normalize

import pyodbc
from barcode import Code128
from flask import (
    Flask, Response, abort, flash, g, redirect, render_template, request, session, url_for,
)
from itsdangerous import BadSignature, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .db import transaction
from .design import DESIGN_UPLOAD_LIMIT, design, get_design, settings_page

if not os.environ.get("TEAM_PASSWORD_HASH", "").strip():
    raise RuntimeError("Fehlende App-Einstellung in .env: TEAM_PASSWORD_HASH")


def session_secret_key():
    configured_key = os.environ.get("APP_SECRET_KEY")
    if configured_key and configured_key.strip():
        return configured_key
    with transaction() as cursor:
        row = cursor.execute("SELECT session_key FROM dbo.TeamCredentials WHERE id = 1").fetchone()
        if row is None:
            raise RuntimeError("Datenbankeinrichtung für die Team-Anmeldung fehlt.")
        return bytes(row.session_key)


app = Flask(__name__)
app.config.update(
    SECRET_KEY=session_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "true",
    MAX_CONTENT_LENGTH=16 * 1024,
)
TEAM_USERNAME = os.environ.get("TEAM_USERNAME") or "team"
TEAM_REQUIRE_PASSWORD_CHANGE = os.environ.get("TEAM_REQUIRE_PASSWORD_CHANGE") == "true"
PASSWORD_MAX_LENGTH = 256
app.register_blueprint(design)
delete_tokens = URLSafeTimedSerializer(app.secret_key, salt="variant-delete")
employee_delete_tokens = URLSafeTimedSerializer(app.secret_key, salt="employee-delete")
MAX_ROLLS = 2_147_483_647
MAX_ROLL_MASS_GRAMS = 2_147_483_647
ROLL_MASS_PATTERN = r"(?:[0-9]*[1-9][0-9]*|[1-9][0-9]{0,2}(?:\.[0-9]{3})+)"
VARIANT_COLUMNS = "id, material, manufacturer, color, diameter, barcode, stock, target, location, archived, mass_grams"
CODE128_TEXT = re.compile(r"[ -~]+")
MOVEMENT_LABELS = {
    "opening": "Anfangsbestand",
    "receipt": "Wareneingang",
    "usage": "Verbrauch",
    "adjustment": "Inventurkorrektur",
}
COLOR_SWATCHES = {
    "blau": "blue",
    "dunkelblau": "navy",
    "hellblau": "sky",
    "rot": "red",
    "dunkelrot": "maroon",
    "grün": "green",
    "dunkelgrün": "darkgreen",
    "gelb": "yellow",
    "orange": "orange",
    "rosa": "pink",
    "pink": "pink",
    "lila": "purple",
    "violett": "purple",
    "braun": "brown",
    "beige": "beige",
    "grau": "gray",
    "weiss": "white",
    "schwarz": "black",
}


class FormError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field



def csrf_token():
    if "csrf" not in session:
        session["csrf"] = token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token
app.jinja_env.globals["roll_mass_pattern"] = ROLL_MASS_PATTERN


@app.template_filter()
def format_grams(grams):
    return f"{grams:,}".replace(",", ".")


@app.template_filter()
def color_swatch(name):
    return COLOR_SWATCHES.get(normalize("NFC", name.strip()).casefold())


@app.context_processor
def team_design():
    return {"team_design": get_design()}


def team_credentials():
    with transaction() as cursor:
        return cursor.execute(
            "SELECT password_hash, session_version FROM dbo.TeamCredentials WHERE id = 1",
        ).fetchone()


def matches_team_password(credentials, password):
    return len(password) <= PASSWORD_MAX_LENGTH and check_password_hash(
        credentials.password_hash or os.environ["TEAM_PASSWORD_HASH"], password,
    )


def initial_password_pending(credentials):
    return TEAM_REQUIRE_PASSWORD_CHANGE and credentials.password_hash is None


@app.before_request
def require_session():
    if request.endpoint in (None, "static", "health", "design.styles", "design.asset"):
        return None
    if session.get("authenticated"):
        g.team_credentials = team_credentials()
        if session.get("team_session_version", 0) != g.team_credentials.session_version:
            session.clear()
    if request.endpoint != "login" and not session.get("authenticated"):
        return redirect(url_for("login"), code=303)
    if request.method == "POST":
        if request.endpoint == "design.settings":
            request.max_content_length = DESIGN_UPLOAD_LIMIT
            request.max_form_parts = 24
        token = request.form.get("csrf", "")
        if not token or not token.isascii() or not compare_digest(session.get("csrf", ""), token):
            abort(400)
    if request.endpoint in ("login", "logout"):
        return None
    if initial_password_pending(g.team_credentials):
        if request.endpoint in ("initial_password_change", "change_team_password"):
            return None
        return redirect(url_for("initial_password_change"), code=303)

    employee_id = session.get("employee_id")
    g.active_profile = None
    if employee_id is not None:
        with transaction() as cursor:
            g.active_profile = cursor.execute(
                "SELECT id, display_name FROM dbo.Employee WHERE id = ?", employee_id,
            ).fetchone()
    if not g.active_profile and request.endpoint != "profile_picker":
        return choose_profile_again()
    return None


def choose_profile_again():
    session.pop("employee_id", None)
    if request.endpoint == "book":
        flash("Wähle zuerst dein Profil und gib die Buchung anschließend erneut ein.")
    return redirect(url_for("profile_picker"), code=303)


@app.after_request
def response_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'; img-src 'self' blob:"
    )
    return response


@app.route("/anmelden", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        destination = "initial_password_change" if initial_password_pending(g.team_credentials) else "index"
        return redirect(url_for(destination), code=303)
    if request.method == "POST":
        password = request.form.get("password", "")
        credentials = team_credentials()
        valid = matches_team_password(credentials, password)
        if valid and request.form.get("username") == TEAM_USERNAME:
            session.clear()
            session["authenticated"] = True
            session["team_session_version"] = credentials.session_version
            destination = "initial_password_change" if initial_password_pending(credentials) else "profile_picker"
            return redirect(url_for(destination), code=303)
        return render_template("login.html", field_errors={
            "password": "Benutzername oder Passwort ist ungültig.",
        }), 401
    return render_template("login.html")


@app.post("/abmelden")
def logout():
    session.clear()
    return redirect(url_for("login"), code=303)


@app.get("/startpasswort-aendern")
def initial_password_change():
    if not initial_password_pending(g.team_credentials):
        return redirect(url_for("index"), code=303)
    return render_template("initial_password_change.html", password_errors={})


@app.post("/einstellungen/team-passwort")
def change_team_password():
    credentials = g.team_credentials
    initial = initial_password_pending(credentials)
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirmation = request.form.get("confirm_password", "")
    errors = {}
    if not matches_team_password(credentials, current):
        errors["current_password"] = "Das aktuelle Passwort ist falsch."
    if not new or len(new) > PASSWORD_MAX_LENGTH:
        errors["new_password"] = f"Das neue Passwort muss 1 bis {PASSWORD_MAX_LENGTH} Zeichen lang sein."
    elif new != confirmation:
        errors["confirm_password"] = "Die neuen Passwörter stimmen nicht überein."
    elif new == current:
        errors["new_password"] = "Das neue Passwort muss sich vom aktuellen unterscheiden."
    if errors:
        if initial:
            return render_template("initial_password_change.html", password_errors=errors), 422
        return settings_page(password_errors=errors, status=422)

    password_hash = generate_password_hash(new)
    with transaction() as cursor:
        updated = cursor.execute(
            "UPDATE dbo.TeamCredentials SET password_hash = ?, session_version = session_version + 1 "
            "WHERE id = 1 AND session_version = ?",
            password_hash, credentials.session_version,
        ).rowcount
    session.clear()
    if updated == 1 and initial:
        session["authenticated"] = True
        session["team_session_version"] = credentials.session_version + 1
        flash("Team-Passwort geändert. Wähle jetzt dein Profil.", "success")
        return redirect(url_for("profile_picker"), code=303)
    if updated == 1:
        flash("Team-Passwort geändert. Melde dich mit dem neuen Passwort an.", "success")
    else:
        flash("Das Team-Passwort wurde zwischenzeitlich geändert. Melde dich erneut an.")
    return redirect(url_for("login"), code=303)


@app.get("/gesund")
def health():
    try:
        with transaction() as cursor:
            cursor.execute(
                "SELECT TOP (0) v.archived, v.location, m.previous_balance, m.note, m.booked_by, e.id "
                "FROM dbo.Variant v CROSS JOIN dbo.Movement m CROSS JOIN dbo.Employee e; "
                "SELECT settings FROM dbo.TeamDesign WHERE id = 1"
            )
            cursor.nextset()
            if cursor.fetchone() is None:
                return "Designkonfiguration fehlt.\n", 503
            cursor.execute("SELECT session_version FROM dbo.TeamCredentials WHERE id = 1")
            if cursor.fetchone() is None:
                return "Team-Anmeldung ist nicht eingerichtet.\n", 503
    except pyodbc.Error:
        return "Datenbank vorübergehend nicht erreichbar.\n", 503
    return "OK\n"


def roll_count(value, *, field, empty=None):
    value = value.strip()
    if not value:
        return empty
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise FormError(field, "Bitte eine ganze, nichtnegative Rollenzahl eingeben.")
    number = int(value)
    if number > MAX_ROLLS:
        raise FormError(field, f"Maximal {MAX_ROLLS} Rollen sind möglich.")
    return number


def variant_mass_grams(value, *, required):
    value = value.strip()
    if not value:
        if required:
            raise FormError("mass_grams", "Bitte gib die Gesamtmasse je Rolle inklusive Spule ein.")
        return None
    digits = value.replace(".", "")
    if len(digits) <= 10 and re.fullmatch(ROLL_MASS_PATTERN, value):
        grams = int(digits)
        if grams <= MAX_ROLL_MASS_GRAMS:
            return grams
    raise FormError("mass_grams", "Bitte gib eine positive ganze Grammzahl ein (maximal 2.147.483.647 g).")


def variant_fields(form, creating):
    values = []
    for name, label, length in (
        ("material", "Materialtyp", 80),
        ("manufacturer", "Hersteller", 120),
        ("color", "Farbe", 80),
    ):
        value = form.get(name, "").strip()
        if not value or len(value.encode("utf-16-le")) > length * 2:
            raise FormError(name, f"{label} muss zwischen 1 und {length} Zeichen lang sein.")
        values.append(value)

    diameter_text = form.get("diameter", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", diameter_text):
        raise FormError("diameter", "Durchmesser als positive Zahl zwischen 0,01 und 999,99 mm eingeben.")
    diameter = Decimal(diameter_text)
    if not diameter:
        raise FormError("diameter", "Der Durchmesser muss größer als 0 mm sein.")

    barcode = form.get("barcode", "").strip()
    if len(barcode.encode("utf-16-le")) > 240 or any(not ch.isprintable() for ch in barcode):
        raise FormError("barcode", "Der Barcode darf bis zu 120 druckbare Zeichen enthalten.")
    target = roll_count(form.get("target", ""), field="target")
    location = form.get("location", "").strip()
    if len(location.encode("utf-16-le")) > 240:
        raise FormError("location", "Der Lagerort darf bis zu 120 Zeichen enthalten.")
    mass_grams = variant_mass_grams(form.get("mass_grams", ""), required=creating)
    values.extend((diameter, barcode or None, target, location or None, mass_grams))
    if creating:
        values.append(roll_count(form.get("stock", ""), field="stock", empty=0))
    return values


def get_variant(cursor, variant_id, *, lock=False):
    query = f"SELECT {VARIANT_COLUMNS} FROM dbo.Variant"
    if lock:
        query += " WITH (UPDLOCK, HOLDLOCK)"
    row = cursor.execute(query + " WHERE id = ?", variant_id).fetchone()
    if row is None:
        abort(404)
    return row


def variant_rows(cursor, barcode="", *, search="", archived=False, order_only=False):
    query = f"SELECT {VARIANT_COLUMNS} FROM dbo.Variant"
    conditions = ["archived = ?"]
    parameters = [archived]
    if barcode:
        conditions.append("barcode = ?")
        parameters.append(barcode)
    elif search:
        fields = ("material", "manufacturer", "color", "barcode",
                  "CONCAT(material, N' · ', color)", "CONCAT(material, N' ', color)")
        matches = [f"CHARINDEX(?, {field} COLLATE Latin1_General_100_CI_AS) > 0" for field in fields]
        conditions.append("(" + " OR ".join(matches) + ")")
        parameters.extend([search] * len(fields))
    if order_only:
        conditions.append("target > stock")
    order = ("target - stock DESC, material COLLATE Latin1_General_100_CI_AS, "
             "color COLLATE Latin1_General_100_CI_AS, id") if order_only else "manufacturer, color, id"
    query += " WHERE " + " AND ".join(conditions) + " ORDER BY " + order
    return cursor.execute(query, *parameters).fetchall()


def variant_groups(variants):
    groups = {}
    for variant in variants:
        groups.setdefault(variant.material, []).append(variant)
    materials = sorted(groups, key=lambda material: (material.casefold(), material))
    return [(material, groups[material]) for material in materials]


@app.get("/")
def index():
    search = request.args.get("q", request.args.get("barcode", "")).strip()
    if request.args.get("order") == "1":
        return redirect(url_for("order_list", barcode=search or None), code=303)
    with transaction() as cursor:
        variants = variant_rows(cursor, search)
        archived_match = None
        if search and not variants:
            archived_match = cursor.execute(
                "SELECT id, material, color FROM dbo.Variant WHERE barcode = ? AND archived = 1", search,
            ).fetchone()
            if archived_match is None:
                variants = variant_rows(cursor, search=search)
    return render_template("index.html", groups=variant_groups(variants), search=search,
                           result_count=len(variants), archived_match=archived_match)


@app.get("/bestellbedarf")
def order_list():
    barcode = request.args.get("barcode", "").strip()
    with transaction() as cursor:
        variants = variant_rows(cursor, barcode, order_only=True)
    return render_template("index.html", variants=variants, barcode=barcode, order_only=True)


@app.get("/archiv")
def archive():
    with transaction() as cursor:
        groups = variant_groups(variant_rows(cursor, archived=True))
    return render_template("index.html", groups=groups, archive_view=True)


def csv_text(value):
    if not value:
        return ""
    leading = value.lstrip("\ufeff\x00 \t\r\n")
    normalized = normalize("NFKC", leading).lstrip()
    if normalized[:1] in ("=", "+", "-", "@"):
        return "\t" + leading
    return leading


@app.get("/bestellbedarf.csv")
def order_csv():
    barcode = request.args.get("barcode", "").strip()
    with transaction() as cursor:
        variants = variant_rows(cursor, barcode, order_only=True)

    output = StringIO(newline="")
    writer = csv.writer(output, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(("Materialtyp", "Hersteller", "Farbe", "Barcode", "Lagerort",
                     "Istbestand", "Sollbestand", "Bestellmenge"))
    for variant in variants:
        writer.writerow([
            *(csv_text(value) for value in (variant.material, variant.manufacturer,
                                           variant.color, variant.barcode, variant.location)),
            variant.stock, variant.target, variant.target - variant.stock,
        ])
    return Response(
        output.getvalue().encode("utf-8-sig"), content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="bestellbedarf.csv"'},
    )


def require_active(variant):
    if variant.archived:
        abort(409, "Bitte stelle die Variante zuerst aus dem Archiv wieder her.")


def employees(cursor):
    return cursor.execute("SELECT id, display_name FROM dbo.Employee ORDER BY display_name, id").fetchall()


def display_name():
    name = request.form.get("display_name", "").strip()
    if not name or not name.isprintable() or len(name.encode("utf-16-le")) > 200:
        raise ValueError("Der Anzeigename muss 1 bis 100 druckbare Zeichen enthalten.")
    return name


@app.route("/profil", methods=["GET", "POST"])
def profile_picker():
    error = None
    field_errors = {}
    with transaction() as cursor:
        if request.method == "GET":
            return render_template("profile_picker.html", employees=employees(cursor))

        if request.form.get("action") == "create":
            exists = cursor.execute(
                "SELECT TOP (1) id FROM dbo.Employee WITH (UPDLOCK, HOLDLOCK)",
            ).fetchone()
            if exists:
                error = "Es gibt bereits Mitarbeitendenprofile. Bitte wähle eins aus."
            else:
                try:
                    name = display_name()
                except ValueError as invalid:
                    field_errors["display_name"] = str(invalid)
                else:
                    cursor.execute("INSERT dbo.Employee (display_name) VALUES (?)", name)
                    flash("Profil angelegt. Wähle es aus, um zu starten.", "success")
                    return redirect(url_for("profile_picker"), code=303)
        else:
            employee_id = request.form.get("employee_id", "")
            if re.fullmatch(r"[0-9]{1,10}", employee_id) and 0 < int(employee_id) <= MAX_ROLLS:
                profile = cursor.execute(
                    "SELECT id FROM dbo.Employee WHERE id = ?", int(employee_id),
                ).fetchone()
                if profile:
                    session["employee_id"] = profile.id
                    return redirect(url_for("index"), code=303)
            field_errors["employee_id"] = "Bitte wähle ein verfügbares Mitarbeitendenprofil aus."
        return render_template(
            "profile_picker.html", employees=employees(cursor), error=error, field_errors=field_errors,
        ), 422


@app.route("/mitarbeitende", methods=["GET", "POST"])
def employee_list():
    with transaction() as cursor:
        if request.method == "GET":
            return render_template("employees.html", employees=employees(cursor))
        try:
            name = display_name()
        except ValueError as error:
            return render_template(
                "employees.html", employees=employees(cursor), field_errors={"display_name": str(error)},
            ), 422
        cursor.execute("INSERT dbo.Employee (display_name) VALUES (?)", name)
    flash("Profil angelegt.", "success")
    return redirect(url_for("employee_list"), code=303)


@app.post("/mitarbeitende/<int:employee_id>/umbenennen")
def rename_employee(employee_id):
    with transaction() as cursor:
        try:
            name = display_name()
        except ValueError as error:
            return render_template(
                "employees.html", employees=employees(cursor),
                field_errors={f"display_name_{employee_id}": str(error)},
            ), 422
        if cursor.execute("UPDATE dbo.Employee SET display_name = ? WHERE id = ?", name, employee_id).rowcount == 0:
            abort(404)
    flash("Profil umbenannt.", "success")
    return redirect(url_for("employee_list"), code=303)


@app.route("/mitarbeitende/<int:employee_id>/loeschen", methods=["GET", "POST"])
def delete_employee(employee_id):
    deleting = request.method == "POST"
    if deleting:
        try:
            confirmed = employee_delete_tokens.loads(request.form.get("confirmation", ""), max_age=900)
        except BadSignature:
            abort(400)
        if confirmed[0] != employee_id:
            abort(400)

    with transaction() as cursor:
        query = "SELECT id, display_name FROM dbo.Employee"
        if deleting:
            query += " WITH (UPDLOCK, HOLDLOCK)"
        profile = cursor.execute(query + " WHERE id = ?", employee_id).fetchone()
        if profile is None:
            abort(404)
        current = [profile.id, profile.display_name]
        if deleting and confirmed == current:
            cursor.execute("DELETE FROM dbo.Employee WHERE id = ?", employee_id)
        else:
            error = "Der Anzeigename hat sich geändert. Bitte erneut bestätigen." if deleting else None
            return render_template(
                "delete_employee.html", profile=profile, error=error,
                confirmation=employee_delete_tokens.dumps(current),
            ), 409 if deleting else 200

    flash("Profil gelöscht.", "success")
    if session.get("employee_id") == employee_id:
        return choose_profile_again()
    return redirect(url_for("employee_list"), code=303)


@app.route("/varianten/neu", methods=["GET", "POST"])
@app.route("/varianten/<int:variant_id>/bearbeiten", methods=["GET", "POST"])
def edit_variant(variant_id=None):
    creating = variant_id is None
    if request.method == "GET":
        values = {}
        if not creating:
            with transaction() as cursor:
                variant = get_variant(cursor, variant_id)
                require_active(variant)
                values = dict(zip(VARIANT_COLUMNS.split(", "), variant))
        return render_template("edit.html", creating=creating, values=values)

    try:
        values = variant_fields(request.form, creating)
        with transaction() as cursor:
            if creating:
                variant_id = cursor.execute(
                    "INSERT dbo.Variant (material, manufacturer, color, diameter, barcode, target, location, mass_grams, stock) "
                    "OUTPUT INSERTED.id VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    *values,
                ).fetchone()[0]
                if values[-1]:
                    log_movement(cursor, variant_id, "opening", values[-1], values[-1])
            else:
                require_active(get_variant(cursor, variant_id, lock=True))
                cursor.execute(
                    "UPDATE dbo.Variant SET material=?, manufacturer=?, color=?, diameter=?, barcode=?, target=?, location=?, "
                    "mass_grams=COALESCE(?, mass_grams) WHERE id=?",
                    *values, variant_id,
                )
    except FormError as error:
        return render_template(
            "edit.html", creating=creating, values=request.form, field_errors={error.field: str(error)},
        ), 422
    except pyodbc.IntegrityError as error:
        if "UQ_Variant_Barcode" not in str(error):
            raise
        return render_template(
            "edit.html", creating=creating, values=request.form,
            field_errors={"barcode": "Dieser Barcode ist bereits einer Variante zugeordnet."},
        ), 409

    flash("Variante gespeichert.", "success")
    return redirect(url_for("detail", variant_id=variant_id), code=303)


def log_movement(cursor, variant_id, kind, difference, balance, *, note=None, booked_by=None):
    cursor.execute(
        "INSERT dbo.Movement (variant_id, kind, difference, balance, note, booked_by) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        variant_id, kind, difference, balance, note, booked_by,
    )


def detail_page(cursor, variant_id, *, error=None, field_errors=None, status=200):
    variant = get_variant(cursor, variant_id)
    movements = cursor.execute(
        "SELECT kind, difference, previous_balance, balance, booked_at, note, booked_by, mass_grams FROM dbo.Movement "
        "WHERE variant_id = ? ORDER BY booked_at DESC, id DESC",
        variant_id,
    ).fetchall()
    return render_template(
        "detail.html", variant=variant, movements=movements,
        movement_labels=MOVEMENT_LABELS, error=error, field_errors=field_errors, booking=request.form,
    ), status


@app.get("/varianten/<int:variant_id>")
def detail(variant_id):
    with transaction() as cursor:
        return detail_page(cursor, variant_id)


@app.post("/varianten/<int:variant_id>/archivieren")
def archive_variant(variant_id):
    return set_archived(variant_id, True)


@app.post("/varianten/<int:variant_id>/wiederherstellen")
def restore_variant(variant_id):
    return set_archived(variant_id, False)


def set_archived(variant_id, archived):
    with transaction() as cursor:
        get_variant(cursor, variant_id, lock=True)
        cursor.execute("UPDATE dbo.Variant SET archived = ? WHERE id = ?", archived, variant_id)
    flash("Variante archiviert." if archived else "Variante wiederhergestellt.", "success")
    return redirect(url_for("detail", variant_id=variant_id), code=303)


@app.post("/varianten/<int:variant_id>/barcode")
def generate_barcode(variant_id):
    for _ in range(5):
        try:
            with transaction() as cursor:
                variant = get_variant(cursor, variant_id, lock=True)
                require_active(variant)
                if not variant.barcode:
                    code = "FV" + token_hex(6).upper()
                    cursor.execute("UPDATE dbo.Variant SET barcode = ? WHERE id = ?", code, variant_id)
            return redirect(url_for("label", variant_id=variant_id), code=303)
        except pyodbc.IntegrityError as error:
            if "UQ_Variant_Barcode" not in str(error):
                raise
    abort(503, "Kein interner Barcode verfügbar. Bitte erneut versuchen.")


@app.get("/varianten/<int:variant_id>/etikett")
def label(variant_id):
    with transaction() as cursor:
        variant = get_variant(cursor, variant_id)
    if not variant.barcode:
        abort(404)
    return render_template("label.html", variant=variant,
                           printable=bool(CODE128_TEXT.fullmatch(variant.barcode)))


@app.get("/varianten/<int:variant_id>/etikett.svg")
def label_image(variant_id):
    with transaction() as cursor:
        variant = get_variant(cursor, variant_id)
    if not variant.barcode or not CODE128_TEXT.fullmatch(variant.barcode):
        abort(404)
    image = BytesIO()
    Code128(variant.barcode).write(image, {"write_text": False, "module_width": 0.33, "module_height": 14})
    return Response(image.getvalue(), mimetype="image/svg+xml")


def deletion_details(variant):
    return [
        variant.id, variant.material, variant.manufacturer, variant.color,
        str(variant.diameter), variant.stock,
    ]


@app.route("/varianten/<int:variant_id>/loeschen", methods=["GET", "POST"])
def delete_variant(variant_id):
    deleting = request.method == "POST"
    if deleting:
        try:
            confirmed = delete_tokens.loads(request.form.get("confirmation", ""), max_age=900)
        except BadSignature:
            abort(400)
        if confirmed[0] != variant_id:
            abort(400)

    with transaction() as cursor:
        variant = get_variant(cursor, variant_id, lock=deleting)
        if cursor.execute("SELECT TOP (1) id FROM dbo.Movement WHERE variant_id = ?", variant_id).fetchone():
            return detail_page(cursor, variant_id, error="Varianten mit Buchungshistorie können archiviert werden.", status=409)
        current = deletion_details(variant)
        if deleting and confirmed == current:
            cursor.execute("EXEC dbo.DeleteVariant @variant_id = ?", variant_id)
        else:
            error = "Die Variante oder ihr Istbestand hat sich geändert. Bitte erneut bestätigen." if deleting else None
            return render_template(
                "delete.html", variant=variant, confirmation=delete_tokens.dumps(current), error=error,
            ), 409 if deleting else 200

    flash("Variante gelöscht.", "success")
    return redirect(url_for("index"), code=303)


@app.post("/varianten/<int:variant_id>/buchen")
def book(variant_id):
    kind = request.form.get("kind")
    try:
        amount = roll_count(request.form.get("amount", ""), field="amount")
        note = request.form.get("note", "").strip()
        if len(note.encode("utf-16-le")) > 1000:
            raise FormError("note", "Die Notiz darf bis zu 500 Zeichen enthalten.")
        if kind not in ("receipt", "usage", "adjustment"):
            raise FormError("kind", "Bitte wähle eine Buchungsart aus.")
        if amount is None:
            raise FormError("amount", "Bitte gib die Rollenzahl ein.")
        if kind != "adjustment" and amount == 0:
            raise FormError("amount", "Wareneingang und Verbrauch erfordern mindestens eine Rolle.")
        with transaction() as cursor:
            variant = get_variant(cursor, variant_id, lock=True)
            require_active(variant)
            employee = cursor.execute(
                "SELECT display_name FROM dbo.Employee WITH (HOLDLOCK) WHERE id = ?", g.active_profile.id,
            ).fetchone()
            if employee is None:
                return choose_profile_again()
            if kind == "receipt":
                balance = variant.stock + amount
            elif kind == "usage":
                balance = variant.stock - amount
            else:
                balance = amount
            if balance < 0:
                raise FormError("amount", "Der Verbrauch übersteigt den verfügbaren Bestand.")
            if balance > MAX_ROLLS:
                raise FormError("amount", f"Der Bestand darf {MAX_ROLLS} Rollen nicht überschreiten.")
            cursor.execute("UPDATE dbo.Variant SET stock = ? WHERE id = ?", balance, variant_id)
            log_movement(cursor, variant_id, kind, balance - variant.stock, balance,
                         note=note or None, booked_by=employee.display_name)
    except FormError as error:
        with transaction() as cursor:
            return detail_page(cursor, variant_id, field_errors={error.field: str(error)}, status=422)
    flash("Bestand gebucht.", "success")
    return redirect(url_for("detail", variant_id=variant_id), code=303)
