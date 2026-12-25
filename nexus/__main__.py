import logging
import os
import secrets
import signal
import socket
import sys
import threading
from dataclasses import replace
from pathlib import Path

from .access import Access
from .accounts import Accounts
from .application import Lab, Runtime, SecurityPatch, Unavailable
from .catalog import CATALOG, Recipe
from .compose import Compose
from .domain import Site, Status
from .gateway import Gateway
from .panel_process import serve_panel
from .security import Component, SecurityAgent, component
from .storage import JsonStore, locked_directory, state_directory


def security_patch(recipe: Recipe) -> SecurityPatch | None:
    if recipe.persistent or not recipe.previous:
        return None

    def candidate() -> tuple[str, Runtime]:
        project = "nexus-" + secrets.token_hex(6)
        return project, Compose(project, recipe)

    return SecurityPatch(recipe.previous, recipe.image, candidate)


def open_labs(directory: Path, *, create: bool) -> dict[Site, Lab]:
    """Valida el conjunto completo antes de iniciar cualquier supervisor."""
    labs: dict[Site, Lab] = {}
    seen: set[str] = set()
    for site in Site:
        store = JsonStore(directory, site)
        # Una instalación anterior solo tiene state.json, incluso bajo systemd.
        state = store.load(create=create or site is not Site.FIRST)
        identifiers = {state.project}
        if state.resources is not None:
            identifiers.update((state.resources.container, state.resources.network))
            if state.resources.instance is not None:
                identifiers.add(state.resources.instance)
            state = replace(state, status=Status.VERIFYING, port=None)
        if seen.intersection(identifiers):
            raise ValueError("Dos servicios comparten un proyecto o recurso")
        seen.update(identifiers)
        recipe = CATALOG[site]
        labs[site] = Lab(store, Compose(state.project, recipe), state, security_patch(recipe))
    return labs


def watch(site: Site, lab: Lab, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            lab.monitor()
        except (Unavailable, OSError):
            logging.warning("No se pudo completar la comprobación de %s", site.value)
        stop.wait(8)


def notify_ready(address: str) -> None:
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
        channel.connect("\0" + address[1:] if address.startswith("@") else address)
        channel.sendall(b"READY=1")


def main(*, service: bool = False) -> None:
    directory = state_directory()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    os.umask(0o077)
    notify = os.environ.pop("NOTIFY_SOCKET", None)
    if service and not notify:
        raise SystemExit("El modo de servicio requiere systemd.")
    with locked_directory(directory, create=not service):
        accounts = Accounts(directory)
        if service and not accounts.users:
            raise SystemExit("Falta el administrador. Realiza el alta en la terminal.")
        labs = open_labs(directory, create=not service)
        port = int(os.environ.get("NEXUS_PORT", 8787))
        stop = threading.Event()
        workers = [
            threading.Thread(target=watch, args=(site, lab, stop)) for site, lab in labs.items()
        ]

        security = SecurityAgent()

        def inventory() -> set[Component]:
            items = set()
            for site, lab in labs.items():
                state = lab.state
                item = component(CATALOG[site], state.image)
                if state.installed and item:
                    items.add(item)
            return items

        def ready() -> Gateway:
            token = None if accounts.users else secrets.token_urlsafe(32)
            fragment = f"#{token}" if token else ""
            for worker in workers:
                worker.start()
            threading.Thread(target=security.watch, args=(inventory, stop), daemon=True).start()
            if service and notify:
                notify_ready(notify)
            else:
                print(f"Acceso privado · http://127.0.0.1:{port}/{fragment}", flush=True)

            return Gateway(labs, Access(accounts, token), os.getenv("NEXUS_MODEL"), security)

        try:
            serve_panel(port, ready)
        except KeyboardInterrupt:
            logging.info("Cerrando el panel")
        finally:
            stop.set()
            for worker in workers:
                if worker.ident is not None:
                    worker.join()


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--service"]):
        raise SystemExit("Argumentos de inicio desconocidos.")
    main(service=bool(sys.argv[1:]))
