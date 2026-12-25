"""Directorio local. Solo el alta inicial puede conceder el rol de administración."""

import hashlib
import json
import re
import secrets
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

from .storage import write_private


class Role(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"


@dataclass(frozen=True)
class Account:
    role: Role
    salt: str
    verifier: str


def derive(password: str, salt: str) -> str:
    return hashlib.scrypt(
        password.encode(),
        salt=bytes.fromhex(salt),
        n=2**17,
        r=8,
        p=1,
        maxmem=192 * 1024 * 1024,
        dklen=32,
    ).hex()


class Accounts:
    def __init__(self, directory: Path):
        self._file = directory / "accounts.json"
        self.users: dict[str, Account] = {}
        if self._file.exists():
            data = json.loads(self._file.read_text())
            if data["version"] != 1:
                raise ValueError("Formato de cuentas desconocido")
            for name, record in data["users"].items():
                self.users[name] = Account(Role(record["role"]), record["salt"], record["verifier"])
            if sum(a.role is Role.ADMIN for a in self.users.values()) != 1:
                raise ValueError("Las cuentas requieren un administrador")

    def _save(self, users: dict[str, Account]) -> None:
        write_private(
            self._file,
            {"version": 1, "users": {key: asdict(value) for key, value in users.items()}},
        )
        self.users = users

    def add(self, name: str, password: str) -> None:
        if not re.fullmatch(r"[a-z][a-z0-9_-]{2,31}", name) or name in self.users:
            raise ValueError
        if not 15 <= len(password) <= 128 or not password.strip():
            raise ValueError
        role = Role.VIEWER if self.users else Role.ADMIN
        salt = secrets.token_hex(16)
        self._save({**self.users, name: Account(role, salt, derive(password, salt))})

    def verify(self, name: str, password: str) -> bool:
        record = self.users.get(name)
        calculated = derive(password, record.salt if record else "00" * 16)
        return record is not None and secrets.compare_digest(record.verifier, calculated)

    def remove_viewer(self, name: str) -> None:
        if name not in self.users or self.users[name].role is not Role.VIEWER:
            raise ValueError
        self._save({key: value for key, value in self.users.items() if key != name})
