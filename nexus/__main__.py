# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import logging
import os
import secrets
import signal
import socket
import sys
import threading
from pathlib import Path

from .access import LINK_SECONDS, Access
from .accounts import Accounts
from .application import Lab, Unavailable
from .domain import ServiceId
from .gateway import Gateway
from .panel_process import serve_panel
from .registry import Registry
from .registry import security_patch as security_patch
from .security import Component, SecurityAgent, component
from .storage import locked_directory, state_directory
from .tailnet import connection


def open_labs(directory: Path, *, create: bool) -> dict[ServiceId, Lab]:
    return Registry(directory, create=create).labs


def watch(site: ServiceId, lab: Lab, stop: threading.Event) -> None:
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


def main(*, service: bool = False, registration_only: bool = False) -> None:
    verbose = service or os.getenv("NEXUS_VERBOSE") == "1"
    if not verbose:
        logging.basicConfig(format="  !  %(message)s")
    directory = state_directory()
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    os.umask(0o077)
    notify = os.environ.pop("NOTIFY_SOCKET", None)
    if service and not notify:
        raise SystemExit("El modo de servicio requiere systemd.")
    with locked_directory(directory, create=not service):
        accounts = Accounts(directory)
        if registration_only and (service or accounts.users):
            raise SystemExit("El alta inicial requiere una instalación sin cuentas.")
        if service and not accounts.users:
            raise SystemExit("Falta el administrador. Realiza el alta en la terminal.")
        registry = Registry(directory, create=not service)
        labs = registry.labs
        port = int(os.environ.get("NEXUS_PORT", 8787))
        stop = threading.Event()
        workers: dict[ServiceId, tuple[threading.Event, threading.Thread]] = {}

        def supervise(site: ServiceId, lab: Lab) -> None:
            done = threading.Event()
            worker = threading.Thread(target=watch, args=(site, lab, done))
            worker.start()
            workers[site] = (done, worker)

        def retire(site: ServiceId) -> None:
            done, worker = workers.pop(site)
            done.set()
            worker.join()

        registry.on_add = supervise
        registry.on_remove = retire
        security = SecurityAgent()

        def inventory() -> set[Component]:
            items = set()
            for site, lab in labs.copy().items():
                entry = registry.entries.get(site)
                if entry is None:
                    continue
                state = lab.state
                item = component(entry.recipe, state.image)
                if state.installed and item:
                    items.add(item)
            return items

        def ready() -> Gateway:
            token = None if accounts.users else secrets.token_urlsafe(32)
            fragment = f"#{token}" if token else ""
            if not registration_only:
                for site, lab in labs.items():
                    supervise(site, lab)
                threading.Thread(target=security.watch, args=(inventory, stop), daemon=True).start()
            if service and notify:
                notify_ready(notify)
            else:
                if remote:
                    print(
                        f"\n  Tailscale · https://{remote.identity.host}/"
                        "\n  Conecta Tailscale en el dispositivo donde abras el enlace."
                        "\n  En WSL, conecta también Windows. Si falla el nombre, revisa MagicDNS."
                    )
                    if token:
                        print("  Primero crea tu cuenta desde el enlace local.")
                if token:
                    print(
                        f"\n  Alta de administrador · Un solo uso · {LINK_SECONDS // 60} min"
                        "\n  No compartas el enlace ni lo incluyas en capturas."
                    )
                local = f"http://127.0.0.1:{port}/"
                hint = (
                    "Tras el alta, confirma el arranque en esta terminal."
                    if registration_only
                    else "Ctrl+C para detener NEXUS."
                )
                print(
                    f"\n  Acceso privado\n  {local}{fragment}\n\n  {hint}\n",
                    flush=True,
                )

            return Gateway(
                labs,
                Access(accounts, token),
                os.getenv("NEXUS_MODEL"),
                security,
                registry,
                registration_only=registration_only,
            )

        try:
            with connection(directory, port, first=not accounts.users, service=service) as remote:
                if not service:
                    print("  ›  Iniciando el panel…", flush=True)
                serve_panel(port, ready, verbose=verbose, remote=remote)
        except KeyboardInterrupt:
            if registration_only:
                raise SystemExit("Alta interrumpida.") from None
            logging.info("Cerrando el panel")
        finally:
            stop.set()
            for done, _ in workers.values():
                done.set()
            for _, worker in workers.values():
                worker.join()


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--service"], ["--registration-only"]):
        raise SystemExit("Argumentos de inicio desconocidos.")
    main(
        service=sys.argv[1:] == ["--service"],
        registration_only=sys.argv[1:] == ["--registration-only"],
    )
