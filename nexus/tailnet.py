# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Nodo privado de NEXUS. No reutiliza el cliente ni las rutas del anfitrión."""

import json
import logging
import os
import re
import secrets
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from .application import Unavailable
from .docker_resources import docker
from .storage import private_directory, write_private

# Imagen oficial, CLI 1.104.7. El panel no recibe las claves de este contenedor.
IMAGE = (
    "tailscale/tailscale@sha256:72c1e19e0aedca96b8533bbb0b4368564410ff20b17e53b804eb6c1f04a31be4"
)
SOCKET = "/tmp/ts.sock"
TARGET = "http://127.0.0.1:443"
LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"


@dataclass(frozen=True)
class Identity:
    host: str
    node: str

    def __post_init__(self) -> None:
        if not (
            isinstance(self.host, str)
            and re.fullmatch(rf"{LABEL}\.{LABEL}\.ts\.net", self.host)
            and isinstance(self.node, str)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", self.node)
        ):
            raise ValueError("Identidad de Tailscale no válida.")


@dataclass(frozen=True)
class Remote:
    container: str
    identity: Identity

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[a-f0-9]{64}", self.container):
            raise ValueError("Contenedor de Tailscale no válido.")


def create_command(keys: Path, port: int) -> list[str]:
    if not keys.is_absolute() or any(c in str(keys) for c in ',\n\r"') or not 1024 <= port <= 65535:
        raise ValueError("Ruta o puerto de Tailscale no válido.")
    return [
        "create",
        "--init",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--log-driver=none",
        "--pids-limit=96",
        "--memory=192m",
        f"--user={os.getuid()}:{os.getgid()}",
        "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
        f"--mount=type=bind,src={keys},dst=/var/lib/tailscale",
        "--network=bridge",
        # El proxy y Serve usan el mismo número de puerto en redes distintas.
        "--sysctl=net.ipv4.ip_unprivileged_port_start=443",
        f"--publish=127.0.0.1:{port}:8787",
        "--entrypoint=/usr/local/bin/tailscaled",
        IMAGE,
        "--tun=userspace-networking",
        f"--socket={SOCKET}",
        "--statedir=/var/lib/tailscale",
        "--no-logs-no-support",
    ]


def _cli(cid: str, *args: str) -> list[str]:
    return ["exec", cid, "tailscale", f"--socket={SOCKET}", *args]


def _interactive(cid: str, *args: str) -> None:
    # La URL de autorización se queda en la terminal del operador.
    subprocess.run(
        ["docker", *_cli(cid, *args)],
        stdin=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        check=True,
        timeout=300,
    )


def _identity(cid: str, interactive: bool, previous: Identity | None) -> Identity:
    for _ in range(20):
        try:
            status = json.loads(docker(*_cli(cid, "status", "--json")))
        except Unavailable:
            time.sleep(0.5)
            continue
        if status["BackendState"] == "Running":
            return Identity(status["Self"]["DNSName"].removesuffix("."), status["Self"]["ID"])
        if status["BackendState"] in ("NeedsLogin", "Stopped") and interactive:
            name = previous.host.split(".")[0] if previous else "nexus-" + secrets.token_hex(4)
            print(
                f"  ›  Abre el siguiente enlace y autoriza {name} en 4 minutos."
                "\n     Si aparece «Needs approval», usa Machines → … → Approve."
                "\n     Mantén abierta la terminal. No compartas el enlace.",
                flush=True,
            )
            _interactive(
                cid,
                "up",
                "--accept-dns=false",
                "--accept-routes=false",
                f"--hostname={name}",
                "--timeout=4m",
            )
            interactive = False
        else:
            time.sleep(0.5)
    raise Unavailable


def _serve(cid: str, host: str, interactive: bool) -> None:
    def configuration() -> object:
        return json.loads(docker(*_cli(cid, "serve", "status", "--json")))

    config = configuration()
    if config == {} and interactive:
        print("  ›  Autoriza HTTPS si se solicita. Deja Funnel desactivado.", flush=True)
        _interactive(cid, "serve", "--bg", "--https=443", TARGET)
        config = configuration()
    # Rechazar cualquier otro destino, puerto, servicio o permiso de Funnel.
    if not any(
        config
        == {
            "TCP": {"443": {"HTTPS": True}},
            "Web": {f"{host}:443": {"Handlers": {"/": {"Proxy": target}}}},
        }
        for target in (TARGET, TARGET + "/")
    ):
        raise ValueError("Configuración de Serve inesperada.")


def _connect(directory: Path, port: int, interactive: bool, previous: Identity | None) -> Remote:
    keys = directory / "tailscale"
    if previous and not keys.is_dir():
        raise ValueError("Falta la identidad local.")
    private_directory(keys)
    cid = docker(*create_command(keys.absolute(), port))
    if not re.fullmatch(r"[a-f0-9]{64}", cid):
        raise ValueError("No se pudo identificar el contenedor.")
    try:
        if docker("start", cid) != cid:
            raise Unavailable
        identity = _identity(cid, interactive, previous)
        if previous and identity != previous:
            raise ValueError("Ha cambiado la identidad.")
        _serve(cid, identity.host, interactive)
        if not previous:
            write_private(directory / "remote.json", asdict(identity))
        return Remote(cid, identity)
    except BaseException:
        _remove(cid)
        raise


def _remove(cid: str) -> None:
    try:
        if docker("rm", "--force", cid) != cid:
            raise Unavailable
    except Unavailable as exc:
        raise RuntimeError(f"No se pudo retirar el nodo de NEXUS. Revisa Docker · {cid}") from exc


def _settings(file: Path, mode: str, first: bool, interactive: bool) -> bool:
    if file.exists():
        return True
    if not interactive:
        if mode == "tailscale":
            raise ValueError("El alta requiere una terminal.")
        return False
    if mode == "tailscale" or first:
        print(
            "\n  Tailscale · Acceso HTTPS solo al panel desde tu red privada."
            "\n  Se registrará un nodo. El certificado hará público su nombre DNS."
            "\n  Revisa quién tiene acceso en tu red. NEXUS seguirá pidiendo contraseña."
        )
        return input("  ?  ¿Activar Tailscale? [s/N] ").strip().lower() in ("s", "sí", "si")
    return False


@contextmanager
def connection(
    directory: Path, port: int, *, first: bool, service: bool
) -> Iterator[Remote | None]:
    file = directory / "remote.json"
    mode = "auto" if service else os.getenv("NEXUS_REMOTE", "auto")
    interactive = not service and sys.stdin.isatty() and sys.stdout.isatty()
    if mode == "local":
        try:
            file.unlink(missing_ok=True)
        except OSError as exc:
            raise SystemExit(
                "No se pudo desactivar Tailscale. Revisa el directorio de estado."
            ) from exc
        yield None
        return

    remote = None
    try:
        if _settings(file, mode, first, interactive):
            previous = Identity(**json.loads(file.read_text())) if file.exists() else None
            if interactive:
                print("  ›  Conectando el nodo privado…", flush=True)
            allow_setup = interactive and (previous is None or mode == "tailscale")
            remote = _connect(directory, port, allow_setup, previous)
    except (
        OSError,
        EOFError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        Unavailable,
        subprocess.SubprocessError,
    ):
        logging.warning(
            "Tailscale no disponible · Solo acceso local. Revisa el nodo y ejecuta ./install.sh --tailscale."
        )
    try:
        yield remote
    finally:
        if remote:
            _remove(remote.container)
