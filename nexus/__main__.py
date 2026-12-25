import fcntl
import logging
import os
import secrets
import threading
from pathlib import Path

from .api import panel
from .application import Lab, Unavailable
from .compose import Compose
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
    os.umask(0o077)
    private_directory(directory)
    with (directory / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        store = JsonStore(directory)
        state = store.load()
        lab = Lab(store, Compose(state.project), state)
        port = int(os.environ.get("NEXUS_PORT", 8787))
        token = secrets.token_urlsafe(32)
        with panel(lab, token, port) as server:
            stop = threading.Event()
            worker = threading.Thread(target=watch, args=(lab, stop))
            worker.start()
            print(f"Acceso privado · http://127.0.0.1:{port}/#{token}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                logging.info("Cerrando el panel")
            finally:
                stop.set()
                worker.join()


if __name__ == "__main__":
    main()
