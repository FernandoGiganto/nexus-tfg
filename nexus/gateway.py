"""Frontera de confianza del ejecutor. Solo acepta una ruta y una credencial."""

import json
from dataclasses import asdict
from typing import IO

from .access import Access, Throttled
from .accounts import Role
from .application import Conflict, Lab, OwnershipError, Unavailable
from .domain import Action
from .ollama import diagnose

MAX_FRAME = 4096
Reply = tuple[int, dict[str, object]]


class Gateway:
    def __init__(self, lab: Lab, access: Access, model: str | None):
        self.lab = lab
        self.access = access
        self.model = model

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
        try:
            if len(request) == 3:
                return self._account(path, auth, request[2])
            return self._command(path, auth)
        except Throttled:
            return 429, {}
        except (ValueError, UnicodeError):
            return 400, {}
        except (Unavailable, OSError):
            return 503, {}

    def _account(self, path: str, auth: str, fields: object) -> Reply:
        if path not in (
            "/api/register",
            "/api/login",
            "/api/viewer",
            "/api/revoke",
        ) or not isinstance(fields, dict):
            return 400, {}
        expected = {"name"} if path == "/api/revoke" else {"name", "password"}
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
            return (200, {"token": token}) if token else (401, {})
        identity = self.access.identify(auth)
        if not identity:
            return 401, {}
        if identity[1] is not Role.ADMIN:
            return 403, {}
        if path == "/api/viewer":
            self.access.accounts.add(name, password)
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
        if role is Role.VIEWER and path != "/api/state":
            return 403, {}
        if not path.startswith("/api/"):
            return 404, {}
        action = path[5:]
        try:
            if action == "diagnose":
                if not self.model:
                    return 409, {}
                return 200, dict(diagnose(self.lab.state, self.model))
            if action != "state":
                try:
                    command = Action(action)
                except ValueError:
                    return 404, {}
                self.lab.run(command)
            data = asdict(self.lab.state)
            data.pop("resources")
            data.update(
                model=self.model if role is Role.ADMIN else None, name=name, role=role.value
            )
            if role is Role.ADMIN:
                data["viewers"] = [
                    n for n, a in self.access.accounts.users.items() if a.role is Role.VIEWER
                ]
            return 200, data
        except OwnershipError:
            return 409, {"error": "ownership"}
        except Conflict:
            return 409, {}
        except (Unavailable, OSError):
            return 503, {}

    def serve(self, reader: IO[bytes], writer: IO[bytes]) -> None:
        while frame := reader.readline(MAX_FRAME + 1):
            # Una trama truncada no se puede resincronizar con seguridad.
            if len(frame) > MAX_FRAME or not frame.endswith(b"\n"):
                raise RuntimeError("Canal del panel no válido")
            reply = self.dispatch(frame)
            writer.write(json.dumps(reply).encode() + b"\n")
            writer.flush()
