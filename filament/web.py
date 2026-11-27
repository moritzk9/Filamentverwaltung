import os
import re
from decimal import Decimal
from hmac import compare_digest
from secrets import token_urlsafe

import pyodbc
from flask import (
    Flask, abort, flash, redirect, render_template, request, session, url_for,
)
from werkzeug.security import check_password_hash

from .db import transaction

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ["APP_SECRET_KEY"],
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "true",
    MAX_CONTENT_LENGTH=16 * 1024,
)
TEAM_USERNAME = "team"
MAX_ROLLS = 2_147_483_647
VARIANT_COLUMNS = "id, material, manufacturer, color, diameter, barcode, stock, target"
MOVEMENT_LABELS = {
    "opening": "Anfangsbestand",
    "receipt": "Wareneingang",
    "usage": "Verbrauch",
    "adjustment": "Inventurkorrektur",
}


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = token_urlsafe(32)
    return session["csrf"]


app.jinja_env.globals["csrf_token"] = csrf_token


@app.before_request
def require_session():
    if request.endpoint in (None, "static", "health"):
        return None
    if request.endpoint != "login" and not session.get("authenticated"):
        return redirect(url_for("login"), code=303)
    if request.method == "POST":
        token = request.form.get("csrf", "")
        if not token or not token.isascii() or not compare_digest(session.get("csrf", ""), token):
            abort(400)
    return None


@app.after_request
def response_headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; object-src 'none'; base-uri 'none'; "
        "frame-ancestors 'none'; form-action 'self'"
    )
    return response


@app.route("/anmelden", methods=["GET", "POST"])
def login():
    if session.get("authenticated"):
        return redirect(url_for("index"), code=303)
    if request.method == "POST":
        password = request.form.get("password", "")
        valid = len(password) <= 256 and check_password_hash(os.environ["TEAM_PASSWORD_HASH"], password)
        if valid and request.form.get("username") == TEAM_USERNAME:
            session.clear()
            session["authenticated"] = True
            return redirect(url_for("index"), code=303)
        return render_template("login.html", error="Benutzername oder Passwort ist ungültig."), 401
    return render_template("login.html")


@app.post("/abmelden")
def logout():
    session.clear()
    return redirect(url_for("login"), code=303)


@app.get("/gesund")
def health():
    try:
        with transaction() as cursor:
            cursor.execute("SELECT TOP (0) v.id, m.id FROM dbo.Variant v CROSS JOIN dbo.Movement m")
    except pyodbc.Error:
        return "Datenbank vorübergehend nicht erreichbar.\n", 503
    return "OK\n"


def roll_count(value, *, empty=None):
    value = value.strip()
    if not value:
        return empty
    if not value.isascii() or not value.isdecimal() or len(value) > 10:
        raise ValueError("Bitte eine ganze, nichtnegative Rollenzahl eingeben.")
    number = int(value)
    if number > MAX_ROLLS:
        raise ValueError(f"Maximal {MAX_ROLLS} Rollen sind möglich.")
    return number


def variant_fields(form, creating):
    values = []
    for name, label, length in (
        ("material", "Materialtyp", 80),
        ("manufacturer", "Hersteller", 120),
        ("color", "Farbe", 80),
    ):
        value = form.get(name, "").strip()
        if not value or len(value.encode("utf-16-le")) > length * 2:
            raise ValueError(f"{label} muss zwischen 1 und {length} Zeichen lang sein.")
        values.append(value)

    diameter_text = form.get("diameter", "").strip().replace(",", ".")
    if not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,2})?", diameter_text):
        raise ValueError("Durchmesser als positive Zahl zwischen 0,01 und 999,99 mm eingeben.")
    diameter = Decimal(diameter_text)
    if not diameter:
        raise ValueError("Der Durchmesser muss größer als 0 mm sein.")

    barcode = form.get("barcode", "").strip()
    if not barcode or len(barcode.encode("utf-16-le")) > 240 or any(not ch.isprintable() for ch in barcode):
        raise ValueError("Bitte einen Barcode mit 1 bis 120 druckbaren Zeichen eingeben.")
    target = roll_count(form.get("target", ""))
    values.extend((diameter, barcode, target))
    if creating:
        values.append(roll_count(form.get("stock", ""), empty=0))
    return values


def get_variant(cursor, variant_id, *, lock=False):
    query = f"SELECT {VARIANT_COLUMNS} FROM dbo.Variant"
    if lock:
        query += " WITH (UPDLOCK, HOLDLOCK)"
    row = cursor.execute(query + " WHERE id = ?", variant_id).fetchone()
    if row is None:
        abort(404)
    return row


