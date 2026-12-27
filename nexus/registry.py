# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Instancias del catálogo y perfiles locales. El canal del panel serializa las altas y bajas."""

import json
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from .application import Conflict, Lab, Runtime, SecurityPatch
from .catalog import CATALOG, NGINX, Recipe, label
from .compose import Compose
from .domain import ProfileId, ServiceId, Site, State, Status
from .storage import JsonStore, write_private
from .updates import load_nginx

MAX_PROFILES = 12
NAME = re.compile(r"[A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ]+(?:[ _-][A-Za-z0-9ÁÉÍÓÚÜÑáéíóúüñ]+)*")


@dataclass(frozen=True)
class Entry:
    label: str
    recipe: Recipe


def defaults(nginx: Recipe = NGINX) -> dict[ServiceId, Entry]:
    return {
        site: Entry(label(site), nginx if recipe == NGINX else recipe)
        for site, recipe in CATALOG.items()
    }


def security_patch(recipe: Recipe) -> SecurityPatch | None:
    if recipe.persistent or not recipe.previous:
        return None

    def candidate() -> tuple[str, Runtime]:
        project = "nexus-" + secrets.token_hex(6)
        return project, Compose(project, recipe)

    return SecurityPatch(
        recipe.previous, recipe.image, candidate, tuple(ref for ref, _ in recipe.older)
    )


def _identifiers(state: State) -> set[str]:
    identifiers = {state.project}
    if state.resources:
        identifiers.update((state.resources.container, state.resources.network))
        if state.resources.instance:
            identifiers.add(state.resources.instance)
        if state.resources.volume:
            identifiers.add(state.resources.volume)
    if state.retained:
        identifiers.add(state.retained)
    return identifiers


class Registry:
    def __init__(self, directory: Path, *, create: bool):
        self.directory = directory
        self.file = directory / "profiles.json"
        self.entries = defaults(load_nginx(directory))
        self.templates = {
            site.value: self.entries[site].recipe for site in Site if site is not Site.SECOND
        }
        self.profiles: dict[ProfileId, dict[str, object]] = {}
        self.labs: dict[ServiceId, Lab] = {}
        self.on_add: Callable[[ServiceId, Lab], None] | None = None
        self.on_remove: Callable[[ServiceId], None] | None = None
        if self.file.is_symlink():
            raise ValueError("Registro de perfiles inválido")
        if self.file.exists():
            records = json.loads(self.file.read_text())
            if not isinstance(records, dict) or len(records) > MAX_PROFILES:
                raise ValueError("Registro de perfiles inválido")
            for key, fields in records.items():
                profile = ProfileId(key)
                self.entries[profile] = self._entry(fields)
                self.profiles[profile] = fields
        for site, entry in self.entries.items():
            # En instalaciones antiguas solamente existía state.json.
            initialize = isinstance(site, Site) and (create or site is not Site.FIRST)
            self.labs[site] = self._open(site, entry.recipe, initialize)

    def _open(
        self,
        site: ServiceId,
        recipe: Recipe,
        create: bool,
        restore: Callable[[str], str] | None = None,
    ) -> Lab:
        store = JsonStore(self.directory, site, recipe)
        if (
            create
            and isinstance(site, ProfileId)
            and (store.file.exists() or store.file.is_symlink())
        ):
            raise ValueError("El perfil ya tiene estado")
        state = (
            State("nexus-" + secrets.token_hex(6))
            if restore is not None
            else store.load(create=create)
        )
        ids = _identifiers(state)
        if any(ids & _identifiers(lab.state) for lab in self.labs.values()):
            raise ValueError("Dos servicios comparten un proyecto o recurso")
        if restore is not None:
            if not (create and isinstance(site, ProfileId) and recipe.persistent):
                raise Conflict
            key = restore(state.project)
            if any(key in _identifiers(lab.state) for lab in self.labs.values()):
                raise Conflict
            state = replace(
                state,
                retained=key,
                events=((time.time(), "Copia verificada · volumen restaurado"),),
            )
            store.save(state)
        if state.resources:
            state = replace(state, status=Status.VERIFYING, port=None)
        return Lab(store, Compose(state.project, recipe), state, security_patch(recipe))

    def name_available(self, name: str) -> bool:
        return (
            len(name) <= 18
            and NAME.fullmatch(name) is not None
            and all(
                name.casefold() not in (entry.label.casefold(), entry.recipe.name.casefold())
                for entry in self.entries.values()
            )
        )

    def _entry(self, fields: object) -> Entry:
        if not isinstance(fields, dict) or set(fields) - {"check"} != {
            "name",
            "template",
            "memory",
            "processes",
        }:
            raise ValueError("Datos del perfil inválidos")
        name, template = fields["name"], fields["template"]
        if (
            not isinstance(name, str)
            or not self.name_available(name)
            or not isinstance(template, str)
            or template not in self.templates
        ):
            raise ValueError("Nombre o plantilla inválidos")
        base = self.templates[template]
        check = fields.get("check", "standard")
        if check not in ("standard", base.extra.key):
            raise ValueError("Prueba funcional inválida")
        memory, processes = fields["memory"], fields["processes"]
        if (
            type(memory) is not int
            or not base.memory_mb <= memory <= 4 * base.memory_mb
            or type(processes) is not int
            or not base.processes <= processes <= 4 * base.processes
        ):
            raise ValueError("Límites inválidos")
        return Entry(
            name, replace(base, memory_mb=memory, processes=processes, extended=check != "standard")
        )

    def add(
        self, fields: dict[str, object], *, restore: Callable[[str], str] | None = None
    ) -> ProfileId:
        if len(self.profiles) >= MAX_PROFILES:
            raise Conflict
        entry = self._entry(fields)
        profile = ProfileId("p-" + secrets.token_hex(12))
        if profile in self.entries:
            raise Conflict
        lab = self._open(profile, entry.recipe, True, restore)
        profiles = {**self.profiles, profile: fields.copy()}
        try:
            write_private(self.file, profiles)
        except OSError:
            JsonStore(self.directory, profile, entry.recipe).file.unlink(missing_ok=True)
            raise
        self.profiles = profiles
        self.entries[profile] = entry
        self.labs[profile] = lab
        if self.on_add:
            self.on_add(profile, lab)
        return profile

    def removable(self, site: ServiceId) -> bool:
        if not isinstance(site, ProfileId) or site not in self.profiles:
            return False
        state = self.labs[site].state
        return not (state.installed or state.resources or state.retained)

    def discard(self, profile: ProfileId) -> None:
        if not self.removable(profile):
            raise Conflict
        profiles = self.profiles.copy()
        del profiles[profile]
        write_private(self.file, profiles)
        self.profiles = profiles
        if self.on_remove:
            self.on_remove(profile)
        del self.labs[profile]
        del self.entries[profile]
