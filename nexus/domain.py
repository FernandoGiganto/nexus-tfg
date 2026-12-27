# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Reglas de recuperación independientes del motor de contenedores."""

import re
from dataclasses import dataclass
from enum import Enum


class Site(str, Enum):
    FIRST = "web"
    SECOND = "web-2"
    KUMA = "kuma"
    GITEA = "gitea"


class ProfileId(str):
    """Identificador opaco del servidor. El nombre elegido no forma parte de la ruta."""

    def __new__(cls, value: str) -> "ProfileId":
        if not isinstance(value, str) or not re.fullmatch(r"p-[0-9a-f]{24}", value):
            raise ValueError("Identificador de perfil no válido")
        return super().__new__(cls, value)

    @property
    def value(self) -> str:
        return str(self)


ServiceId = Site | ProfileId


def service_id(raw: object) -> ServiceId:
    if not isinstance(raw, str):
        raise ValueError("Servicio no válido")
    return ProfileId(raw) if raw.startswith("p-") else Site(raw)


class Status(str, Enum):
    NEW = "Sin instalar"
    VERIFYING = "Verificando"
    HEALTHY = "Operativo"
    STOPPED = "Detenido"
    MISSING = "Ausente"
    FAILED = "Fallo HTTP"
    DEGRADED = "Degradado"
    OFFLINE = "Sin conexión"
    UNVERIFIED = "Identidad sin verificar"


class Action(str, Enum):
    INSTALL = "install"
    INSTALL_ARMED = "install-armed"
    OBSERVE = "observe"
    ARM = "auto"
    FAULT = "fault"
    START = "start"
    REMOVE = "remove"
    PATCH_ON = "patch-on"
    PATCH_OFF = "patch-off"
    PATCH = "patch"


@dataclass(frozen=True)
class Observation:
    status: Status
    port: int | None = None
    image: str | None = None


@dataclass(frozen=True)
class Resources:
    container: str
    network: str
    instance: str | None
    volume: str | None = None

    def __post_init__(self) -> None:
        for value in (self.container, self.network):
            if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
                raise ValueError("Identificador de recurso inválido")
        if self.volume is not None and (not self.instance or not valid_volume(self.volume)):
            raise ValueError("Identidad del volumen inválida")
        if self.instance is not None and (
            not isinstance(self.instance, str) or not re.fullmatch(r"[a-f0-9]{32}", self.instance)
        ):
            raise ValueError("Identificador de instalación inválido")


def valid_volume(value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value) is not None


@dataclass(frozen=True)
class State:
    project: str
    installed: bool = False
    auto: bool = False
    attempted: bool = False
    status: Status = Status.NEW
    port: int | None = None
    events: tuple[tuple[float, str], ...] = ()
    resources: Resources | None = None
    retained: str | None = None
    image: str | None = None
    patch_auto: bool = False

    def __post_init__(self) -> None:
        if self.retained is not None and (self.installed or not valid_volume(self.retained)):
            raise ValueError("Registro de datos conservados inválido")

    def permits_recovery(self) -> bool:
        return self.installed and self.auto and not self.attempted and self.status is Status.STOPPED
