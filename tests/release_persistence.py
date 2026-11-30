"""Vergleicht Beispieldaten vor und nach einem Compose-Image-Wechsel."""

import argparse
from base64 import b64decode
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import Request
from uuid import uuid4

from colors_and_team_password import check_preserved, seed, sign_in
from http_smoke import Client


PROFILE = "Release-Prüfung"
IMAGE = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgaPgPAAIDAYAkYfWXAAAAAElFTkSuQmCC")


def upload_design(client):
    page, _ = client.request("/einstellungen")
    fields = dict(re.findall(r'type="color" name="([^"]+)" value="([^"]+)"', page))
    fields.update(
        csrf=client.csrf("/einstellungen"),
        revision=re.search(r'name="revision" value="([0-9a-f]+)"', page)[1],
        light_accent="#155c80",
        font="georgia",
        size="large",
        background_light_choice="upload",
        background_dark_choice="upload",
    )
    boundary = uuid4().hex
    parts = [
        f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        for name, value in fields.items()
    ]
    for name in ("background_light", "background_dark", "logo_light", "logo_dark"):
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="fixture.png"\r\n'
            "Content-Type: image/png\r\n\r\n".encode() + IMAGE + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode())
    request = Request(
        client.base + "/einstellungen", data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        response = client.opener.open(request, timeout=15)
    except HTTPError as error:
        response = error
    with response:
        assert response.code == 303 and response.headers["Location"] == "/einstellungen", response.code


def design_state(client):
    page, _ = client.request("/einstellungen")
    paths = sorted(set(re.findall(r"/design-bilder/[a-f0-9]{32}\.webp", page)))
    assert len(paths) == 4
    assets = {}
    for path in paths:
        with client.opener.open(client.base + path, timeout=15) as response:
            assert response.headers.get_content_type() == "image/webp"
            assets[path] = sha256(response.read()).hexdigest()
    css, _ = client.request("/design.css")
    assert "--design-family: Georgia" in css and "--design-size: 112.5%" in css and "#155c80" in css
    return {"css": css, "assets": assets}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("seed", "check"))
    parser.add_argument("base_url")
    parser.add_argument("password_file", type=Path)
    parser.add_argument("state_file", type=Path)
    args = parser.parse_args()
    password = args.password_file.read_text().strip()
    if args.phase == "seed":
        client = sign_in(args.base_url, password)
        profile = client.create_employee(PROFILE)
        client.select_employee(profile)
        variant = seed(client)
        upload_design(client)
        args.state_file.write_text(json.dumps({"profile": profile, "variant": variant, "design": design_state(client)}))
        print("OK: Profil, Variante, Buchung, Einstellungen und vier Uploads angelegt")
    else:
        state = json.loads(args.state_file.read_text())
        client = Client(args.base_url)
        client.login(password)
        client.select_employee(state["profile"])
        assert f"Aktives Profil: {PROFILE}" in client.request("/")[0]
        check_preserved(client, state["variant"])
        assert PROFILE in client.request(state["variant"]["detail"])[0]
        assert design_state(client) == state["design"]
        print("OK: Profil, Bestand, Buchung, Einstellungen und Upload-Dateien erhalten")


if __name__ == "__main__":
    main()
