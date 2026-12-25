import logging
import os
import secrets
import signal
import socket
import sys
import threading
from dataclasses import replace

from .access import Access
from .accounts import Accounts
from .application import Lab, Unavailable
from .compose import Compose
from .domain import Status
from .gateway import Gateway
from .panel_process import serve_panel
from .storage import JsonStore, locked_directory, state_directory


def watch(lab: Lab, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            lab.monitor()
        except (Unavailable, OSError):
            logging.warning("No se pudo completar la comprobación del laboratorio")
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
        store = JsonStore(directory)
        state = store.load(create=not service)
        if state.resources is not None:
            # Un puerto guardado puede pertenecer a otro proceso tras un reinicio.
            state = replace(state, status=Status.VERIFYING, port=None)
        lab = Lab(store, Compose(state.project), state)
        port = int(os.environ.get("NEXUS_PORT", 8787))
        stop = threading.Event()
        worker = threading.Thread(target=watch, args=(lab, stop))

        def ready() -> Gateway:
            token = None if accounts.users else secrets.token_urlsafe(32)
            fragment = f"#{token}" if token else ""
            worker.start()
            if service and notify:
                notify_ready(notify)
            else:
                print(f"Acceso privado · http://127.0.0.1:{port}/{fragment}", flush=True)

            return Gateway(lab, Access(accounts, token), os.getenv("NEXUS_MODEL"))

        try:
            serve_panel(port, ready)
        except KeyboardInterrupt:
            logging.info("Cerrando el panel")
        finally:
            stop.set()
            if worker.ident is not None:
                worker.join()


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--service"]):
        raise SystemExit("Argumentos de inicio desconocidos.")
    main(service=bool(sys.argv[1:]))
