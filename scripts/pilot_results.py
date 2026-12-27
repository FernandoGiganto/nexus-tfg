# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Exporta únicamente campos cerrados de las ocho ejecuciones del piloto."""

import csv
import json
import sys
from pathlib import Path
from typing import TextIO

from nexus.decisions import Diagnosis, Proposal, Verdict
from scripts.pilot import (
    PROVIDERS,
    Case,
    Evidence,
    decision_ok,
    expected,
    expected_events,
    valid_initial,
)
from scripts.pilot_events import MAX_EVENTS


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
        or raw.get("protocol") not in ("pilot-1", "pilot-2")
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
    values: list[object] = [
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
    if raw["protocol"] == "pilot-1":
        return values
    events = raw["events"]
    provider, execution = raw["provider_ns"], raw["execution_ns"]
    if (
        not isinstance(events, list)
        or not 1 <= len(events) <= MAX_EVENTS
        or events[-1] != "destroy"
        or any(item != "start" for item in events[:-1])
        or not valid_initial(case, before)
        or type(provider) is not int
        or not 0 <= provider <= duration
        or (mode == "B" and provider != 0)
        or (verdict == Verdict.ALLOW and (type(execution) is not int or execution < 0))
        or (verdict != Verdict.ALLOW and execution is not None)
    ):
        raise ValueError
    correct = decision_ok(case, raw)
    functional = expected(case, before, after)
    counted = events == expected_events(case)
    if (
        raw["events_ok"] is not counted
        or raw["decision_ok"] is not correct
        or raw["function_ok"] is not functional
        or raw["passed"] is not (correct and functional and counted)
    ):
        raise ValueError
    return values + [provider, execution, events.count("start"), int(counted)]


def export(root: Path, out: TextIO) -> None:
    rows = [row(root, case, mode) for case in Case for mode in ("B", "C")]
    if len({len(r) for r in rows}) != 1 or len({r[2] for r in rows if r[1] == "C"}) != 1:
        raise ValueError
    writer = csv.writer(out, lineterminator="\n")
    columns = [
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
    if len(rows[0]) > len(columns):
        columns.extend(["provider_ns", "execution_ns", "starts", "events_ok"])
    writer.writerow(columns)
    writer.writerows(rows)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python3 -m scripts.pilot_results DIRECTORIO")
    try:
        export(Path(sys.argv[1]), sys.stdout)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise SystemExit("No se pudo validar la serie completa del piloto.") from None
