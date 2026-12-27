# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Arranque del frontal HTTP desechable y canal privado de entrada y salida."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from .tailnet import Remote

if TYPE_CHECKING:
    from .gateway import Gateway

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e"


def command(port: int, *, verbose: bool = False, remote: Remote | None = None) -> list[str]:
    if not 1024 <= port <= 65535:
        raise ValueError("Puerto del panel fuera del intervalo 1024–65535")
    network = (
        [
            f"--network=container:{remote.container}",
            f"--env=NEXUS_HTTPS_HOST={remote.identity.host}",
        ]
        if remote
        else ["--network=bridge", f"--publish=127.0.0.1:{port}:8787"]
    )
    return [
        "docker",
        "run",
        *([] if verbose else ["--quiet"]),
        "--rm",
        "-i",
        "--init",
        "--log-driver=none",
        "--user=65532:65532",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        "--memory=128m",
        "--pids-limit=48",
        *network,
        f"--env=NEXUS_PORT={port}",
        f"--mount=type=bind,src={ROOT / 'web'},dst=/app/web,readonly",
        f"--mount=type=bind,src={ROOT / 'nexus/api.py'},dst=/app/api.py,readonly",
        IMAGE,
        "python",
        "-I",
        "-B",
        "-u",
        "/app/api.py",
    ]


def serve_panel(
    port: int, ready: Callable[[], Gateway], *, verbose: bool = False, remote: Remote | None = None
) -> None:
    with subprocess.Popen(
        command(port, verbose=verbose, remote=remote),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        start_new_session=True,
    ) as process:
        assert process.stdin and process.stdout
        try:
            if process.stdout.readline(32) != b"ready\n":
                raise RuntimeError("No se pudo iniciar el panel aislado")
            gateway = ready()
            gateway.serve(process.stdout, process.stdin)
            if gateway.registration_only and gateway.registered and process.wait(timeout=10) == 0:
                return
            raise RuntimeError("Se cerró el canal del panel")
        finally:
            # Docker reenvía SIGTERM al proceso init del contenedor.
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
