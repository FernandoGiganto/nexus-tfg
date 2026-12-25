"""Comprobaciones locales sin crear estado ni descargar imágenes."""

import os
import socket
from pathlib import Path

from .storage import validate_directory

ROOT = Path(__file__).resolve().parent.parent


def check(port: int, directory: Path) -> None:
    if not 1024 <= port <= 65535:
        raise ValueError("El puerto debe estar entre 1024 y 65535.")
    if directory.resolve().is_relative_to((ROOT / "web").resolve()):
        raise ValueError("El directorio de estado debe estar fuera de web/.")
    validate_directory(directory)
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as error:
            raise ValueError(
                f"No se puede reservar el puerto {port}. Revisa NEXUS_PORT."
            ) from error


def main() -> None:
    try:
        port = int(os.environ.get("NEXUS_PORT", "8787"))
        check(port, Path(os.environ.get("NEXUS_STATE", ROOT / ".state")))
    except (ValueError, OSError) as error:
        raise SystemExit(f"Preparación interrumpida · {error}") from error
    print(f"Puerto local {port} disponible. Ruta de estado válida.")


if __name__ == "__main__":
    main()
