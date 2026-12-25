import json
import re
import secrets
from dataclasses import asdict
from pathlib import Path

from .domain import State, Status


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
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(state)), encoding="utf-8")
        tmp.replace(self.file)
