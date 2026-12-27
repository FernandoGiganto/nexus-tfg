# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Comprobaciones locales sin crear estado ni descargar imágenes."""

import os
import socket
from pathlib import Path

from .storage import check_location, state_directory, validate_directory


def check(port: int, directory: Path) -> None:
    if not 1024 <= port <= 65535:
        raise ValueError("El puerto debe estar entre 1024 y 65535.")
    check_location(directory)
    validate_directory(directory)
    with socket.socket() as sock:
        try:
            # El frontal anterior puede dejar conexiones en TIME_WAIT al cerrar.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", port))
            sock.listen(1)
        except OSError as error:
            raise ValueError(
                f"No se puede reservar el puerto {port}. Revisa NEXUS_PORT."
            ) from error


def main() -> None:
    try:
        port = int(os.environ.get("NEXUS_PORT", "8787"))
        check(port, state_directory())
    except (ValueError, OSError) as error:
        raise SystemExit(f"Preparación interrumpida · {error}") from error
    print(f"Puerto local {port} disponible. Ruta de estado válida.")


if __name__ == "__main__":
    main()
