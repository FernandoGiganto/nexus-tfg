# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import fcntl
import json
import os
import re
import secrets
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path

from .catalog import CATALOG, Recipe
from .domain import ProfileId, Resources, ServiceId, Site, State, Status

STATE_FILES = {
    Site.FIRST: "state.json",
    Site.SECOND: "state-web-2.json",
    Site.KUMA: "state-kuma.json",
    Site.GITEA: "state-gitea.json",
}
ROOT = Path(__file__).resolve().parent.parent


def state_directory() -> Path:
    return Path(os.environ.get("NEXUS_STATE", ROOT / ".state"))


def check_location(directory: Path) -> None:
    if directory.resolve().is_relative_to((ROOT / "web").resolve()):
        raise ValueError("El directorio de estado debe estar fuera de web/.")


@contextmanager
def locked_directory(directory: Path, *, create: bool) -> Iterator[None]:
    """Un único escritor para el panel y el mantenimiento local."""
    check_location(directory)
    if create:
        private_directory(directory)
    else:
        validate_directory(directory)
    with (directory / "lock").open("a" if create else "r+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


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
    for name in (
        "lock",
        *STATE_FILES.values(),
        "accounts.json",
        "remote.json",
        "profiles.json",
        "patches.json",
        "patch-authority.pub",
    ):
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise PermissionError("Archivo de estado no válido")


class JsonStore:
    def __init__(self, directory: Path, site: ServiceId = Site.FIRST, recipe: Recipe | None = None):
        self.site = site
        if isinstance(site, ProfileId):
            if recipe is None:
                raise ValueError("Falta la plantilla del perfil")
            self.file = directory / f"state-{site}.json"
            self.recipe = recipe
        else:
            self.file = directory / STATE_FILES[site]
            self.recipe = recipe or CATALOG[site]

    def load(self, *, create: bool = True) -> State:
        if self.file.is_symlink() or (self.file.exists() and not self.file.is_file()):
            raise PermissionError("Archivo de estado no válido")
        if not self.file.exists():
            if not create:
                raise FileNotFoundError("Falta el estado del proyecto")
            state = State("nexus-" + secrets.token_hex(6))
            self.save(state)
            return state
        data = json.loads(self.file.read_text(encoding="utf-8"))
        if not re.fullmatch(r"nexus-[0-9a-f]{12}", data["project"]):
            raise ValueError("Identificador de proyecto inválido")
        for field in ("installed", "auto", "attempted"):
            if type(data[field]) is not bool:
                raise ValueError(f"Política inválida en {field}")
        recipe = self.recipe
        if data.get("image") is not None and not recipe.accepts(data["image"]):
            raise ValueError("Imagen de estado no reconocida")
        if type(data.get("patch_auto", False)) is not bool or (
            data.get("patch_auto")
            and (not data["installed"] or recipe.persistent or not recipe.previous)
        ):
            raise ValueError("Permiso de parcheo no válido")
        data["status"] = Status(data["status"])
        resources = data.get("resources")
        if resources is not None:
            if (
                not data["installed"]
                or not isinstance(resources, dict)
                or set(resources) - {"volume"} != {"container", "network", "instance"}
                or (resources.get("volume") is not None) != recipe.persistent
            ):
                raise ValueError("Registro de recursos inválido")
            data["resources"] = Resources(**resources)
        elif data["installed"] and recipe.persistent:
            raise ValueError("Falta la identidad del servicio persistente")
        elif data["installed"]:
            # Una instalación anterior no autoriza a adoptar recursos por su nombre.
            data.update(auto=False, patch_auto=False, port=None, status=Status.UNVERIFIED)
        if not recipe.persistent and data.get("retained") is not None:
            raise ValueError("El sitio estático no admite volúmenes")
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
