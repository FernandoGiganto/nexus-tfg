# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Frontera de confianza del ejecutor. Valida la sesión y el contrato de cada ruta."""

import json
from dataclasses import asdict
from typing import IO

from .access import Access, Throttled
from .accounts import Role
from .advisor import diagnose
from .agents import copy_intent
from .application import Conflict, Lab, OwnershipError, Unavailable
from .assistant import answer, copy_request, recovery_summary
from .backup_agent import BackupAgent
from .catalog import GITEA
from .domain import Action, ProfileId, ServiceId, Site, Status, service_id
from .registry import MAX_PROFILES, Registry, defaults
from .security import SecurityAgent, component
from .structured import InvalidResponse

MAX_FRAME = 4096
Reply = tuple[int, dict[str, object]]


class Gateway:
    def __init__(
        self,
        labs: dict[ServiceId, Lab],
        access: Access,
        model: str | None,
        security: SecurityAgent | None = None,
        registry: Registry | None = None,
        *,
        registration_only: bool = False,
    ):
        self.registration_only = registration_only
        self.registered = False
        self.labs = labs
        self.access = access
        self.model = model
        self.security = security
        self.registry = registry
        self.backups = BackupAgent(registry) if registry else None
        self.entries = registry.entries if registry else defaults()

    def dispatch(self, frame: bytes) -> Reply:
        if len(frame) > MAX_FRAME:
            return 400, {}
        try:
            request = json.loads(frame)
        except (ValueError, RecursionError):
            return 400, {}
        if not isinstance(request, list) or len(request) not in (2, 3):
            return 400, {}
        path, auth = request[:2]
        if not isinstance(path, str) or not isinstance(auth, str) or not auth.isascii():
            return 400, {}
        if self.registration_only and (
            path != "/api/register" or len(request) != 3 or self.registered
        ):
            return 403, {}
        try:
            if len(request) == 3:
                if path in ("/api/profiles", "/api/profiles/delete"):
                    return self._profile(path, auth, request[2])
                if path.endswith("/copies"):
                    return self._copies(path, auth, request[2])
                if path.endswith("/chat"):
                    return self._chat(path, auth, request[2])
                return self._account(path, auth, request[2])
            return self._command(path, auth)
        except Throttled:
            return 429, {}
        except (ValueError, UnicodeError):
            return 400, {}
        except (Unavailable, OSError):
            return 503, {}

    def _assigned(self, site: ServiceId) -> bool:
        return any(user.site == site for user in self.access.accounts.users.values())

    def _profile(self, path: str, auth: str, fields: object) -> Reply:
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        if identity[1] is not Role.ADMIN:
            return 403, {}
        if self.registry is None:
            return 404, {}
        if self.backups and self.backups.busy():
            return 409, {}
        if not isinstance(fields, dict):
            return 400, {}
        try:
            if path == "/api/profiles":
                site: ServiceId = self.registry.add(fields)
            else:
                if set(fields) != {"id"}:
                    return 400, {}
                profile = ProfileId(fields["id"])
                if self._assigned(profile):
                    return 409, {}
                self.registry.discard(profile)
                site = Site.FIRST
            return 200, self._snapshot(site, *identity)
        except Conflict:
            return 409, {}

    def _copies(self, path: str, auth: str, fields: object) -> Reply:
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        if identity[1] is not Role.ADMIN:
            return 403, {}
        match path.split("/"):
            case ["", "api", "services", key, "copies"]:
                site = service_id(key)
            case _:
                return 404, {}
        if not self.backups or site not in self.labs:
            return 404, {}
        try:
            result = self.backups.request(site, auth, fields)
            return (202 if result.get("accepted") else 200), result
        except Conflict:
            return 409, {}

    def _chat(self, path: str, auth: str, fields: object) -> Reply:
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        if identity[1] is not Role.ADMIN:
            return 403, {}
        match path.split("/"):
            case ["", "api", "services", key, "chat"]:
                try:
                    site = service_id(key)
                except ValueError:
                    return 404, {}
            case _:
                return 404, {}
        if site not in self.labs:
            return 404, {}
        if not isinstance(fields, dict) or set(fields) != {"message", "mode"}:
            return 400, {}
        message, mode = fields["message"], fields["mode"]
        if (
            not isinstance(message, str)
            or not message.strip()
            or len(message) > 300
            or not message.isprintable()
            or mode not in ("local", "model")
        ):
            return 400, {}
        state = self.labs[site].state
        recipe = self.entries[site].recipe
        application = recipe.name
        if recipe.persistent and self.backups:
            intent = copy_request(message, application, self.entries[site].label)
            if (
                mode == "model"
                and self.model == "codex"
                and state.installed
                and (
                    intent
                    or any(word in message.casefold() for word in ("copia", "backup", "restaur"))
                )
            ):
                try:
                    intent = copy_intent(message)
                except InvalidResponse:
                    return 503, {}
            elif mode == "model":
                intent = None
            if intent in ("list", "create", "restore"):
                text = {
                    "list": "Estas son las copias locales.",
                    "create": "Revisa la pausa y confirma la copia.",
                    "restore": "Elige la copia y el nombre del nuevo perfil.",
                }[intent]
                return 200, dict(
                    site=site.value,
                    text=text,
                    copies=intent,
                    status=state.status.value,
                    recovery=recovery_summary(state),
                )
            if intent == "none":
                return 200, dict(
                    site=site.value,
                    text="Indica si quieres crear, consultar o restaurar una copia.",
                    status=state.status.value,
                    recovery=recovery_summary(state),
                )
        if mode == "model":
            if not self.model or not state.installed:
                return 409, {}
            result = diagnose(state, self.model, application, question=message)
            return 200, dict(
                site=site.value,
                text=result["report"],
                status=state.status.value,
                recovery=recovery_summary(state),
            )
        reply = answer(
            state, application, self.entries[site].label, message, failure=recipe.extra.failure
        )
        data: dict[str, object] = dict(site=site.value, text=reply.text)
        if reply.review:
            data["review"] = self._snapshot(site, identity[0], identity[1])
        return 200, data

    def _account(self, path: str, auth: str, fields: object) -> Reply:
        if path not in (
            "/api/register",
            "/api/login",
            "/api/viewer",
            "/api/revoke",
        ) or not isinstance(fields, dict):
            return 400, {}
        expected = {"name"} if path == "/api/revoke" else {"name", "password"}
        if path == "/api/viewer" and "site" in fields:
            expected.add("site")
        if set(fields) != expected:
            return 400, {}
        name, password = fields["name"], fields.get("password", "")
        if (
            not isinstance(name, str)
            or not isinstance(password, str)
            or len(name) > 32
            or len(password) > 128
        ):
            return 400, {}
        if path in ("/api/register", "/api/login"):
            token = (
                self.access.register(auth, name, password)
                if path == "/api/register"
                else self.access.login(name, password)
            )
            if self.registration_only and token:
                self.access.revoke(name)
                self.registered = True
                return 200, {"registered": True}
            return (200, {"token": token}) if token else (401, {})
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        if identity[1] is not Role.ADMIN:
            return 403, {}
        if path == "/api/viewer":
            site = service_id(fields.get("site", Site.FIRST))
            if site not in self.labs:
                return 400, {}
            self.access.accounts.add(name, password, site=site)
        else:
            self.access.accounts.remove_viewer(name)
            self.access.revoke(name)
        return 200, {}

    def _command(self, path: str, auth: str) -> Reply:
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        name, role = identity
        if path == "/api/logout":
            self.access.revoke(name)
            return 200, {}
        scope = self.access.accounts.users[name].site
        match path.split("/"):
            case ["", "api", "overview"]:
                site, action = scope or Site.FIRST, "state"
            case ["", "api", action]:
                site = Site.FIRST
            case ["", "api", "services", key, action]:
                try:
                    site = service_id(key)
                except ValueError:
                    return 404, {}
            case _:
                return 404, {}
        if role is Role.VIEWER and (site != scope or action != "state"):
            return 403, {}
        if site not in self.labs:
            return 404, {}
        lab = self.labs[site]
        if self.backups and self.backups.busy(site) and action != "state":
            return 409, {}
        try:
            if action == "diagnose":
                if not self.model:
                    return 409, {}
                return 200, dict(diagnose(lab.state, self.model, self.entries[site].recipe.name))
            login = None
            if action != "state":
                try:
                    command = Action(action)
                except ValueError:
                    return 404, {}
                login = lab.run(command)
            data = self._snapshot(site, name, role)
            if (
                login is not None
                and self.entries[site].recipe.upstream == GITEA.upstream
                and action in ("install", "install-armed")
            ):
                data["first_login"] = asdict(login)
            return 200, data
        except OwnershipError:
            return 409, {"error": "ownership"}
        except Conflict:
            return 409, {}

    def _snapshot(self, site: ServiceId, name: str, role: Role) -> dict[str, object]:
        states = {
            key: lab.state
            for key, lab in self.labs.copy().items()
            if role is Role.ADMIN or key == site
        }
        data = asdict(states[site])
        data.pop("resources")
        data.pop("image")
        data.pop("patch_auto")
        data["retained"] = data["retained"] is not None
        recipe = self.entries[site].recipe
        if role is Role.VIEWER and recipe.persistent:
            data["port"] = None
        data["plan"] = dict(
            name=recipe.name,
            image=recipe.image.split("@")[0],
            memory=recipe.memory_mb,
            processes=recipe.processes,
            persistent=recipe.persistent,
            notice=recipe.notice,
            storage=recipe.storage,
            check=recipe.check_label,
        )
        if states[site].status is Status.DEGRADED:
            data["failure"] = recipe.extra.failure
        data.update(
            site=site.value,
            sites=[
                dict(
                    id=key.value,
                    name=self.entries[key].recipe.name,
                    label=self.entries[key].label,
                    icon=self.entries[key].recipe.icon,
                    status=state.status,
                    auto=state.auto,
                    attempted=state.attempted,
                )
                for key, state in states.items()
            ],
            model=self.model if role is Role.ADMIN else None,
            name=name,
            role=role.value,
        )
        if role is Role.ADMIN:
            if self.backups and recipe.persistent:
                data["copies"] = self.backups.summary(site)
            if self.registry:
                data["templates"] = (
                    [
                        dict(
                            id=key,
                            name=base.name,
                            memory=base.memory_mb,
                            processes=base.processes,
                            checks={"standard": base.basic_label, base.extra.key: base.extra.label},
                        )
                        for key, base in self.registry.templates.items()
                    ]
                    if len(self.registry.profiles) < MAX_PROFILES
                    else []
                )
                data["can_delete"] = self.registry.removable(site) and not self._assigned(site)
            current = component(recipe, states[site].image)
            if self.security is not None:
                data["security"] = self.security.reports(current)
            if states[site].installed:
                data["patch"] = dict(
                    supported=bool(recipe.previous and not recipe.persistent),
                    automatic=states[site].patch_auto,
                    available=bool(
                        recipe.previous and current and states[site].image != recipe.image
                    ),
                    target=recipe.version,
                )
            data["viewers"] = [
                dict(name=n, site=a.site)
                for n, a in self.access.accounts.users.items()
                if a.role is Role.VIEWER
            ]
        return data

    def serve(self, reader: IO[bytes], writer: IO[bytes]) -> None:
        try:
            self._serve(reader, writer)
        finally:
            if self.backups:
                self.backups.wait()

    def _serve(self, reader: IO[bytes], writer: IO[bytes]) -> None:
        while frame := reader.readline(MAX_FRAME + 1):
            # Una trama truncada no se puede resincronizar con seguridad.
            if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                raise RuntimeError("Canal del panel no válido")
            reply = self.dispatch(frame)
            writer.write(json.dumps(reply).encode() + b"\n")
            writer.flush()
