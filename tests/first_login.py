"""Prüft die verdeckte Einrichtung und den ersten Team-Login."""

import argparse
import os
from pathlib import Path
import pty
from secrets import token_urlsafe
from select import select
import subprocess
import termios

from http_smoke import Client, TEAM_USERNAME


START_PAGE = "/startpasswort-aendern"


def configure(workspace, port):
    password = os.environ.get("INITIAL_TEST_PASSWORD") or token_urlsafe(24)
    script = Path(__file__).resolve().parents[1] / "configure.py"
    master, slave = pty.openpty()
    try:
        with subprocess.Popen(
            ["python3", str(script), "--accept-eula", "--port", port], cwd=workspace,
            stdin=slave, stdout=slave, stderr=slave, start_new_session=True,
        ) as process:
            try:
                for prompt in (b"Startpasswort f", b"Startpasswort wiederholen: "):
                    output = b""
                    while prompt not in output:
                        assert select([master], [], [], 5)[0], "Startpasswort-Abfrage fehlt"
                        output += os.read(master, 4096)
                    assert not termios.tcgetattr(master)[3] & termios.ECHO
                    os.write(master, (password + "\n").encode())
                assert process.wait(timeout=10) == 0
            finally:
                if process.poll() is None:
                    process.kill()
    finally:
        os.close(master)
        os.close(slave)
    env = (workspace / ".env").read_text()
    assert "TEAM_USERNAME=3duser\n" in env and "TEAM_REQUIRE_PASSWORD_CHANGE=true\n" in env
    assert "TEAM_PASSWORD_HASH='scrypt:" in env
    assert not (workspace / ".secrets/team-passwort").exists()
    (workspace / "initial-password").write_text(password)
    print("OK: 3duser eingerichtet, Startpasswort verdeckt zweimal abgefragt und als Hash gespeichert")


def verify_old_password_rejected(base, old):
    client = Client(base)
    client.request("/anmelden", 401, {
        "username": TEAM_USERNAME, "password": old, "csrf": client.csrf("/anmelden"),
    })


def first_login(base, workspace):
    old = (workspace / "initial-password").read_text()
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
    verify_old_password_rejected(base, (workspace / "initial-password").read_text())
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
