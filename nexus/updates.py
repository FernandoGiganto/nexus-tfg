# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Importación local de revisiones de Nginx autorizadas por una clave externa."""

import json
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from .catalog import NGINX, Recipe
from .storage import locked_directory, state_directory, write_private

MAX_HISTORY = 32
NAMESPACE = "nexus-patch-v1"


def _read(path: Path, limit: int = 4096) -> str:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Se requiere un archivo local")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not raw or len(raw) > limit:
        raise ValueError("Tamaño incorrecto")
    return raw.decode("ascii")


def _verify(directory: Path, manifest: str, signature: str) -> None:
    key = _read(directory / "patch-authority.pub").strip()
    if not re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]+=*(?: [^\r\n]*)?", key):
        raise ValueError("Se requiere una clave pública Ed25519")
    with tempfile.TemporaryDirectory() as work:
        signers, proof = Path(work) / "signers", Path(work) / "signature"
        signers.write_text("nexus-release ssh-ed25519 " + key.split()[1] + "\n")
        proof.write_bytes(signature.encode("ascii"))
        try:
            subprocess.run(
                [
                    "/usr/bin/ssh-keygen",
                    "-Y",
                    "verify",
                    "-f",
                    str(signers),
                    "-I",
                    "nexus-release",
                    "-n",
                    NAMESPACE,
                    "-s",
                    str(proof),
                ],
                input=manifest.encode("ascii"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=True,
            )
        except subprocess.SubprocessError as exc:
            raise ValueError("Firma de parche no válida") from exc


def _unique(items: list[tuple[str, object]]) -> dict[str, object]:
    if len(dict(items)) != len(items):
        raise ValueError("Campo duplicado")
    return dict(items)


def _advance(directory: Path, recipe: Recipe, record: object) -> Recipe:
    if not isinstance(record, dict) or set(record) != {"manifest", "signature", "accepted"}:
        raise ValueError("Registro inválido")
    raw, sig, accepted = record["manifest"], record["signature"], record["accepted"]
    if not all(isinstance(s, str) and 0 < len(s) <= 4096 for s in (raw, sig)):
        raise ValueError("Registro demasiado largo o vacío")
    _verify(directory, raw, sig)
    data = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(data, dict) or set(data) != {"from", "version", "digest", "expires"}:
        raise ValueError("Campos de parche no válidos")
    version, digest = data["version"], data["digest"]
    previous = ((recipe.image, recipe.version), *recipe.older)
    if (
        type(accepted) is not int
        or type(data["expires"]) is not int
        or not 0 < accepted < data["expires"]
        or data["from"] != recipe.image
        or not isinstance(version, str)
        or not re.fullmatch(r"1\.30\.[1-9][0-9]{0,4}", version)
        or int(version.split(".")[-1]) <= int(recipe.version.split(".")[-1])
        or not isinstance(digest, str)
        or not re.fullmatch("sha256:[0-9a-f]{64}", digest)
        or any(ref.endswith("@" + digest) for ref, _ in previous)
        or (recipe.previous and recipe.previous.endswith("@" + digest))
    ):
        raise ValueError("Parche caducado o incompatible con el catálogo")
    return replace(
        recipe, image=f"nginx:{version}-alpine@{digest}", version=version, older=previous
    )


def _history(directory: Path) -> list[object]:
    path = directory / "patches.json"
    if not path.exists() and not path.is_symlink():
        return []
    history = json.loads(_read(path, 2**21), object_pairs_hook=_unique)
    if not isinstance(history, list) or not 1 <= len(history) <= MAX_HISTORY:
        raise ValueError("Historial de parches no válido")
    return history


def _replay(directory: Path, history: list[object]) -> Recipe:
    recipe = NGINX
    for record in history:
        recipe = _advance(directory, recipe, record)
    return recipe


def load_nginx(directory: Path) -> Recipe:
    return _replay(directory, _history(directory))


def import_patch(directory: Path, path: Path) -> Recipe:
    with locked_directory(directory, create=False):
        history = _history(directory)
        if len(history) >= MAX_HISTORY:
            raise ValueError("Se requiere renovar la base del catálogo")
        recipe = _replay(directory, history)
        addition = dict(
            manifest=_read(path),
            signature=_read(Path(str(path) + ".sig")),
            accepted=int(time.time()),
        )
        target = _advance(directory, recipe, addition)
        write_private(directory / "patches.json", [*history, addition])
        return target


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python3 -m nexus.updates parche.json")
    try:
        updated = import_patch(state_directory(), Path(sys.argv[1]))
    except (OSError, ValueError, RecursionError) as error:
        raise SystemExit(f"No se pudo importar el parche. {error}") from None
    print(f"Catálogo actualizado · Nginx {updated.version}. Inicia NEXUS para aplicarlo.")
