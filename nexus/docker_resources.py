# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Inventario del proyecto y comprobaciones previas sobre identificadores completos."""

import json
import os
import re
import subprocess
from dataclasses import dataclass
from typing import Any

from .application import OwnershipError, Unavailable
from .domain import Resources

PROJECT = "com.docker.compose.project"
INSTANCE = "io.nexus-tfg.instance"


def docker(*args: str, template: str | None = None) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith("COMPOSE_")}
    env["COMPOSE_DISABLE_ENV_FILE"] = "1"
    try:
        result = subprocess.run(
            ["docker", *args],
            input=template,
            text=True,
            capture_output=True,
            timeout=100,
            check=True,
            env=env,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        raise Unavailable from error
    return result.stdout.strip()


def require_local_docker() -> None:
    if os.getenv("DOCKER_CONTEXT") or os.getenv("DOCKER_HOST") not in (
        None,
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise SystemExit("Se requiere el motor Docker local.")
    if docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}") not in (
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise SystemExit("Se requiere el contexto local de Docker.")


def require(condition: bool) -> None:
    if not condition:
        raise OwnershipError


def inspect(kind: str, identifier: str, *fields: str) -> dict[str, Any]:
    # Se solicitan campos concretos para mantener fuera variables de entorno y registros.
    expressions = [f'"{key}":' + "{{json ." + key + "}}" for key in fields]
    fmt = "{" + ",".join(expressions) + "}"
    raw = docker(kind, "inspect", "--format", fmt, identifier)
    try:
        record = json.loads(raw)
    except (ValueError, RecursionError) as error:
        raise OwnershipError from error
    if not isinstance(record, dict):
        raise OwnershipError
    require(record.get("Id") == identifier)
    return record


def identifiers(kind: str, selector: str) -> list[str]:
    flags = ["-a"] if kind == "container" else []
    lines = docker(kind, "ls", *flags, "-q", "--no-trunc", "--filter", selector).splitlines()
    require(all(re.fullmatch(r"[a-f0-9]{64}", line) for line in lines))
    return lines


@dataclass(frozen=True)
class Inventory:
    project: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"nexus-[a-f0-9]{12}", self.project):
            raise ValueError("Nombre de proyecto inválido")

    @property
    def network(self) -> str:
        return self.project + "_default"

    def members(self, kind: str) -> list[str]:
        return identifiers(kind, f"label={PROJECT}={self.project}")

    def check_empty(self) -> None:
        require(not self.members("container") and not self.members("network"))
        require(not identifiers("network", f"name=^{self.network}$"))
        require(not identifiers("container", f"name=^/{self.project}-web-1$"))

    def discover(self, instance: str | None, volume: str | None = None) -> Resources:
        containers = self.members("container")
        networks = self.members("network")
        require(len(containers) == len(networks) == 1)
        return Resources(containers[0], networks[0], instance, volume)

    def labels(self, labels: object, current: Resources) -> None:
        if not isinstance(labels, dict):
            raise OwnershipError
        require(labels.get(PROJECT) == self.project and labels.get(INSTANCE) == current.instance)

    def check_network(self, current: Resources, *, empty: bool = False) -> None:
        require(self.members("network") == [current.network])
        data = inspect("network", current.network, "Id", "Name", "Labels", "Containers", "Driver")
        self.labels(data.get("Labels"), current)
        require(data.get("Name") == self.network and data.get("Driver") == "bridge")
        require(data["Labels"].get("com.docker.compose.network") == "default")
        attached = data.get("Containers")
        if not isinstance(attached, dict):
            raise OwnershipError
        require(not attached or (not empty and set(attached) == {current.container}))

    def container(self, current: Resources) -> dict[str, Any] | None:
        containers = self.members("container")
        if not containers:
            require(not identifiers("container", f"name=^/{self.project}-web-1$"))
            return None
        require(containers == [current.container])
        self.check_network(current)
        data = inspect(
            "container",
            current.container,
            "Id",
            "Config.Labels",
            "Config.Image",
            "Config.User",
            "Config.Cmd",
            "Config.Entrypoint",
            "HostConfig.NetworkMode",
            "HostConfig.Privileged",
            "HostConfig.Memory",
            "HostConfig.PidsLimit",
            "HostConfig.ReadonlyRootfs",
            "HostConfig.PortBindings",
            "HostConfig.Binds",
            "HostConfig.CapDrop",
            "HostConfig.CapAdd",
            "HostConfig.RestartPolicy.Name",
            "HostConfig.SecurityOpt",
            "Mounts",
            "NetworkSettings.Networks",
            "NetworkSettings.Ports",
            "State.Status",
        )
        self.labels(data.get("Config.Labels"), current)
        require(data["Config.Labels"].get("com.docker.compose.service") == "web")
        require(data.get("HostConfig.NetworkMode") == self.network)
        networks = data.get("NetworkSettings.Networks")
        if not isinstance(networks, dict) or set(networks) != {self.network}:
            raise OwnershipError
        endpoint = networks[self.network]
        if not isinstance(endpoint, dict):
            raise OwnershipError
        network_id = endpoint.get("NetworkID")
        # Docker puede omitir el ID del extremo cuando el contenedor está parado.
        if network_id != current.network:
            require(network_id == "" and data.get("State.Status") in ("created", "exited"))
        return data