@app.get("/")
def index():
    barcode = request.args.get("barcode", "").strip()
    query = f"SELECT {VARIANT_COLUMNS} FROM dbo.Variant"
    with transaction() as cursor:
        if barcode:
            variants = cursor.execute(query + " WHERE barcode = ?", barcode).fetchall()
        else:
            variants = cursor.execute(query + " ORDER BY material, manufacturer, color, id").fetchall()
    return render_template("index.html", variants=variants, barcode=barcode)


@app.route("/varianten/neu", methods=["GET", "POST"])
@app.route("/varianten/<int:variant_id>/bearbeiten", methods=["GET", "POST"])
def edit_variant(variant_id=None):
    creating = variant_id is None
    if request.method == "GET":
        values = {}
        if not creating:
            with transaction() as cursor:
                variant = get_variant(cursor, variant_id)
                values = dict(zip(VARIANT_COLUMNS.split(", "), variant))
        return render_template("edit.html", creating=creating, values=values)

    try:
        values = variant_fields(request.form, creating)
        with transaction() as cursor:
            if creating:
                variant_id = cursor.execute(
                    "INSERT dbo.Variant (material, manufacturer, color, diameter, barcode, target, stock) "
                    "OUTPUT INSERTED.id VALUES (?, ?, ?, ?, ?, ?, ?)",
                    *values,
                ).fetchone()[0]
                if values[-1]:
                    log_movement(cursor, variant_id, "opening", values[-1], values[-1])
            else:
                get_variant(cursor, variant_id, lock=True)
                cursor.execute(
                    "UPDATE dbo.Variant SET material=?, manufacturer=?, color=?, diameter=?, barcode=?, target=? "
                    "WHERE id=?",
                    *values, variant_id,
                )
    except ValueError as error:
        return render_template("edit.html", creating=creating, values=request.form, error=str(error)), 422
    except pyodbc.IntegrityError as error:
        if "UQ_Variant_Barcode" not in str(error):
            raise
        return render_template(
            "edit.html", creating=creating, values=request.form,
            error="Dieser Barcode ist bereits einer Variante zugeordnet.",
        ), 409

    flash("Variante gespeichert.")
    return redirect(url_for("detail", variant_id=variant_id), code=303)


def log_movement(cursor, variant_id, kind, difference, balance):
    cursor.execute(
        "INSERT dbo.Movement (variant_id, kind, difference, balance) VALUES (?, ?, ?, ?)",
        variant_id, kind, difference, balance,
    )


def detail_page(cursor, variant_id, *, error=None, status=200):
    variant = get_variant(cursor, variant_id)
    movements = cursor.execute(
        "SELECT kind, difference, balance, booked_at FROM dbo.Movement "
        "WHERE variant_id = ? ORDER BY id DESC",
        variant_id,
    ).fetchall()
    return render_template(
        "detail.html", variant=variant, movements=movements,
        movement_labels=MOVEMENT_LABELS, error=error, booking=request.form,
    ), status


@app.get("/varianten/<int:variant_id>")
def detail(variant_id):
    with transaction() as cursor:
        return detail_page(cursor, variant_id)


@app.post("/varianten/<int:variant_id>/buchen")
def book(variant_id):
    kind = request.form.get("kind")
    try:
        amount = roll_count(request.form.get("amount", ""))
        if kind not in ("receipt", "usage", "adjustment") or amount is None:
            raise ValueError("Bitte Buchungsart und Rollenzahl eingeben.")
        if kind != "adjustment" and amount == 0:
            raise ValueError("Wareneingang und Verbrauch erfordern mindestens eine Rolle.")
        with transaction() as cursor:
            variant = get_variant(cursor, variant_id, lock=True)
            if kind == "receipt":
                balance = variant.stock + amount
            elif kind == "usage":
                balance = variant.stock - amount
            else:
                balance = amount
            if balance < 0:
                raise ValueError("Der Verbrauch übersteigt den verfügbaren Bestand.")
            if balance > MAX_ROLLS:
                raise ValueError(f"Der Bestand darf {MAX_ROLLS} Rollen nicht überschreiten.")
            cursor.execute("UPDATE dbo.Variant SET stock = ? WHERE id = ?", balance, variant_id)
            log_movement(cursor, variant_id, kind, balance - variant.stock, balance)
    except ValueError as error:
        with transaction() as cursor:
            return detail_page(cursor, variant_id, error=str(error), status=422)
    flash("Bestand gebucht.")
    return redirect(url_for("detail", variant_id=variant_id), code=303)
