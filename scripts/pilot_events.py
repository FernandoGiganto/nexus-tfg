# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Observador de arranques del piloto. Solo escucha al contenedor del ensayo."""

import http.client
import json
import re
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import urlencode

from nexus.application import Unavailable
from nexus.docker_resources import docker

SOCKET = "/var/run/docker.sock"
MAX_EVENTS = 64


class LocalEngine(http.client.HTTPConnection):
    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(5)
        self.sock.connect(SOCKET)


class Events:
    def __init__(self, stream: http.client.HTTPResponse, container: str):
        self.stream = stream
        self.container = container

    def read(self) -> list[str]:
        # La retirada no arranca contenedores. Su evento destroy cierra el intervalo
        # incluso en los controles en los que no debe llegar ningún start.
        actions: list[str] = []
        for _ in range(MAX_EVENTS):
            line = self.stream.readline(16384)
            if not line.endswith(b"\n"):
                raise Unavailable
            try:
                entry = json.loads(line)
            except (ValueError, RecursionError) as exc:
                raise Unavailable from exc
            if (
                not isinstance(entry, dict)
                or entry.get("Type") != "container"
                or not isinstance(entry.get("Actor"), dict)
                or entry["Actor"].get("ID") != self.container
                or entry.get("Action") not in ("start", "destroy")
            ):
                raise Unavailable
            actions.append(entry["Action"])
            if actions[-1] == "destroy":
                return actions
        raise Unavailable


@contextmanager
def subscribe(container: str) -> Iterator[Events]:
    if not re.fullmatch("[a-f0-9]{64}", container):
        raise Unavailable
    version = docker("version", "--format", "{{.Server.APIVersion}}")
    if not re.fullmatch(r"1\.[0-9]{2,3}", version):
        raise Unavailable
    filters = {"type": ["container"], "container": [container], "event": ["start", "destroy"]}
    query = urlencode({"filters": json.dumps(filters)})
    client = LocalEngine("localhost", timeout=5)
    try:
        # Esperar las cabeceras antes de iniciar la decisión evita una carrera al suscribirse.
        client.request("GET", f"/v{version}/events?{query}")
        with client.getresponse() as stream:
            if stream.status != 200:
                raise Unavailable
            yield Events(stream, container)
    except http.client.HTTPException as exc:
        raise Unavailable from exc
    finally:
        client.close()
