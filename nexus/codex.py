# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Consultas efímeras a la CLI del propietario, con la sesión de ChatGPT ya iniciada."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .application import Unavailable


def generate(prompt: str, *, schema: dict[str, object]) -> str:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(Path.home()), "LANG": "C.UTF-8"}
    binary = shutil.which("codex", path=env["PATH"])
    if binary is None or os.geteuid() == 0:
        raise Unavailable
    try:
        with tempfile.TemporaryDirectory(prefix="nexus-query-", dir="/tmp") as name:
            folder = Path(name)
            work = folder / "work"
            work.mkdir(mode=0o700)
            status = subprocess.run(
                [binary, "login", "status"],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=10,
            )
            if b"Logged in using ChatGPT" not in status.stdout.splitlines():
                raise Unavailable
            spec, reply = folder / "schema.json", folder / "reply.json"
            spec.write_text(json.dumps(schema), encoding="ascii")
            args = [
                binary,
                "--ask-for-approval",
                "never",
                "exec",
                "--ephemeral",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--no-read-memories",
                "--no-subagents",
                "--web-search",
                "disabled",
                "--effort",
                "low",
                "-c",
                "project_doc_max_bytes=0",
            ]
            for feature in [
                "shell_tool",
                "unified_exec",
                "apps",
                "plugins",
                "hooks",
                "view_image",
                "image_generation",
            ]:
                args.extend(["--disable", feature])
            args.extend(["--output-schema", str(spec), "--output-last-message", str(reply), "-"])
            subprocess.run(
                args,
                cwd=work,
                env=env,
                input=prompt.encode("utf-8"),
                timeout=90,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
            )
            if reply.is_symlink() or not reply.is_file():
                raise Unavailable
            with reply.open("rb") as stream:
                raw = stream.read(8193)
            if not raw or len(raw) > 8192:
                raise Unavailable
            return raw.decode("utf-8")
    except (OSError, UnicodeError, subprocess.SubprocessError) as error:
        raise Unavailable from error
