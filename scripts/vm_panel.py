"""Cliente del ensayo en la VM desechable. Las credenciales se quedan en la VM."""

import json
import re
import secrets
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ORIGIN = "http://127.0.0.1:8787"
CREDENTIALS = Path("vm-test.json")


def api(route, token, body=None):
    request = Request(
        ORIGIN + "/api/" + route,
        method="POST",
        headers={
            "Origin": ORIGIN,
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
        data=json.dumps(body).encode() if body else b"",
    )
    with urlopen(request, timeout=110) as response:
        return json.load(response)


def register():
    link = re.search(r"8787/#([a-zA-Z0-9_-]+)", Path("startup.log").read_text())[1]
    user = {"name": "operador", "password": secrets.token_urlsafe(24)}
    first = api("register", link, user)["token"]
    assert api("state", first)["role"] == "admin"
    api("logout", first)
    second = api("login", "", user)["token"]
    state = api("state", second)
    assert state["name"] == "operador"
    with CREDENTIALS.open("x") as file:
        json.dump({"user": user, "token": second, "project": state["project"]}, file)
    print("Alta, cierre y nuevo inicio de sesión verificados.")


def reconnect():
    saved = json.loads(CREDENTIALS.read_text())
    try:
        api("state", saved["token"])
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError("El panel ha aceptado una sesión anterior")
    token = api("login", "", saved["user"])["token"]
    state = api("state", token)
    assert state["name"] == "operador" and state["project"] == saved["project"]
    saved["token"] = token
    CREDENTIALS.write_text(json.dumps(saved))
    return token


def exercise(stage):
    token = reconnect()
    if stage == "install":
        state = api("install-armed", token)
        assert state["status"] == "Operativo" and state["auto"] and not state["attempted"]
        print("Servicio instalado con un intento autorizado.")
    elif stage == "reboot":
        for _ in range(45):
            state = api("state", token)
            if state["attempted"] and state["status"] == "Operativo":
                break
            time.sleep(1)
        else:
            raise AssertionError("No se verificó la recuperación después del reinicio")
        with urlopen(f"http://127.0.0.1:{state['port']}/", timeout=5) as response:
            assert response.read(128).strip().decode() == state["project"]
        assert api("fault", token)["status"] == "Detenido"
        print("Sitio recuperado tras reiniciar Ubuntu. Segunda caída inducida.")
    elif stage == "restart":
        time.sleep(10)
        state = api("state", token)
        assert state["attempted"] and state["auto"] and state["status"] == "Detenido"
        assert not api("remove", token)["installed"]
        api("logout", token)
        CREDENTIALS.unlink()
        print("Intento agotado respetado tras reiniciar el panel. Proyecto retirado.")
    else:
        raise ValueError("Etapa desconocida")


if __name__ == "__main__":
    if sys.argv[1] == "register":
        register()
    else:
        exercise(sys.argv[1])
