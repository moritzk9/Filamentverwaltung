"""Erzeugt installationseigene Geheimnisse mit Python-Standardbibliothek."""

import argparse
import hashlib
import os
from pathlib import Path
import secrets


def write_private(path, content):
    with open(path, "x", encoding="utf-8", opener=private_opener) as stream:
        stream.write(content)


def private_opener(path, flags):
    return os.open(path, flags, 0o600)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept-eula", action="store_true")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Der Port muss zwischen 1 und 65535 liegen.")

    env_path = Path(".env")
    if env_path.exists() or env_path.is_symlink():
        parser.error(".env existiert bereits.")
    secret_dir = Path(".secrets")
    secret_dir.mkdir(mode=0o700, exist_ok=True)
    team_path = secret_dir / "team-passwort"
    team_password = secrets.token_urlsafe(24)
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        team_password.encode(), salt=salt.encode(),
        n=32768, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=64,
    ).hex()
    eula = "Y" if args.accept_eula else "N"
    write_private(team_path, team_password + "\n")
    try:
        write_private(env_path, (
            f"ACCEPT_EULA={eula}\n"
            f"MSSQL_SA_PASSWORD=Aa1!{secrets.token_hex(24)}\n"
            "MSSQL_DATABASE=Filamentverwaltung\n"
            "DB_APP_USER=filament_app\n"
            f"DB_APP_PASSWORD=Aa1!{secrets.token_hex(24)}\n"
            f"TEAM_PASSWORD_HASH='scrypt:32768:8:1${salt}${digest}'\n"
            f"APP_SECRET_KEY={secrets.token_hex(32)}\n"
            f"APP_PORT={args.port}\nCOOKIE_SECURE=false\n"
        ))
    except OSError:
        team_path.unlink()
        raise
    print(".env und .secrets/team-passwort angelegt. Teamkonto: team")


if __name__ == "__main__":
    main()
