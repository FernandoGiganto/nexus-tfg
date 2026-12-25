import fcntl
import logging
import os
import secrets
import signal
import threading
from pathlib import Path

from .access import Access
from .accounts import Accounts
from .application import Lab, Unavailable
from .compose import Compose
from .gateway import Gateway
from .panel_process import serve_panel
from .storage import JsonStore, private_directory

ROOT = Path(__file__).resolve().parent.parent


def watch(lab: Lab, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            lab.monitor()
        except (Unavailable, OSError):
            logging.warning("No se pudo completar la comprobación del laboratorio")
        stop.wait(8)


def main() -> None:
    directory = Path(os.environ.get("NEXUS_STATE", ROOT / ".state"))
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    os.umask(0o077)
    private_directory(directory)
    if directory.resolve().is_relative_to((ROOT / "web").resolve()):
        raise PermissionError("El estado no puede almacenarse en los recursos web")
    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        accounts = Accounts(directory)
        store = JsonStore(directory)
        state = store.load()
        lab = Lab(store, Compose(state.project), state)
        port = int(os.environ.get("NEXUS_PORT", 8787))
        stop = threading.Event()
        worker = threading.Thread(target=watch, args=(lab, stop))

        def ready() -> Gateway:
            token = None if accounts.users else secrets.token_urlsafe(32)
            fragment = f"#{token}" if token else ""
            worker.start()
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
    main()
