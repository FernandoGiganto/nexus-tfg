# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Planes de copia por instancia. Solo el canal del administrador puede confirmarlos."""

import secrets
import threading
import time
from dataclasses import asdict, dataclass, field

from . import backup
from .application import Conflict, OwnershipError, Unavailable
from .domain import ServiceId, State, Status
from .registry import MAX_PROFILES, Registry

MAX_COPIES = 12


@dataclass(frozen=True)
class Plan:
    site: ServiceId
    snapshot: State
    operation: str
    identifier: str
    auth: str = field(repr=False)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24), repr=False)
    deadline: float = field(default_factory=lambda: time.monotonic() + 120)


def can_capture(state: State) -> bool:
    if state.status is Status.UNVERIFIED:
        return False
    if state.installed:
        return state.status in (Status.HEALTHY, Status.STOPPED) and bool(
            state.resources and state.resources.volume
        )
    return bool(state.retained)


class BackupAgent:
    """El canal serializa las solicitudes. El trabajo lento se ejecuta en otro hilo."""

    def __init__(self, registry: Registry):
        self.registry = registry
        self.pending: Plan | None = None
        self.worker: threading.Thread | None = None
        self.site: ServiceId | None = None
        self.result: dict[str, object] = {}

    def wait(self) -> None:
        if self.worker:
            self.worker.join()

    def busy(self, site: ServiceId | None = None) -> bool:
        return bool(self.worker and self.worker.is_alive() and (site is None or site == self.site))

    def summary(self, site: ServiceId) -> dict[str, object]:
        try:
            copies = backup.inventory(self.registry, site)
        except OSError:
            return dict(
                items=[],
                can_create=False,
                full=False,
                busy=self.busy(),
                running=self.busy(site),
                result={"error": "No se puede consultar el directorio de copias."},
            )
        return dict(
            items=[asdict(item) for item in copies[:MAX_COPIES]],
            can_create=can_capture(self.registry.labs[site].state) and len(copies) < MAX_COPIES,
            full=len(copies) >= MAX_COPIES,
            busy=self.busy(),
            running=self.busy(site),
            result=self.result if self.site == site else {},
        )

    def request(self, site: ServiceId, auth: str, fields: object) -> dict[str, object]:
        if not isinstance(fields, dict):
            raise ValueError
        if not self.registry.entries[site].recipe.persistent or self.busy():
            raise Conflict
        if "confirm" in fields:
            self._confirm(site, auth, fields)
            return {"accepted": True}
        operation = fields.get("operation")
        if operation not in ("create", "restore", "delete"):
            raise ValueError
        state = self.registry.labs[site].state
        copies = backup.inventory(self.registry, site)
        identifier = ""
        if operation == "create":
            if set(fields) != {"operation"}:
                raise ValueError
            if not can_capture(state) or len(copies) >= MAX_COPIES:
                raise Conflict
        else:
            if set(fields) != {"operation", "id"} or not isinstance(fields["id"], str):
                raise ValueError
            identifier = fields["id"]
            if not any(item.id == identifier for item in copies):
                raise Conflict
            if operation == "restore" and len(self.registry.profiles) >= MAX_PROFILES:
                raise Conflict
        plan = Plan(site, state, operation, identifier, auth)
        self.pending = plan
        return dict(
            site=site.value,
            token=plan.token,
            operation=operation,
            pause=operation == "create" and state.status is Status.HEALTHY,
        )

    def _confirm(self, site: ServiceId, auth: str, fields: dict[str, object]) -> None:
        plan = self.pending
        token = fields["confirm"]
        if (
            not plan
            or plan.site != site
            or not isinstance(token, str)
            or not token.isascii()
            or not secrets.compare_digest(plan.auth, auth)
            or not secrets.compare_digest(plan.token, token)
            or time.monotonic() >= plan.deadline
            or plan.snapshot is not self.registry.labs[site].state
        ):
            raise Conflict
        if set(fields) != ({"confirm", "name"} if plan.operation == "restore" else {"confirm"}):
            raise ValueError
        name = fields.get("name", "")
        if not isinstance(name, str):
            raise ValueError
        if plan.operation == "restore" and not self.registry.name_available(name):
            raise ValueError
        self.pending = None
        self.site = site
        self.result = {"operation": plan.operation}
        self.worker = threading.Thread(target=self._execute, args=(plan, name), name="nexus-backup")
        self.worker.start()

    def _execute(self, plan: Plan, name: str) -> None:
        site = plan.site
        try:
            if plan.operation == "create":
                self.registry.labs[site].backup(
                    plan.snapshot,
                    lambda key, container: backup.capture(self.registry, site, key, container),
                )
                self.result = {"message": "Copia creada."}
            elif plan.operation == "restore":
                profile = backup.restore(self.registry, plan.identifier, name, site=site)
                self.result = {
                    "message": "Copia verificada. Perfil sin arrancar.",
                    "profile": profile.value,
                }
            else:
                backup.delete_copy(self.registry, site, plan.identifier)
                self.result = {"message": "Copia eliminada."}
        except OwnershipError:
            self.result = {
                "error": "No se pudo verificar la copia o el volumen. Revisa el estado del servicio."
            }
        except (ValueError, KeyError, Conflict, Unavailable, OSError, RecursionError):
            self.result = {
                "error": "Operación incompleta. Revisa las copias y el estado del servicio."
            }
