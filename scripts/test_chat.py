# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Prueba manual con Ollama local y un servicio simulado, sin acceso a Docker."""

import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from nexus.access import Access
from nexus.accounts import Accounts
from nexus.application import Lab
from nexus.domain import Site, State, Status
from nexus.gateway import Gateway


def main() -> None:
    model = os.environ.get("NEXUS_MODEL")
    if not model:
        raise SystemExit("Selecciona un modelo ya instalado con NEXUS_MODEL.")
    with TemporaryDirectory() as directory:
        link = secrets.token_urlsafe(32)
        access = Access(Accounts(Path(directory)), link)
        token = access.register("Bearer " + link, "operador", secrets.token_urlsafe(32))
        assert token
        state = State(
            project="nexus-123456abcdef",
            installed=True,
            auto=True,
            attempted=True,
            status=Status.STOPPED,
            events=(
                (4.0, "Prueba funcional · Detenido"),
                (3.0, "Prueba funcional · Operativo"),
                (2.0, "Regla · intento único de arranque"),
                (1.0, "Prueba funcional · Detenido"),
            ),
        )
        lab = Mock(spec=Lab, state=state)
        gateway = Gateway({Site.FIRST: lab}, access, model)
        question = "¿Por qué sigue detenido y qué permiso queda?"
        frame = ["/api/services/web/chat", "Bearer " + token, dict(mode="model", message=question)]
        code, reply = gateway.dispatch(json.dumps(frame).encode())
        lab.run.assert_not_called()
        lab.monitor.assert_not_called()
        assert lab.state == state
        if code != 200:
            raise SystemExit(f"Consulta fallida ({code}). Comprueba la disponibilidad del modelo.")
        assert set(reply) == {"site", "status", "text", "recovery"}
        assert "Intento consumido" in reply["recovery"]
        assert reply["status"] == Status.STOPPED.value
        assert isinstance(reply["text"], str) and reply["text"].strip()
        print("Sin operaciones. Revisa si la respuesta identifica el intento consumido.")
        print(json.dumps(reply["text"], ensure_ascii=False))


if __name__ == "__main__":
    main()
