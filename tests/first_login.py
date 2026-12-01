"""Prüft die Einrichtung mit .env.example und den ersten Team-Login."""

import argparse
from pathlib import Path
import re
from secrets import token_hex, token_urlsafe

from http_smoke import Client, TEAM_USERNAME


START_PAGE = "/startpasswort-aendern"


def configure(workspace, port):
    env = (Path(__file__).resolve().parents[1] / ".env.example").read_text()
    for key, value in {
        "ACCEPT_EULA": "Y",
        "MSSQL_SA_PASSWORD": "Aa1!" + token_hex(24),
        "DB_APP_PASSWORD": "Aa1!" + token_hex(24),
        "APP_PORT": port,
    }.items():
        env, count = re.subn(rf"^{key}=.*$", f"{key}={value}", env, flags=re.MULTILINE)
        assert count == 1, key
    assert "TEAM_USERNAME=3duser\n" in env and "TEAM_REQUIRE_PASSWORD_CHANGE=true\n" in env
    assert "APP_SECRET_KEY=\n" in env
    (workspace / ".env").write_text(env)
    print("OK: .env aus der Vorlage übernommen, nur SQL-Zugangsdaten, Lizenzstatus und Testport gesetzt")


def verify_old_password_rejected(base, old):
    client = Client(base)
    client.request("/anmelden", 401, {
        "username": TEAM_USERNAME, "password": old, "csrf": client.csrf("/anmelden"),
    })


def first_login(base, workspace):
    old = "1234"
    new = token_urlsafe(24)
    client = Client(base)
    client.login(old, destination=START_PAGE)
    other_session = Client(base)
    other_session.login(old, destination=START_PAGE)
    for path in ("/", "/profil", "/einstellungen", "/varianten/neu"):
        assert client.request(path, 303)[1]["Location"] == START_PAGE
    token = client.csrf(START_PAGE)
    assert client.request("/profil", 303, {
        "csrf": token, "action": "create", "display_name": "Vorzeitig",
    })[1]["Location"] == START_PAGE

    def change(password, status):
        return client.request("/einstellungen/team-passwort", status, {
            "csrf": token, "current_password": old,
            "new_password": password, "confirm_password": password,
        })

    assert "Startpasswort ändern" in change(old, 422)[0]
    assert change(new, 303)[1]["Location"] == "/profil"
    assert other_session.request(START_PAGE, 303)[1]["Location"] == "/anmelden"
    assert "Erstes Profil anlegen" in client.request("/profil")[0]
    verify_old_password_rejected(base, old)
    (workspace / "new-password").write_text(new)
    print("OK: Passwortwechsel vor Profilauswahl erzwungen und Startpasswort danach ungültig")


def after_restart(base, workspace):
    verify_old_password_rejected(base, "1234")
    client = Client(base)
    client.login((workspace / "new-password").read_text())
    client.select_test_profile()
    client.request("/")
    print("OK: Neues Passwort nach Container-Neustart gültig, Bestand nach Profilauswahl erreichbar")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("configure", "first-login", "after-restart"))
    parser.add_argument("workspace", type=Path)
    parser.add_argument("port")
    args = parser.parse_args()
    base = f"http://127.0.0.1:{args.port}"
    if args.step == "configure":
        configure(args.workspace, args.port)
    elif args.step == "first-login":
        first_login(base, args.workspace)
    else:
        after_restart(base, args.workspace)
