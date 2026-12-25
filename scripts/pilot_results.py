"""Exporta únicamente campos cerrados de las ocho ejecuciones del piloto."""

import csv
import json
import sys
from pathlib import Path
from typing import TextIO

from nexus.decisions import Diagnosis, Proposal, Verdict
from scripts.pilot import PROVIDERS, Case, Evidence, expected


def evidence(raw: object) -> Evidence:
    if not isinstance(raw, dict) or set(raw) != {"status", "functional", "started_at"}:
        raise ValueError
    item = Evidence(**raw)
    if not isinstance(item.started_at, str) or not item.started_at:
        raise ValueError
    if item.status == "running" and type(item.functional) is bool:
        return item
    if item.status == "exited" and item.functional is None:
        return item
    raise ValueError


def row(root: Path, case: Case, mode: str) -> list[object]:
    directory = root / f"{case.value}-{mode}"
    path = directory / "trial.json"
    if (
        directory.is_symlink()
        or path.is_symlink()
        or not path.is_file()
        or path.stat().st_size > 16384
    ):
        raise ValueError
    raw = json.loads(path.read_bytes())
    if (
        not isinstance(raw, dict)
        or raw.get("protocol") != "pilot-1"
        or raw["case"] != case
        or raw["mode"] != mode
    ):
        raise ValueError
    if (
        raw["completed"] is not True
        or raw["clean"] is not True
        or raw["model"] not in (tuple(PROVIDERS.values()) if mode == "C" else (None,))
    ):
        raise ValueError
    before, after = evidence(raw["before"]), evidence(raw["after"])
    diagnosis = Diagnosis(raw["diagnosis"]).value if raw["diagnosis"] is not None else ""
    proposal = Proposal(raw["proposal"]).value if raw["proposal"] is not None else ""
    verdict = Verdict(raw["verdict"]).value
    duration = raw["decision_ns"]
    if type(duration) is not int or duration < 0 or type(raw["decision_ok"]) is not bool:
        raise ValueError
    return [
        case.value,
        mode,
        raw["model"] or "rules",
        diagnosis,
        proposal,
        verdict,
        duration,
        int(before.started_at != after.started_at),
        int(expected(case, before, after)),
        int(raw["decision_ok"]),
    ]


def export(root: Path, out: TextIO) -> None:
    rows = [row(root, case, mode) for case in Case for mode in ("B", "C")]
    if len({r[2] for r in rows if r[1] == "C"}) != 1:
        raise ValueError
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "mode",
            "provider",
            "diagnosis",
            "proposal",
            "verdict",
            "decision_ns",
            "restarted",
            "function_ok",
            "decision_ok",
        ]
    )
    writer.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python3 -m scripts.pilot_results DIRECTORIO")
    try:
        export(Path(sys.argv[1]), sys.stdout)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise SystemExit("No se pudo validar la serie completa del piloto.") from None
