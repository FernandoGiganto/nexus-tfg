# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Sesiones en memoria. Cada cuenta tiene como máximo una sesión activa."""

import secrets
import threading
import time
from collections.abc import Callable

from .accounts import Accounts, Role

LINK_SECONDS = 300
SESSION_SECONDS = 8 * 3600
WINDOW_SECONDS = 60
MAX_FAILURES = 5


class Throttled(Exception):
    """Demasiados intentos recientes."""


class Access:
    def __init__(
        self, accounts: Accounts, link: str | None, clock: Callable[[], float] = time.monotonic
    ):
        self.accounts = accounts
        self._clock = clock
        self._link = ("Bearer " + link).encode() if link and not accounts.users else None
        self._deadline = clock() + LINK_SECONDS
        self._sessions: dict[str, tuple[bytes, float]] = {}
        self._lock = threading.Lock()
        self._failures: list[float] = []

    def register(self, authorization: str, name: str, password: str) -> str | None:
        with self._lock:
            if self._link is None or self._clock() >= self._deadline or self.accounts.users:
                return None
            if not secrets.compare_digest(self._link, authorization.encode()):
                return None
            self.accounts.add(name, password)
            self._link = None
            return self._issue(name)

    def login(self, name: str, password: str) -> str | None:
        with self._lock:
            now = self._clock()
            self._failures = [t for t in self._failures if t > now - WINDOW_SECONDS]
            if len(self._failures) >= MAX_FAILURES:
                raise Throttled
            if not self.accounts.verify(name, password):
                self._failures.append(now)
                return None
            return self._issue(name)

    def _issue(self, name: str) -> str:
        token = secrets.token_urlsafe(32)
        self._sessions[name] = (("Bearer " + token).encode(), self._clock() + SESSION_SECONDS)
        return token

    def identify(self, authorization: str) -> tuple[str, Role] | None:
        with self._lock:
            for name, (token, deadline) in self._sessions.items():
                if self._clock() < deadline and secrets.compare_digest(
                    token, authorization.encode()
                ):
                    return name, self.accounts.users[name].role
            return None

    def revoke(self, name: str) -> None:
        with self._lock:
            self._sessions.pop(name, None)
