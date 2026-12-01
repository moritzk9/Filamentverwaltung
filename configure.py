"""Erzeugt installationseigene Geheimnisse mit Python-Standardbibliothek."""

import argparse
from getpass import GetPassWarning, getpass
import hashlib
import os
from pathlib import Path
import re
import secrets
import tempfile
import warnings


def write_private(path, content):
    with open(path, "x", encoding="utf-8", opener=private_opener) as stream:
        stream.write(content)


def private_opener(path, flags):
    return os.open(path, flags, 0o600)


def team_password_hash(team_password):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        team_password.encode(), salt=salt.encode(),
        n=32768, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=64,
    ).hex()
    return f"'scrypt:32768:8:1${salt}${digest}'"


def fill_app_secrets(env_path, team_path):
    if not env_path.is_file() or env_path.is_symlink():
        raise ValueError("Im Installationsordner muss eine reguläre .env vorhanden sein.")

    content = env_path.read_bytes().decode("utf-8")
    empty_fields = {}
    for key in ("TEAM_PASSWORD_HASH", "APP_SECRET_KEY"):
        fields = list(re.finditer(
            rf"^[ \t]*(?:export[ \t]+)?{key}[ \t]*=([^\r\n]*)",
            content, re.MULTILINE,
        ))
        if len(fields) > 1:
            raise ValueError(f"{key} ist in .env mehrfach eingetragen.")
        if not fields or re.fullmatch(r"""\s*(?:''|"")?\s*(?:#.*)?""", fields[0][1]):
            empty_fields[key] = fields[0] if fields else None

    if not empty_fields:
        print("Die App-Zugangsdaten in .env sind bereits gesetzt.")
        return

    values = {}
    if "TEAM_PASSWORD_HASH" in empty_fields:
        team_path.parent.mkdir(mode=0o700, exist_ok=True)
        try:
            write_private(team_path, secrets.token_urlsafe(24) + "\n")
        except FileExistsError:
            pass
        password = team_path.read_text(encoding="utf-8").rstrip("\r\n")
        if not password:
            raise ValueError(f"Die Passwortdatei {team_path} ist leer.")
        values["TEAM_PASSWORD_HASH"] = team_password_hash(password)
    if "APP_SECRET_KEY" in empty_fields:
        values["APP_SECRET_KEY"] = secrets.token_hex(32)

    newline = "\r\n" if "\r\n" in content else "\n"
    for key, match in reversed(sorted(
        empty_fields.items(), key=lambda field: field[1].start() if field[1] else len(content),
    )):
        if match is None:
            if content and not content.endswith("\n"):
                content += newline
            content += f"{key}={values[key]}{newline}"
        else:
            start, end = match.span(1)
            content = content[:start] + values[key] + content[end:]

    with tempfile.NamedTemporaryFile(dir=env_path.parent, delete=False) as temporary:
        pending = Path(temporary.name)
        try:
            temporary.write(content.encode("utf-8"))
            temporary.close()
            pending.replace(env_path)
        finally:
            pending.unlink(missing_ok=True)
    print(".env um fehlende App-Zugangsdaten ergänzt.")
    if "TEAM_PASSWORD_HASH" in values:
        print(f"App-Passwort: {team_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept-eula", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--fill-app-secrets", action="store_true",
                        help="Fehlende App-Zugangsdaten in einer vorhandenen .env ergänzen.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Der Port muss zwischen 1 und 65535 liegen.")

    env_path = Path(".env")
    team_path = Path(".secrets/team-passwort")
    if args.fill_app_secrets:
        try:
            fill_app_secrets(env_path, team_path)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        return

    if env_path.exists() or env_path.is_symlink():
        parser.error(".env existiert bereits.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        try:
            team_password = getpass("Startpasswort für 3duser: ")
            if not 1 <= len(team_password) <= 256:
                parser.error("Das Startpasswort muss 1 bis 256 Zeichen lang sein.")
            if team_password != getpass("Startpasswort wiederholen: "):
                parser.error("Die Startpasswörter stimmen nicht überein.")
        except (GetPassWarning, EOFError, KeyboardInterrupt):
            parser.error("Für die verdeckte Eingabe des Startpassworts ist ein Terminal erforderlich.")
    eula = "Y" if args.accept_eula else "N"
    write_private(env_path, (
        f"ACCEPT_EULA={eula}\n"
        f"MSSQL_SA_PASSWORD=Aa1!{secrets.token_hex(24)}\n"
        "MSSQL_DATABASE=Filamentverwaltung\n"
        "DB_APP_USER=filament_app\n"
        f"DB_APP_PASSWORD=Aa1!{secrets.token_hex(24)}\n"
        "TEAM_USERNAME=3duser\nTEAM_REQUIRE_PASSWORD_CHANGE=true\n"
        f"TEAM_PASSWORD_HASH={team_password_hash(team_password)}\n"
        f"APP_SECRET_KEY={secrets.token_hex(32)}\n"
        f"APP_PORT={args.port}\nCOOKIE_SECURE=false\n"
    ))
    print(".env angelegt. Teamkonto: 3duser")


if __name__ == "__main__":
    main()
