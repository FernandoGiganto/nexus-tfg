"""Reglas de recuperación independientes del motor de contenedores."""

from dataclasses import dataclass
from enum import Enum


class Status(str, Enum):
    NEW = "Sin instalar"
    VERIFYING = "Verificando"
    HEALTHY = "Operativo"
    STOPPED = "Detenido"
    MISSING = "Ausente"
    FAILED = "Fallo HTTP"
    OFFLINE = "Sin conexión"


class Action(str, Enum):
    INSTALL = "install"
    INSTALL_ARMED = "install-armed"
    OBSERVE = "observe"
    ARM = "auto"
    FAULT = "fault"
    START = "start"
    REMOVE = "remove"


@dataclass(frozen=True)
class Observation:
    status: Status
    port: int | None = None


@dataclass(frozen=True)
class State:
    project: str
    installed: bool = False
    auto: bool = False
    attempted: bool = False
    status: Status = Status.NEW
    port: int | None = None
    events: tuple[tuple[float, str], ...] = ()

    def permits_recovery(self) -> bool:
        return self.installed and self.auto and not self.attempted and self.status is Status.STOPPED
