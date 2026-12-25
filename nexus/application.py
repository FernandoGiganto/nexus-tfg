"""Casos de uso y contratos de los adaptadores."""

import threading
import time
from dataclasses import dataclass, field, replace
from typing import Protocol

from .domain import Action, Observation, Resources, State, Status


class Conflict(Exception):
    """La acción no es válida para el estado actual."""


class Unavailable(Exception):
    """Un recurso externo no está disponible."""


class OwnershipError(Conflict):
    """La identidad de los recursos no permite realizar la operación."""


@dataclass(frozen=True)
class FirstLogin:
    username: str
    password: str = field(repr=False)


class Store(Protocol):
    def load(self) -> State: ...
    def save(self, state: State) -> None: ...


class Runtime(Protocol):
    def create(self, retained: str | None) -> Resources: ...
    def provision(self, resources: Resources) -> FirstLogin | None: ...
    def stop(self, resources: Resources) -> None: ...
    def start(self, resources: Resources) -> None: ...
    def remove(self, resources: Resources) -> None: ...
    def probe(self, resources: Resources, *, wait: bool) -> Observation: ...


class Lab:
    def __init__(self, store: Store, runtime: Runtime, state: State):
        self._store = store
        self._runtime = runtime
        self._state = state
        self._lock = threading.Lock()

    @property
    def state(self) -> State:
        return self._state

    def _commit(self, state: State, message: str) -> None:
        events = ((time.time(), message), *state.events[:99])
        updated = replace(state, events=events)
        self._store.save(updated)
        self._state = updated

    def _resources(self) -> Resources:
        if self.state.resources is None:
            raise OwnershipError
        return self.state.resources

    def _check(self, *, wait: bool = False) -> Status:
        observation = self._runtime.probe(self._resources(), wait=wait)
        state = replace(self.state, status=observation.status, port=observation.port)
        if state != self.state:
            self._commit(state, "Prueba funcional · " + state.status.value)
        return state.status

    def monitor(self) -> None:
        self._execute(None)

    def run(self, action: Action) -> FirstLogin | None:
        return self._execute(action)

    def _execute(self, action: Action | None) -> FirstLogin | None:
        with self._lock:
            try:
                if action is None:
                    self._monitor()
                else:
                    return self._command(action)
            except OwnershipError:
                blocked = replace(self.state, status=Status.UNVERIFIED, auto=False, port=None)
                if self.state != blocked:
                    self._commit(blocked, "Identidad sin verificar · intervención bloqueada")
                if action is not None:
                    raise
            except Unavailable:
                if self.state.status is not Status.OFFLINE:
                    self._commit(
                        replace(self.state, status=Status.OFFLINE, port=None),
                        "No se pudo completar la operación con Docker",
                    )
                raise

        return None

    def _monitor(self) -> None:
        if not self.state.installed:
            return
        self._check()
        if self.state.permits_recovery():
            # Persistir antes de actuar evita duplicar el intento tras un fallo.
            self._commit(replace(self.state, attempted=True), "Regla · intento único de arranque")
            self._runtime.start(self._resources())
            self._check(wait=True)

    def _command(self, action: Action) -> FirstLogin | None:
        state = self.state
        if action in (Action.INSTALL, Action.INSTALL_ARMED) and not state.installed:
            self._commit(state, "Instalación solicitada")
            resources = self._runtime.create(state.retained)
            self._commit(
                replace(
                    self.state,
                    installed=True,
                    auto=False,
                    attempted=False,
                    status=Status.VERIFYING,
                    resources=resources,
                    retained=None,
                ),
                "Recursos registrados · verificando instalación",
            )
            self._runtime.start(resources)
            status = self._check(wait=True)
            login = None
            if status is Status.HEALTHY and state.retained is None:
                login = self._runtime.provision(resources)
            if action is Action.INSTALL_ARMED:
                if status is Status.HEALTHY:
                    self._commit(
                        replace(self.state, auto=True), "Política inicial · Un arranque automático"
                    )
                else:
                    self._commit(
                        self.state, "Instalación sin verificar · Se mantiene la observación"
                    )
            return login
        elif not state.installed:
            raise Conflict
        elif action in (Action.OBSERVE, Action.ARM):
            auto = action is Action.ARM
            if auto:
                if self._check() is Status.MISSING:
                    raise Conflict
                state = self.state
            self._commit(
                replace(state, auto=auto, attempted=False),
                "Política · " + ("Un arranque automático" if auto else "Solo observar"),
            )
        elif action is Action.FAULT and self._check() is Status.HEALTHY:
            self._commit(self.state, "Ensayo · parada solicitada")
            self._runtime.stop(self._resources())
            self._check()
        elif action is Action.START and self._check() is Status.STOPPED:
            self._commit(self.state, "Arranque manual")
            self._runtime.start(self._resources())
            self._check(wait=True)
        elif action is Action.REMOVE:
            resources = self._resources()
            self._runtime.remove(resources)
            message = (
                "Servicio retirado · datos conservados"
                if resources.volume
                else "Proyecto de prueba retirado"
            )
            self._commit(
                State(state.project, events=state.events, retained=resources.volume), message
            )
        else:
            raise Conflict
        return None
