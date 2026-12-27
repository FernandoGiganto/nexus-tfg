# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Restablecimiento local del administrador con el panel detenido."""

import getpass
import os
import sys
import warnings
from pathlib import Path

from .accounts import Accounts, Role
from .storage import locked_directory, state_directory


def recover(directory: Path) -> None:
    with locked_directory(directory, create=False):
        metadata = (directory / "accounts.json").stat()
        if metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
            raise PermissionError
        accounts = Accounts(directory)
        admin = next(name for name, user in accounts.users.items() if user.role is Role.ADMIN)
        print(f"Estado local · {directory.resolve()}")
        if input(f"Escribe {admin} para restablecer su contraseña · ") != admin:
            raise SystemExit("Nombre incorrecto. Operación cancelada.")
        with warnings.catch_warnings():
            # getpass puede recurrir a una lectura con eco si falla el control de la terminal.
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Nueva contraseña (15 a 128 caracteres) · ")
            if password != getpass.getpass("Repite la contraseña · "):
                raise SystemExit("Las contraseñas no coinciden. Operación cancelada.")
        try:
            accounts.reset_admin(admin, password)
        except ValueError as error:
            raise SystemExit("Elige una contraseña válida y distinta de la anterior.") from error


def main() -> None:
    if len(sys.argv) != 1 or os.geteuid() == 0 or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit(
            "Usa ./install.sh --reset-admin en una terminal como propietario del estado."
        )
    os.umask(0o077)
    try:
        recover(state_directory())
    except BlockingIOError:
        raise SystemExit(
            "El estado está en uso. Detén NEXUS antes de restablecer el acceso."
        ) from None
    except FileNotFoundError:
        raise SystemExit(
            "Falta la instalación o la cuenta inicial. Comprueba NEXUS_STATE."
        ) from None
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        raise SystemExit("Operación cancelada en la terminal.") from None
    except (OSError, ValueError, RecursionError):
        raise SystemExit("Revisa la ruta, los permisos y el formato de las cuentas.") from None
    print("Contraseña actualizada. Inicia NEXUS con el mismo directorio de estado.")


if __name__ == "__main__":
    main()
