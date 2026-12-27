# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Copias locales de volúmenes retirados y restauración en un perfil sin desplegar."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO

from .application import Conflict, OwnershipError, Unavailable
from .archive_worker import MAX_BYTES, MAX_ENTRIES
from .catalog import GITEA, KUMA
from .docker_resources import docker, inspect, require, require_local_docker
from .domain import ProfileId, ServiceId, service_id
from .panel_process import IMAGE
from .registry import Registry
from .storage import (
    locked_directory,
    private_directory,
    state_directory,
    validate_directory,
    write_private,
)
from .volume import DataVolume

TEMPLATES = {"kuma": KUMA, "gitea": GITEA}
MAX_ARCHIVE = MAX_BYTES + 1024 * MAX_ENTRIES + 10240
WORKER = Path(__file__).with_name("archive_worker.py")


def _verify(volume: DataVolume, key: str, container: str | None) -> None:
    volume.verify(key, container)
    if container is not None:
        record = inspect("container", container, "Id", "State.Status")
        require(record.get("State.Status") == "exited")


def _run(
    volume: DataVolume, key: str, action: str, stream: BinaryIO, container: str | None = None
) -> None:
    require(container is None or action == "pack")
    _verify(volume, key, container)
    mount = f"type=volume,source={volume.name},target=/data,volume-nocopy"
    args = [
        "docker",
        "run",
        "--rm",
        "--quiet",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--log-driver=none",
        "--pids-limit=16",
        "--memory=128m",
    ]
    if action == "init":
        # Solo sobre la raíz de un volumen nuevo y vacío, sin procesar la copia.
        args.extend(
            [
                "--user=0:0",
                "--cap-add=CHOWN",
                "--mount",
                mount,
                IMAGE,
                "python",
                "-I",
                "-c",
                "import os,sys; os.listdir('/data') and sys.exit(1); os.chown('/data',1000,1000)",
            ]
        )
    else:
        require(action in ("pack", "unpack"))
        if action == "pack":
            mount += ",readonly"
        else:
            args.append("-i")
        args.extend(
            [
                "--user=1000:1000",
                "--mount",
                mount,
                IMAGE,
                "python",
                "-I",
                "-B",
                "-c",
                WORKER.read_text(encoding="utf-8"),
                action,
                next(k for k, v in TEMPLATES.items() if v.data_path == volume.target),
            ]
        )
    try:
        subprocess.run(
            args,
            stdin=stream if action == "unpack" else subprocess.DEVNULL,
            stdout=stream if action == "pack" else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=180,
        )
    except subprocess.SubprocessError as error:
        raise Unavailable from error
    _verify(volume, key, container)


def _digest(stream: BinaryIO) -> str:
    if not 0 < os.fstat(stream.fileno()).st_size <= MAX_ARCHIVE:
        raise ValueError("Tamaño de copia inválido")
    stream.seek(0)
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def create(registry: Registry, site: ServiceId) -> str:
    state = registry.labs[site].state
    if state.installed or not state.retained:
        raise Conflict
    return capture(registry, site, state.retained, None)


def capture(registry: Registry, site: ServiceId, key: str, container: str | None) -> str:
    recipe = registry.entries[site].recipe
    state = registry.labs[site].state
    if not recipe.data_path:
        raise Conflict
    template = next((k for k, item in TEMPLATES.items() if recipe.image == item.image), None)
    if template is None:
        raise Conflict
    source = DataVolume(state.project, recipe.data_path)
    root = registry.directory / "backups"
    private_directory(root)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        with (folder / "volume.tar").open("x+b") as output:
            os.fchmod(output.fileno(), 0o600)
            if container is None:
                _run(source, key, "pack", output)
            else:
                _run(source, key, "pack", output, container)
            os.fsync(output.fileno())
            digest = _digest(output)
        manifest = folder / "manifest.json"
        write_private(
            manifest,
            dict(
                version=1,
                created_ns=time.time_ns(),
                site=site.value,
                template=template,
                image=recipe.image,
                memory=recipe.memory_mb,
                processes=recipe.processes,
                check=recipe.extra.key if recipe.extended else "standard",
                sha256=digest,
            ),
        )
        identifier = hashlib.sha256(manifest.read_bytes()).hexdigest()[:32]
        destination = root / identifier
        if destination.exists() or destination.is_symlink():
            raise Conflict
        folder.rename(destination)
    return identifier


def _private_file(path: Path, limit: int) -> BinaryIO:
    metadata = path.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_nlink != 1
        or metadata.st_uid != os.geteuid()
        or metadata.st_mode & 0o077
        or not 0 < metadata.st_size <= limit
    ):
        raise PermissionError
    return path.open("rb")


def _discard(volume: DataVolume, key: str) -> None:
    volume.verify(key, None)
    docker("volume", "rm", volume.name)


def _manifest(root: Path, identifier: str) -> dict[str, Any]:
    if not re.fullmatch("[0-9a-f]{32}", identifier):
        raise ValueError("Identificador de copia inválido")
    folder = root / identifier
    validate_directory(root)
    validate_directory(folder)
    with _private_file(folder / "manifest.json", 4096) as file:
        raw = file.read()
    require(hashlib.sha256(raw).hexdigest()[:32] == identifier)
    data = json.loads(raw)
    if (
        not isinstance(data, dict)
        or set(data)
        != {
            "version",
            "created_ns",
            "site",
            "template",
            "image",
            "memory",
            "processes",
            "check",
            "sha256",
        }
        or type(data["version"]) is not int
        or data["version"] != 1
        or type(data["created_ns"]) is not int
        or not 0 < data["created_ns"] < 2**63
        or not isinstance(data["sha256"], str)
        or not re.fullmatch("[0-9a-f]{64}", data["sha256"])
        or not isinstance(data["template"], str)
    ):
        raise ValueError("Formato de copia inválido")
    site = service_id(data["site"])
    require(isinstance(site, ProfileId) or site.value == data["template"])
    require(data["image"] == TEMPLATES[data["template"]].image)
    return data


