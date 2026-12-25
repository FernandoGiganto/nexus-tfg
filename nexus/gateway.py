"""Frontera de confianza del ejecutor. Solo acepta una ruta y una credencial."""

import json
from dataclasses import asdict
from typing import IO

from .access import Access
from .application import Conflict, Lab, Unavailable
from .domain import Action
from .ollama import diagnose

MAX_FRAME = 1024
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
        if not isinstance(request, list) or len(request) != 2:
            return 400, {}
        path, auth = request
        if not isinstance(path, str) or not isinstance(auth, str) or not auth.isascii():
            return 400, {}
        if path == "/api/session":
            session = self.access.redeem(auth)
            return (200, {"token": session}) if session else (401, {})
        if not self.access.accepts(auth):
            return 401, {}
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
            return 200, dict(asdict(self.lab.state), model=self.model)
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
