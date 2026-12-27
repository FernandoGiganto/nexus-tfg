# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Vinculación local, explícita y sin cambios en Docker para el Nginx anterior."""

import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from .application import OwnershipError, Unavailable
from .compose import Compose
from .domain import Status
from .storage import JsonStore, locked_directory, state_directory


def link(directory: Path) -> None:
    with locked_directory(directory, create=False):
        store = JsonStore(directory)
        state = store.load(create=False)
        if not state.installed or state.resources is not None:
            raise SystemExit("La instalación no requiere vinculación.")
        runtime = Compose(state.project)
        candidate = runtime.legacy_candidate()
        print(
            f"Proyecto · {state.project}\nContenedor · {candidate.container}\nRed · {candidate.network}"
        )
        print("Verifica ambos identificadores en Docker. La recuperación quedará en observación.")
        answer = input("Para vincular, escribe los primeros 12 caracteres del ID del contenedor · ")
        if answer != candidate.container[:12]:
            raise SystemExit("Vinculación cancelada.")
        if runtime.legacy_candidate() != candidate:
            raise OwnershipError
        event = (time.time(), "Recursos anteriores vinculados desde la terminal")
        store.save(
            replace(
                state,
                resources=candidate,
                auto=False,
                status=Status.VERIFYING,
                port=None,
                events=(event, *state.events[:99]),
            )
        )
        print(
            "Proyecto vinculado. Inicia el panel y revisa el sitio antes de autorizar un arranque."
        )


if __name__ == "__main__":
    if os.geteuid() == 0 or not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit("Usa una terminal como propietario del estado.")
    try:
        link(state_directory())
    except (KeyboardInterrupt, EOFError):
        raise SystemExit("Vinculación interrumpida.") from None
    except (OSError, ValueError, KeyError, TypeError, OwnershipError, Unavailable):
        raise SystemExit(
            "No se pudo verificar el proyecto. Revisa la instalación y detén el panel."
        ) from None
