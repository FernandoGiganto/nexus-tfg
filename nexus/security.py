# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Vigilancia de boletines de seguridad independiente del monitor de disponibilidad."""

import http.client
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace

from .advisories import VERSION, Notice, fetch
from .application import Unavailable
from .catalog import PREVIOUS_NGINX, Recipe
from .docker_resources import docker

INTERVAL = 900
RETRY = 300


@dataclass(frozen=True)
class Component:
    name: str
    upstream: str
    version: str


@dataclass(frozen=True)
class Bulletin:
    notices: tuple[Notice, ...] = ()
    checked: int | None = None
    failed: bool = False
    due: float = 0


def component(recipe: Recipe, image: str | None) -> Component | None:
    if image == recipe.image:
        return Component(recipe.name, recipe.upstream, recipe.version)
    if image == PREVIOUS_NGINX and recipe.previous == image:
        return Component(recipe.name, recipe.upstream, "1.27.5")
    for reference, version in recipe.older:
        if image == reference:
            return Component(recipe.name, recipe.upstream, version)
    return None


def platform() -> list[Component]:
    items = []
    for name, repo, command in (
        ("Docker Engine", "moby/moby", ("version", "--format", "{{.Server.Version}}")),
        ("Compose", "docker/compose", ("compose", "version", "--short")),
    ):
        try:
            found = re.fullmatch(rf"v?({VERSION})(?:[-+~][a-zA-Z0-9.~+-]+)?", docker(*command))
        except Unavailable:
            found = None
        items.append(Component(name, repo, found[1] if found else ""))
    return items


def notice_summary(notices: tuple[Notice, ...]) -> str:
    pending = sum(n.uncertain for n in notices)
    matches = len(notices) - pending
    parts = []
    if matches:
        noun = "coincidencia" if matches == 1 else "coincidencias"
        parts.append(f"{matches} {noun} por versión")
    if pending:
        parts.append(f"{pending} por verificar")
    if any(n.severity == "critical" for n in notices):
        parts.append("Hay avisos de gravedad crítica")
    return " · ".join(parts)


class SecurityAgent:
    def __init__(self) -> None:
        self._reports: dict[Component, Bulletin] = {}
        self._platform: list[Component] = []
        self._next_platform = 0.0
        self._lock = threading.Lock()

    def check(self, item: Component) -> None:
        with self._lock:
            previous = self._reports.get(item, Bulletin())
        if time.monotonic() < previous.due:
            return
        try:
            notices = tuple(fetch(item.upstream, item.version))
        except (ValueError, RecursionError, OSError, http.client.HTTPException):
            report = replace(previous, failed=True, due=time.monotonic() + RETRY)
            if not previous.failed:
                logging.warning("Seguridad · no se pudieron comprobar los avisos de %s", item.name)
        else:
            report = Bulletin(notices, int(time.time()), False, time.monotonic() + INTERVAL)
            if set(notices) - set(previous.notices):
                logging.warning(
                    "Seguridad · %s %s · %s · Detalles en el panel",
                    item.name,
                    item.version,
                    notice_summary(notices),
                )
        with self._lock:
            self._reports[item] = report

    def watch(self, inventory: Callable[[], set[Component]], stop: threading.Event) -> None:
        while not stop.is_set():
            if time.monotonic() >= self._next_platform:
                versions = platform()
                with self._lock:
                    self._platform = versions
                self._next_platform = time.monotonic() + INTERVAL
            for item in [*inventory(), *self._platform]:
                if stop.is_set():
                    return
                self.check(item)
            stop.wait(10)

    def reports(self, item: Component | None) -> list[dict[str, object]]:
        with self._lock:
            rows: list[dict[str, object]] = []
            for key in ([item] if item else []) + self._platform:
                report = self._reports.get(key, Bulletin())
                rows.append(
                    dict(
                        name=key.name,
                        version=key.version,
                        checked=report.checked,
                        failed=report.failed,
                        notices=[asdict(n) for n in report.notices],
                    )
                )
            return rows
