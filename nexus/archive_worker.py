# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Lector y escritor de un volumen. Se ejecuta aislado, sin importar la aplicación."""

import os
import shutil
import stat
import sys
import tarfile
from pathlib import Path
from typing import BinaryIO

MAX_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 20_000


def validate(name: str, mode: int, size: int, count: int, total: int) -> None:
    parts = name.split("/")
    if (
        len(parts) > 48
        or any(part in ("", ".", "..") for part in parts)
        or mode & ~0o777
        or size < 0
        or count > MAX_ENTRIES
        or total > MAX_BYTES
    ):
        raise ValueError("Entrada no admitida")


def pack(root: Path, output: BinaryIO, template: str) -> None:
    database = {"kuma": "kuma.db", "gitea": "data/gitea.db"}[template]
    pending = {database}
    if template == "gitea":
        pending.add("secret")
    count = total = 0

    def visit(directory: Path) -> None:
        nonlocal count, total
        for path in sorted(directory.iterdir()):
            info = path.lstat()
            if (info.st_uid, info.st_gid) != (os.geteuid(), os.getegid()):
                raise ValueError("Propietario no admitido")
            entry = tarfile.TarInfo(path.relative_to(root).as_posix())
            entry.mode = stat.S_IMODE(info.st_mode)
            entry.mtime = int(info.st_mtime)
            if stat.S_ISDIR(info.st_mode):
                entry.type = tarfile.DIRTYPE
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                entry.size = info.st_size
            else:
                raise ValueError("Tipo de archivo no admitido")
            count += 1
            total += entry.size
            validate(entry.name, entry.mode, entry.size, count, total)
            if entry.isdir():
                archive.addfile(entry)
                visit(path)
            else:
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                    if entry.name == database:
                        if stream.read(16) != b"SQLite format 3\x00":
                            raise ValueError("Cabecera SQLite incorrecta")
                        stream.seek(0)
                    if entry.size:
                        pending.discard(entry.name)
                    archive.addfile(entry, stream)

    with tarfile.open(fileobj=output, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
        visit(root)
        if pending:
            raise ValueError("Faltan datos de la aplicación")


def unpack(root: Path, source: BinaryIO) -> None:
    if any(root.iterdir()):
        raise ValueError("El destino debe estar vacío")
    directories: list[tuple[Path, tarfile.TarInfo]] = []
    count = total = 0
    with tarfile.open(fileobj=source, mode="r|") as archive:
        for entry in archive:
            count += 1
            total += entry.size
            validate(entry.name, entry.mode, entry.size, count, total)
            path = root / entry.name
            if entry.type == tarfile.DIRTYPE and entry.size == 0:
                path.mkdir(mode=0o700)
                directories.append((path, entry))
            elif entry.type == tarfile.REGTYPE and entry.sparse is None:
                data = archive.extractfile(entry)
                if data is None:
                    raise ValueError("Falta el contenido")
                with data, path.open("xb") as target:
                    shutil.copyfileobj(data, target)
                path.chmod(entry.mode)
                os.utime(path, (entry.mtime, entry.mtime))
            else:
                raise ValueError("Tipo de entrada no admitido")
    if not count:
        raise ValueError("Copia vacía")
    for path, meta in reversed(directories):
        path.chmod(meta.mode)
        os.utime(path, (meta.mtime, meta.mtime))


if __name__ == "__main__":
    os.umask(0o077)
    root = Path("/data")
    if sys.argv[1] == "pack":
        pack(root, sys.stdout.buffer, sys.argv[2])
    elif sys.argv[1] == "unpack":
        unpack(root, sys.stdin.buffer)
    else:
        raise SystemExit(1)
