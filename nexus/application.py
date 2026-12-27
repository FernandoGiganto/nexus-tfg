# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Casos de uso y contratos de los adaptadores."""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from .decisions import Advice, Facts, Verdict, authorize, rules
from .domain import Action, Observation, Resources, State, Status
from .maintenance import PatchAdvice, PatchFacts, PatchVerdict, authorize_patch, patch_rules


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


@dataclass(frozen=True)
class SecurityPatch:
    previous: str
    target: str
    candidate: Callable[[], tuple[str, Runtime]]
    older: tuple[str, ...] = ()

    def applicable(self, image: str | None) -> bool:
        return image != self.target and (image == self.previous or image in self.older)


class Lab:
    def __init__(
        self, store: Store, runtime: Runtime, state: State, patch: SecurityPatch | None = None
    ):
        self._patch = patch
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
        state = replace(
            self.state, status=observation.status, port=observation.port, image=observation.image
        )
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
                self._block()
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
        facts = self.patch_facts(self.state)
        if self._patch and authorize_patch(facts, patch_rules(facts)) is PatchVerdict.ALLOW:
            try:
                self._apply_patch(self._patch)
            except OwnershipError:
                raise
            except Conflict:
                # El fallo ya está registrado y el reintento automático desarmado.
                return
        elif self.state.status is Status.STOPPED:
            advice = rules(Facts.from_state(self.state))
            if authorize(self.state, advice) is Verdict.ALLOW:
                self._recover("Regla")

    def consider(self, snapshot: State, advice: Advice, record: Callable[[Verdict], None]) -> None:
        """Un ciclo del piloto. Nunca se conserva el bloqueo durante la consulta al modelo."""
        with self._lock:
            try:
                if self.state is snapshot and snapshot.installed:
                    self._check()
                verdict = authorize(self.state, advice) if self.state is snapshot else Verdict.STALE
                record(verdict)
                if verdict is Verdict.ALLOW:
                    self._recover("Piloto")
            except OwnershipError:
                self._block()
                raise

    def patch_facts(self, state: State) -> PatchFacts:
        applicable = (
            state.installed
            and state.resources is not None
            and state.resources.volume is None
            and self._patch is not None
            and self._patch.applicable(state.image)
        )
        return PatchFacts(state.status, applicable, state.patch_auto)

    def consider_patch(
        self, snapshot: State, advice: PatchAdvice, record: Callable[[PatchVerdict], None]
    ) -> None:
        """El piloto consulta fuera del bloqueo y solo autoriza sobre la misma revisión."""
        with self._lock:
            try:
                if self.state is snapshot and snapshot.installed:
                    self._check()
                verdict = (
                    authorize_patch(self.patch_facts(self.state), advice)
                    if self.state is snapshot
                    else PatchVerdict.STALE
                )
                record(verdict)
                if verdict is PatchVerdict.ALLOW and self._patch is not None:
                    self._apply_patch(self._patch)
            except OwnershipError:
                self._block()
                raise

    def backup(self, snapshot: State, capture: Callable[[str, str | None], str]) -> str:
        """Pausa exclusiva de una instancia. La copia nunca consume el permiso de recuperación."""
        with self._lock:
            if self.state is not snapshot:
                raise Conflict
            try:
                if not snapshot.installed:
                    if not snapshot.retained:
                        raise Conflict
                    identifier = capture(snapshot.retained, None)
                else:
                    identifier = self._backup_installed(snapshot, capture)
                self._commit(self.state, "Copia de seguridad creada")
                return identifier
            except OwnershipError:
                self._block()
                raise
            except (Conflict, Unavailable, OSError, ValueError):
                self._commit(self.state, "Copia · operación incompleta")
                raise

    def _backup_installed(self, snapshot: State, capture: Callable[[str, str | None], str]) -> str:
        resources = self._resources()
        if not resources.volume or snapshot.status not in (Status.HEALTHY, Status.STOPPED):
            raise Conflict
        self._check()
        if self.state is not snapshot:
            raise Conflict
        if snapshot.status is Status.STOPPED:
            return capture(resources.volume, resources.container)

        # Si el proceso termina durante la pausa, se conserva la observación manual.
        self._commit(replace(snapshot, auto=False), "Copia · pausa autorizada")
        self._runtime.stop(resources)
        if self._check() is not Status.STOPPED:
            raise Conflict
        try:
            identifier = capture(resources.volume, resources.container)
        except OwnershipError:
            raise
        except (Unavailable, OSError, ValueError, Conflict):
            self._resume_backup(resources, snapshot.auto)
            raise
        self._resume_backup(resources, snapshot.auto)
        return identifier

    def _resume_backup(self, resources: Resources, auto: bool) -> None:
        if self._check() is not Status.STOPPED:
            raise Conflict
        self._runtime.start(resources)
        if self._check(wait=True) is not Status.HEALTHY:
            raise Unavailable
        self._commit(replace(self.state, auto=auto), "Copia · servicio operativo")

    def _block(self) -> None:
        blocked = replace(
            self.state, status=Status.UNVERIFIED, auto=False, patch_auto=False, port=None
        )
        if self.state != blocked:
            self._commit(blocked, "Identidad sin verificar · intervención bloqueada")

    def _recover(self, source: str) -> None:
        resources = self._resources()
        # Persistir antes de actuar evita duplicar el intento tras un fallo.
        self._commit(replace(self.state, attempted=True), source + " · intento único de arranque")
        self._runtime.start(resources)
        self._check(wait=True)

    def _apply_patch(self, patch: SecurityPatch) -> None:
        # El original sigue disponible hasta validar y persistir la sustitución.
        old = self.state
        original = self._resources()
        if original.volume or old.status is not Status.HEALTHY or not patch.applicable(old.image):
            raise Conflict
        project, candidate = patch.candidate()
        if project == old.project:
            raise Conflict
        self._commit(replace(old, patch_auto=False), f"Parche · preparando {project}")
        created = None
        try:
            created = candidate.create(None)
            candidate.start(created)
            result = candidate.probe(created, wait=True)
            if (
                result.status is not Status.HEALTHY
                or result.image != patch.target
                or not result.port
            ):
                raise Unavailable
            if self._check() is not Status.HEALTHY or self.state.image != old.image:
                raise Unavailable
            self._commit(
                replace(
                    self.state,
                    project=project,
                    resources=created,
                    image=result.image,
                    port=result.port,
                    patch_auto=old.patch_auto,
                ),
                f"Parche verificado · {patch.target.split('@')[0]} · anterior {old.project}",
            )
        except (Unavailable, Conflict, OSError) as error:
            if created:
                try:
                    candidate.remove(created)
                except (Unavailable, Conflict, OSError):
                    self._commit(self.state, f"Parche cancelado · revisar candidato {project}")
                    raise Conflict from error
            self._commit(self.state, f"Parche cancelado · se conserva {old.project}")
            if isinstance(error, OwnershipError):
                raise
            raise Conflict from error
        previous = self._runtime
        self._runtime = candidate
        try:
            previous.remove(original)
        except (Unavailable, Conflict, OSError):
            self._commit(
                replace(self.state, patch_auto=False),
                f"Parche activo · revisar anterior {old.project}",
            )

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
        elif action in (Action.PATCH_ON, Action.PATCH_OFF, Action.PATCH):
            if not self._patch or self._resources().volume:
                raise Conflict
            if action is Action.PATCH_OFF:
                self._commit(replace(state, patch_auto=False), "Parches automáticos desactivados")
            elif self._check() is not Status.HEALTHY:
                raise Conflict
            elif action is Action.PATCH_ON:
                self._commit(
                    replace(self.state, patch_auto=True), "Parches del catálogo autorizados"
                )
            else:
                self._apply_patch(self._patch)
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
