"""Casos de uso y contratos de los adaptadores."""

import threading
import time
from dataclasses import replace
from typing import Protocol

from .domain import Action, Observation, State, Status


class Conflict(Exception):
    """La acción no es válida para el estado actual."""


class Unavailable(Exception):
    """Un recurso externo no está disponible."""


class Store(Protocol):
    def load(self) -> State: ...
    def save(self, state: State) -> None: ...


class Runtime(Protocol):
    def install(self) -> None: ...
    def stop(self) -> None: ...
    def start(self) -> None: ...
    def remove(self) -> None: ...
    def probe(self, *, wait: bool) -> Observation: ...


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

    def _check(self, *, wait: bool = False) -> Status:
        observation = self._runtime.probe(wait=wait)
        state = replace(self.state, status=observation.status, port=observation.port)
        if state != self.state:
            self._commit(state, "Prueba funcional · " + state.status.value)
        return state.status

    def monitor(self) -> None:
        self._execute(None)

    def run(self, action: Action) -> None:
        self._execute(action)

    def _execute(self, action: Action | None) -> None:
        with self._lock:
            try:
                if action is None:
                    self._monitor()
                else:
                    self._command(action)
            except Unavailable:
                if self.state.status is not Status.OFFLINE:
                    self._commit(
                        replace(self.state, status=Status.OFFLINE, port=None),
                        "No se pudo completar la operación con Docker",
                    )
                raise

    def _monitor(self) -> None:
        if not self.state.installed:
            return
        self._check()
        if self.state.permits_recovery():
            # Persistir antes de actuar evita duplicar el intento tras un fallo.
            self._commit(replace(self.state, attempted=True), "Regla · intento único de arranque")
            self._runtime.start()
            self._check(wait=True)

    def _command(self, action: Action) -> None:
        state = self.state
        if action in (Action.INSTALL, Action.INSTALL_ARMED) and not state.installed:
            self._commit(state, "Instalación solicitada")
            self._runtime.install()
            self._commit(
                replace(
                    self.state, installed=True, auto=False, attempted=False, status=Status.VERIFYING
                ),
                "Verificando instalación",
            )
            status = self._check(wait=True)
            if action is Action.INSTALL_ARMED:
                if status is Status.HEALTHY:
                    self._commit(
                        replace(self.state, auto=True), "Política inicial · Un arranque automático"
                    )
                else:
                    self._commit(
                        self.state, "Instalación sin verificar · Se mantiene la observación"
                    )
        elif not state.installed:
            raise Conflict
        elif action in (Action.OBSERVE, Action.ARM):
            auto = action is Action.ARM
            self._commit(
                replace(state, auto=auto, attempted=False),
                "Política · " + ("Un arranque automático" if auto else "Solo observar"),
            )
        elif action is Action.FAULT and self._check() is Status.HEALTHY:
            self._commit(self.state, "Ensayo · parada solicitada")
            self._runtime.stop()
            self._check()
        elif action is Action.START and self._check() is Status.STOPPED:
            self._commit(self.state, "Arranque manual")
            self._runtime.start()
            self._check(wait=True)
        elif action is Action.REMOVE:
            self._runtime.remove()
            self._commit(State(state.project, events=state.events), "Proyecto de prueba retirado")
        else:
            raise Conflict
