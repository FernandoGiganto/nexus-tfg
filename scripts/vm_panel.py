# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Cliente del ensayo en la VM desechable. Las credenciales se quedan en la VM."""

import json
import re
import secrets
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ORIGIN = "http://127.0.0.1:8787"
SECOND = "services/web-2/"
CREDENTIALS = Path("vm-test.json")


def registration_link(log: str) -> str:
    match = re.search(r"8787/#([a-zA-Z0-9_-]+)", Path(log).read_text())
    if not match:
        raise RuntimeError("Enlace de alta ausente")
    return match[1]


def api(route: str, token: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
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
        result = json.load(response)
        if not isinstance(result, dict):
            raise RuntimeError("Respuesta inesperada")
        return result


def register() -> None:
    link = registration_link("startup.log")
    user = {"name": "operador", "password": secrets.token_urlsafe(24)}
    first = api("register", link, user)["token"]
    assert api("state", first)["role"] == "admin"
    api("logout", first)
    second = api("login", "", user)["token"]
    state = api("state", second)
    assert state["name"] == "operador"
    other = api(SECOND + "state", second)
    assert other["project"] != state["project"]
    profile = api(
        "profiles",
        second,
        dict(name="Biblioteca", template="web", memory=96, processes=48, check="not-found"),
    )
    assert not profile["installed"]
    with CREDENTIALS.open("x") as file:
        json.dump(
            {
                "user": user,
                "token": second,
                "project": state["project"],
                "other": other["project"],
                "profile": profile["site"],
                "instance": profile["project"],
            },
            file,
        )
    print("Alta, cierre y nuevo inicio de sesión verificados.")


def reconnect() -> str:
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
    assert api(SECOND + "state", token)["project"] == saved["other"]
    profile = api("services/" + saved["profile"] + "/state", token)
    assert profile["project"] == saved["instance"] and not profile["installed"]
    assert profile["plan"]["check"] == "Contenido y 404"
    assert profile["plan"]["memory"] == 96 and profile["plan"]["processes"] == 48
    saved["token"] = token
    CREDENTIALS.write_text(json.dumps(saved))
    assert isinstance(token, str)
    return token


def exercise(stage: str) -> None:
    token = reconnect()
    if stage == "install":
        before = api(SECOND + "state", token)
        result = api(SECOND + "chat", token, {"mode": "local", "message": "Instalar"})
        after = api(SECOND + "state", token)
        for key in ("plan", "installed", "events", "project", "auto"):
            assert result["review"][key] == before[key] == after[key]
        print("Plan por chat idéntico al del panel. Sin cambios antes de confirmar.")
        state = api("install-armed", token)
        assert state["status"] == "Operativo" and state["auto"] and not state["attempted"]
        other = api(SECOND + "install", token)
        assert other["status"] == "Operativo" and not other["auto"]
        assert other["port"] != state["port"]
        print("Dos sitios operativos. Solo el primero tiene permiso de recuperación.")
    elif stage == "reboot":
        for _ in range(45):
            state = api("state", token)
            other = api(SECOND + "state", token)
            if (
                state["attempted"]
                and state["status"] == "Operativo"
                and other["status"] == "Detenido"
            ):
                break
            time.sleep(1)
        else:
            raise AssertionError("No se verificó la recuperación después del reinicio")
        with urlopen(f"http://127.0.0.1:{state['port']}/", timeout=5) as response:
            assert response.read(128).strip().decode() == state["project"]
        assert not other["auto"] and not other["attempted"] and not other["port"]
        print("Tras reiniciar Ubuntu solo se ha recuperado el sitio autorizado.")
        assert api("fault", token)["status"] == "Detenido"
        print("Sitio recuperado tras reiniciar Ubuntu. Segunda caída inducida.")
    elif stage == "restart":
        time.sleep(10)
        state = api("state", token)
        assert state["attempted"] and state["auto"] and state["status"] == "Detenido"
        other = api(SECOND + "state", token)
        assert other["status"] == "Detenido" and not other["attempted"]
        assert not api("remove", token)["installed"]
        remaining = api(SECOND + "state", token)
        assert remaining["events"] == other["events"] and remaining["status"] == "Detenido"
        restarted = api(SECOND + "start", token)
        assert restarted["status"] == "Operativo"
        with urlopen(f"http://127.0.0.1:{restarted['port']}/", timeout=5) as response:
            assert response.read(128).strip().decode() == other["project"]
        assert not api(SECOND + "remove", token)["installed"]
        key = json.loads(CREDENTIALS.read_text())["profile"]
        result = api("profiles/delete", token, dict(id=key))
        assert not any(row["id"] == key for row in result["sites"])
        print("Perfil conservado sin desplegar tras reiniciar Ubuntu y el panel. Baja verificada.")
        api("logout", token)
        CREDENTIALS.unlink()
        print("Intento agotado respetado tras reiniciar el panel. Ambos proyectos retirados.")
    else:
        raise ValueError("Etapa desconocida")


if __name__ == "__main__":
    if sys.argv[1] == "enroll":
        link = registration_link("setup.log")
        credentials = dict(name="operador", password=secrets.token_urlsafe(24))
        assert api("register", link, credentials) == {"registered": True}
        CREDENTIALS.write_text(json.dumps(credentials))
    elif sys.argv[1] == "enrolled":
        token = api("login", "", json.loads(CREDENTIALS.read_text()))["token"]
        assert api("overview", token)["role"] == "admin"
        CREDENTIALS.unlink()
    elif sys.argv[1] == "register":
        register()
    else:
        exercise(sys.argv[1])
