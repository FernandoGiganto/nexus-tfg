import json
import os
import re
import secrets
import tempfile
from dataclasses import asdict
from pathlib import Path

from .domain import State, Status


def private_directory(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    validate_directory(directory)


def validate_directory(directory: Path) -> None:
    if directory.is_symlink():
        raise PermissionError("El directorio de estado no puede ser un enlace simbólico")
    if not directory.exists():
        return
    metadata = directory.lstat()
    if not directory.is_dir() or metadata.st_uid != os.geteuid() or metadata.st_mode & 0o077:
        raise PermissionError("El estado requiere un directorio propio con permisos 0700")
    for name in ("lock", "state.json", "accounts.json"):
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise PermissionError("Archivo de estado no válido")


class JsonStore:
    def __init__(self, directory: Path):
        self.file = directory / "state.json"

    def load(self) -> State:
        if not self.file.exists():
            state = State("nexus-" + secrets.token_hex(6))
            self.save(state)
            return state
        data = json.loads(self.file.read_text(encoding="utf-8"))
        if not re.fullmatch(r"nexus-[0-9a-f]{12}", data["project"]):
            raise ValueError("Identificador de proyecto inválido")
        for field in ("installed", "auto", "attempted"):
            if type(data[field]) is not bool:
                raise ValueError(f"Política inválida en {field}")
        data["status"] = Status(data["status"])
        data["events"] = tuple((float(t), str(msg)) for t, msg in data["events"])
        return State(**data)

    def save(self, state: State) -> None:
        write_private(self.file, asdict(state))


def write_private(file: Path, data: object) -> None:
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(json.dumps(data).encode())
            handle.flush()
            os.fsync(handle.fileno())
            tmp.replace(file)
        finally:
            tmp.unlink(missing_ok=True)
