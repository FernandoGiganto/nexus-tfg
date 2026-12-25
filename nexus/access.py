"""Acceso de un único administrador al laboratorio local."""

import secrets
import threading
import time
from collections.abc import Callable

LINK_SECONDS = 300
SESSION_SECONDS = 8 * 3600


class Access:
    def __init__(self, link: str, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._link: bytes | None = ("Bearer " + link).encode()
        self._deadline = clock() + LINK_SECONDS
        self._session: bytes | None = None
        self._lock = threading.Lock()

    def redeem(self, authorization: str) -> str | None:
        with self._lock:
            if self._link is None or self._clock() >= self._deadline:
                return None
            if not secrets.compare_digest(self._link, authorization.encode()):
                return None
            self._link = None
            token = secrets.token_urlsafe(32)
            self._session = ("Bearer " + token).encode()
            self._deadline = self._clock() + SESSION_SECONDS
            return token

    def accepts(self, authorization: str) -> bool:
        with self._lock:
            return (
                self._session is not None
                and self._clock() < self._deadline
                and secrets.compare_digest(self._session, authorization.encode())
            )
