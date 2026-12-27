# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Instalación opcional del servicio de sistema para el laboratorio Linux."""

import os
import re
import subprocess
import sys
from pathlib import Path

from .accounts import Accounts
from .preflight import check
from .storage import ROOT, JsonStore, locked_directory, state_directory
from .updates import load_nginx

UNIT = "nexus-tfg.service"
TARGET = Path("/etc/systemd/system") / UNIT
SYSTEMCTL = "/usr/bin/systemctl"


def marker(root: Path, uid: int) -> str:
    return f"# NEXUS-TFG v1 uid={uid} repo={root}\n"


def render_unit(root: Path, directory: Path, uid: int, port: int, model: str) -> str:
    # Los campos se escriben como literales, sin escapes ni especificadores de systemd.
    for path in (root, directory):
        if not path.is_absolute() or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(path)):
            raise ValueError("Usa rutas absolutas simples, sin espacios ni caracteres especiales.")
        if ".." in path.parts or path.parts[1] in ("tmp", "run") or path.is_relative_to("/var/tmp"):
            raise ValueError("El servicio requiere rutas persistentes.")
    if uid <= 0 or not 1024 <= port <= 65535:
        raise ValueError("Usuario o puerto no válido.")
    if not re.fullmatch(r"[a-zA-Z0-9_./:-]{0,128}", model):
        raise ValueError("Nombre de modelo no válido para el servicio.")
    return (
        marker(root, uid)
        + f"""[Unit]
Description=NEXUS TFG
Wants=docker.service
After=docker.service
StartLimitIntervalSec=120
StartLimitBurst=3

[Service]
Type=notify
User={uid}
SupplementaryGroups=docker
WorkingDirectory={root}
Environment=DOCKER_HOST=unix:///var/run/docker.sock
Environment=NEXUS_STATE={directory}
Environment=NEXUS_PORT={port}
Environment=NEXUS_MODEL={model}
ExecStart=/usr/bin/python3 -B -E -s -m nexus --service
Restart=on-failure
RestartSec=5
TimeoutStartSec=120
KillMode=mixed
UMask=0077
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateTmp=yes
ProtectSystem=strict
ReadWritePaths={directory}
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
StandardOutput=null

[Install]
WantedBy=multi-user.target
"""
    )


def privileged(*args: str, content: str | None = None) -> str:
    return subprocess.run(
        ["/usr/bin/sudo", "--", *args], input=content, text=True, stdout=subprocess.PIPE, check=True
    ).stdout.strip()


def publish(unit: str) -> None:
    # El enlace exclusivo evita reemplazar una unidad creada mientras se pedía sudo.
    stage = privileged("/usr/bin/mktemp", str(TARGET.parent / ".nexus-tfg.XXXXXXXX"))
    if not re.fullmatch(r"/etc/systemd/system/\.nexus-tfg\.[A-Za-z0-9]{8}", stage):
        raise ValueError("No se pudo preparar la unidad.")
    try:
        privileged("/usr/bin/install", "-m", "0644", "/dev/stdin", stage, content=unit)
        privileged("/usr/bin/ln", "-T", stage, str(TARGET))
    finally:
        privileged("/usr/bin/unlink", stage)


def remove() -> None:
    if (
        TARGET.is_symlink()
        or not TARGET.is_file()
        or TARGET.stat().st_uid != 0
        or not TARGET.read_text().startswith(marker(ROOT, os.getuid()))
    ):
        raise ValueError("No hay una unidad de este repositorio y usuario.")
    privileged(SYSTEMCTL, "disable", "--now", UNIT)
    privileged("/usr/bin/unlink", str(TARGET))
    privileged(SYSTEMCTL, "daemon-reload")


def confirm() -> None:
    if input("¿Continuar con sudo? [s/N] ").strip().lower() not in ("s", "sí", "si"):
        raise SystemExit("Operación cancelada.")


def unit_exists() -> bool:
    if TARGET.exists() or TARGET.is_symlink():
        return True
    # En Ubuntu la consulta filtrada por nombre falla cuando aún no existe la unidad.
    listing = subprocess.check_output(
        [SYSTEMCTL, "list-unit-files", "--type=service", "--no-legend", "--no-pager"], text=True
    )
    return any(line.split()[:1] == [UNIT] for line in listing.splitlines())


def enable() -> None:
    if unit_exists():
        raise ValueError("Ya existe nexus-tfg.service. Revisa su estado con systemctl.")
    if os.getenv("DOCKER_CONTEXT") or os.getenv("DOCKER_HOST") not in (
        None,
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise ValueError("El servicio utiliza el motor local predeterminado de Docker.")
    if not Path("/var/run/docker.sock").is_socket():
        raise ValueError("Falta el socket local de Docker.")
    directory = state_directory().absolute()
    port = int(os.environ.get("NEXUS_PORT", "8787"))
    check(port, directory)
    directory = directory.resolve()
    unit = render_unit(ROOT, directory, os.getuid(), port, os.getenv("NEXUS_MODEL", ""))
    with locked_directory(directory, create=False):
        if not Accounts(directory).users:
            raise ValueError("Completa el alta inicial antes de activar el servicio.")
        JsonStore(directory, recipe=load_nginx(directory)).load(create=False)
    print(f"Servicio para {ROOT} · estado {directory} · puerto local {port}")
    print(
        "El servicio arrancará al iniciar Linux con acceso a Docker, equivalente a controlar el anfitrión."
    )
    print("Solo continúa si confías en el repositorio y en quienes pueden modificarlo.")
    confirm()
    publish(unit)
    try:
        privileged(SYSTEMCTL, "daemon-reload")
        privileged(SYSTEMCTL, "enable", "--now", UNIT)
        privileged(SYSTEMCTL, "is-active", "--quiet", UNIT)
    except (OSError, subprocess.CalledProcessError, KeyboardInterrupt):
        print("Fallo al activar el servicio. Retirando la unidad creada.", file=sys.stderr)
        remove()
        raise
    print(f"NEXUS activo · http://127.0.0.1:{port}/")


def main() -> None:
    if os.getuid() == 0 or not Path("/run/systemd/system").is_dir():
        raise SystemExit("Usa una cuenta ordinaria en un servidor con systemd.")
    try:
        if sys.argv[1:] == ["--enable-service"]:
            enable()
        elif sys.argv[1:] == ["--disable-service"]:
            print(
                "Se detendrá el monitor y se retirará la unidad. El estado y los servicios se conservarán."
            )
            confirm()
            remove()
            print("Unidad retirada. Puedes volver a ejecutar ./install.sh.")
        else:
            raise SystemExit("Opción de servicio desconocida.")
    except (KeyboardInterrupt, EOFError):
        raise SystemExit(
            "Operación interrumpida. Comprueba el estado de nexus-tfg.service."
        ) from None
    except BlockingIOError:
        raise SystemExit("Detén la instancia manual antes de activar el servicio.") from None
    except FileNotFoundError:
        raise SystemExit(
            "Comprueba los requisitos y completa el primer inicio con ./install.sh."
        ) from None
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as error:
        raise SystemExit(f"No se pudo gestionar {UNIT} · {error}") from None


if __name__ == "__main__":
    main()
