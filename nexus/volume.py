# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Volumen local de la aplicación. Solo se crea en el primer despliegue y se conserva al retirar."""

import json
import secrets
from dataclasses import dataclass

from .application import OwnershipError
from .docker_resources import PROJECT, docker, identifiers, require
from .domain import valid_volume

VOLUME_KEY = "io.nexus-tfg.volume"


@dataclass(frozen=True)
class DataVolume:
    project: str
    target: str

    @property
    def name(self) -> str:
        return self.project + "_data"

    def prepare(self, retained: str | None) -> str:
        if retained is None:
            require(not self._exists())
            retained = secrets.token_hex(16)
            docker(
                "volume",
                "create",
                "--driver",
                "local",
                "--label",
                f"{PROJECT}={self.project}",
                "--label",
                f"{VOLUME_KEY}={retained}",
                self.name,
            )
        self.verify(retained, None)
        return retained

    def _exists(self) -> bool:
        return (
            self.name
            in docker("volume", "ls", "-q", "--filter", f"name=^{self.name}$").splitlines()
        )

    def verify(self, key: str | None, container: str | None) -> None:
        require(valid_volume(key) and self._exists())
        raw = docker(
            "volume",
            "inspect",
            "--format",
            "{{json .Name}} {{json .Driver}} {{json .Options}} {{json .Labels}}",
            self.name,
        )
        try:
            name, driver, options, labels = map(json.loads, raw.split(" ", 3))
        except (ValueError, RecursionError) as error:
            raise OwnershipError from error
        require(name == self.name and driver == "local" and options in (None, {}))
        require(
            isinstance(labels, dict)
            and labels.get(PROJECT) == self.project
            and labels.get(VOLUME_KEY) == key
        )
        users = identifiers("container", f"volume={self.name}")
        require(users == ([container] if container else []))

    def check_mount(self, mounts: object, binds: object) -> None:
        # Compose puede reflejar el volumen también en HostConfig.Binds.
        require(binds in (None, [], [f"{self.name}:{self.target}:rw"]))
        if not isinstance(mounts, list) or len(mounts) != 1 or not isinstance(mounts[0], dict):
            raise OwnershipError
        mount = mounts[0]
        require(
            mount.get("Type") == "volume"
            and mount.get("Name") == self.name
            and mount.get("Destination") == self.target
            and mount.get("RW") is True
            and mount.get("Driver") == "local"
        )
