# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Directorio local. Solo el alta inicial puede conceder el rol de administración."""

import hashlib
import json
import re
import secrets
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

from .domain import ServiceId, Site, service_id
from .storage import write_private

USERNAME = re.compile(r"[a-z][a-z0-9_-]{2,31}")


class Role(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"


@dataclass(frozen=True)
class Account:
    role: Role
    salt: str
    verifier: str
    site: ServiceId | None

    @classmethod
    def create(cls, role: Role, password: str, site: ServiceId | None = None) -> "Account":
        if not 15 <= len(password) <= 128 or not password.strip():
            raise ValueError
        # El formulario HTML cuenta las unidades UTF-16 y elimina los saltos de línea.
        if len(password.encode("utf-16-le")) > 256 or "\r" in password or "\n" in password:
            raise ValueError
        salt = secrets.token_hex(16)
        return cls(role, salt, derive(password, salt), site)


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
            data = json.loads(self._file.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or data.get("version") not in (1, 2):
                raise ValueError("Formato de cuentas desconocido")
            if not isinstance(data.get("users"), dict):
                raise ValueError("Directorio de cuentas incompleto")
            for name, record in data["users"].items():
                if (
                    not USERNAME.fullmatch(name)
                    or not isinstance(record, dict)
                    or not isinstance(record.get("salt"), str)
                    or not re.fullmatch(r"[a-f0-9]{32}", record["salt"])
                    or not isinstance(record.get("verifier"), str)
                    or not re.fullmatch(r"[a-f0-9]{64}", record["verifier"])
                ):
                    raise ValueError("Registro de cuenta inválido")
                role = Role(record.get("role"))
                site = None
                if role is Role.VIEWER:
                    # Los lectores anteriores solo tenían acceso al proyecto original.
                    site = Site.FIRST if data["version"] == 1 else service_id(record.get("site"))
                elif record.get("site") is not None:
                    raise ValueError("El administrador es global")
                self.users[name] = Account(role, record["salt"], record["verifier"], site)
            if sum(a.role is Role.ADMIN for a in self.users.values()) != 1:
                raise ValueError("Las cuentas requieren un administrador")

    def _save(self, users: dict[str, Account]) -> None:
        write_private(
            self._file,
            {"version": 2, "users": {key: asdict(value) for key, value in users.items()}},
        )
        self.users = users

    def add(self, name: str, password: str, *, site: ServiceId = Site.FIRST) -> None:
        if not USERNAME.fullmatch(name) or name in self.users:
            raise ValueError
        role = Role.VIEWER if self.users else Role.ADMIN
        account = Account.create(role, password, site if role is Role.VIEWER else None)
        self._save({**self.users, name: account})

    def reset_admin(self, name: str, password: str) -> None:
        if name not in self.users or self.users[name].role is not Role.ADMIN:
            raise ValueError
        replacement = Account.create(Role.ADMIN, password)
        if self.verify(name, password):
            raise ValueError
        self._save({**self.users, name: replacement})

    def verify(self, name: str, password: str) -> bool:
        record = self.users.get(name)
        calculated = derive(password, record.salt if record else "00" * 16)
        return record is not None and secrets.compare_digest(record.verifier, calculated)

    def remove_viewer(self, name: str) -> None:
        if name not in self.users or self.users[name].role is not Role.VIEWER:
            raise ValueError
        self._save({key: value for key, value in self.users.items() if key != name})