@dataclass(frozen=True)
class Copy:
    id: str
    created: int
    size: int


def inventory(registry: Registry, site: ServiceId) -> list[Copy]:
    root = registry.directory / "backups"
    validate_directory(root)
    if not root.exists():
        return []
    copies = []
    for path in root.iterdir():
        if not re.fullmatch("[a-f0-9]{32}", path.name):
            continue
        try:
            meta = _manifest(root, path.name)
            if meta["site"] != site.value or meta["image"] != registry.entries[site].recipe.image:
                continue
            with _private_file(path / "volume.tar", MAX_ARCHIVE) as stream:
                size = os.fstat(stream.fileno()).st_size
            copies.append(Copy(path.name, meta["created_ns"] // 1_000_000, size))
        except (OSError, ValueError, KeyError, OwnershipError, RecursionError):
            continue
    return sorted(copies, key=lambda item: item.created, reverse=True)


def delete_copy(registry: Registry, site: ServiceId, identifier: str) -> None:
    root = registry.directory / "backups"
    meta = _manifest(root, identifier)
    require(meta["site"] == site.value and meta["image"] == registry.entries[site].recipe.image)
    folder = root / identifier
    require({p.name for p in folder.iterdir()} == {"volume.tar", "manifest.json"})
    with _private_file(folder / "volume.tar", MAX_ARCHIVE):
        (folder / "volume.tar").unlink()
    (folder / "manifest.json").unlink()
    folder.rmdir()


def restore(
    registry: Registry, identifier: str, name: str, *, site: ServiceId | None = None
) -> ProfileId:
    root = registry.directory / "backups"
    data = _manifest(root, identifier)
    if site is not None:
        require(data["site"] == site.value and data["image"] == registry.entries[site].recipe.image)
    folder = root / identifier
    recipe = TEMPLATES[data["template"]]
    fields = {k: data[k] for k in ("template", "memory", "processes", "check")}
    fields["name"] = name
    with _private_file(folder / "volume.tar", MAX_ARCHIVE) as source, ExitStack() as cleanup:
        require(_digest(source) == data["sha256"])

        def prepare(project: str) -> str:
            if recipe.data_path is None:
                raise Conflict
            volume = DataVolume(project, recipe.data_path)
            key = volume.prepare(None)
            cleanup.callback(_discard, volume, key)
            _run(volume, key, "init", source)
            _run(volume, key, "unpack", source)
            with tempfile.TemporaryFile(dir=root) as check:
                _run(volume, key, "pack", check)
                require(_digest(check) == data["sha256"])
            return key

        profile = registry.add(fields, restore=prepare)
        cleanup.pop_all()
        return profile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="Servicios retirados con datos y copias locales")
    commands.add_parser("create", help="Copiar un volumen retirado").add_argument("site")
    recover = commands.add_parser("restore", help="Preparar una instancia nueva sin arrancarla")
    recover.add_argument("id")
    recover.add_argument("name")
    args = parser.parse_args()
    if os.geteuid() == 0:
        raise SystemExit("Ejecuta la orden como propietario del estado, sin root.")
    os.umask(0o077)
    directory = state_directory()
    try:
        with locked_directory(directory, create=False):
            registry = Registry(directory, create=False)
            if args.action == "list":
                for site, lab in registry.labs.items():
                    if lab.state.retained:
                        print("Servicio ·", site.value, registry.entries[site].label)
                root = directory / "backups"
                validate_directory(root)
                if root.exists():
                    for path in sorted(root.iterdir()):
                        if (
                            re.fullmatch("[0-9a-f]{32}", path.name)
                            and not path.is_symlink()
                            and path.is_dir()
                        ):
                            try:
                                data = _manifest(root, path.name)
                                date = datetime.fromtimestamp(data["created_ns"] / 1e9)
                                print(
                                    "Copia ·",
                                    path.name,
                                    data["template"],
                                    data["site"],
                                    date.strftime("%Y-%m-%d %H:%M"),
                                )
                            except (OSError, ValueError, KeyError, OwnershipError, RecursionError):
                                print("Revisar copia ·", path.name)
                return
            require_local_docker()
            if args.action == "create":
                print("Copiando el volumen en frío…", flush=True)
                print("Copia privada ·", create(registry, service_id(args.site)))
            else:
                print("Restaurando y verificando los datos…", flush=True)
                print("Perfil preparado sin arrancar ·", restore(registry, args.id, args.name))
    except BlockingIOError:
        raise SystemExit("Detén el panel antes de operar sobre las copias.") from None
    except OwnershipError:
        raise SystemExit(
            "Verificación fallida. Comprueba la copia y la identidad de los volúmenes."
        ) from None
    except Conflict:
        raise SystemExit(
            "Comprueba el servicio retirado, el volumen y el límite de perfiles."
        ) from None
    except Unavailable:
        raise SystemExit(
            "Revisa Docker, espacio disponible, permisos y formatos admitidos."
        ) from None
    except (OSError, ValueError, KeyError, RecursionError):
        raise SystemExit(
            "Revisa el estado, el identificador de copia y el nombre del perfil."
        ) from None


if __name__ == "__main__":
    main()
