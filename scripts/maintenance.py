# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Piloto de parcheo de Nginx en proyectos efímeros ajenos al panel."""

import argparse
import csv
import http.client
import secrets
import tempfile
import time
from dataclasses import asdict, dataclass, replace
from enum import Enum
from pathlib import Path
from typing import Any

from nexus.agents import consult_patch
from nexus.application import Conflict, Lab, OwnershipError, SecurityPatch, Unavailable
from nexus.catalog import NGINX, PREVIOUS_NGINX
from nexus.compose import Compose
from nexus.docker_resources import inspect, require, require_local_docker
from nexus.domain import Action, Observation, Resources, State, Status
from nexus.maintenance import (
    PatchDiagnosis,
    PatchProposal,
    PatchVerdict,
    patch_rules,
)
from nexus.storage import JsonStore, write_private
from nexus.structured import InvalidResponse
from scripts.pilot import observe, require_status

TARGET = replace(NGINX, extended=True)
PREVIOUS = replace(TARGET, image=PREVIOUS_NGINX, previous=None)


class Case(str, Enum):
    CURRENT = "current"
    OBSERVE = "observe"
    UPDATE = "update"
    REJECT = "reject"


def missing_route(port: int | None) -> int:
    if port is None or not 1024 <= port <= 65535:
        raise Unavailable
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/nexus-absent")
        return conn.getresponse().status
    except (OSError, http.client.HTTPException) as exc:
        raise Unavailable from exc
    finally:
        conn.close()


class Candidate(Compose):
    """El fallo se introduce únicamente en la configuración del candidato de laboratorio."""

    def __init__(self, case: Case):
        super().__init__("nexus-" + secrets.token_hex(6), TARGET)
        self.broken = case is Case.REJECT
        self.result: Status | None = None
        self.route: int | None = None

    def _service(self) -> dict[str, Any]:
        service = super()._service()
        if self.broken:
            command = service["command"][0]
            require(command.count("return 404;") == 1)
            service["command"][0] = command.replace("return 404;", "return 200;")
        return service

    def probe(self, resources: Resources, *, wait: bool) -> Observation:
        result = super().probe(resources, wait=wait)
        self.result = result.status
        # Observación separada antes de que el ejecutor retire el candidato fallido.
        if result.status in (Status.HEALTHY, Status.DEGRADED):
            self.route = missing_route(result.port)
        return result


@dataclass(frozen=True)
class Evidence:
    image: str
    container: str
    started_at: str
    functional: bool
    route: int
    permitted: bool


def evidence(state: State) -> Evidence:
    if state.resources is None:
        raise OwnershipError
    cid = state.resources.container
    image = inspect("container", cid, "Id", "Config.Image")["Config.Image"]
    require(image in (PREVIOUS_NGINX, NGINX.image) and image == state.image)
    result = observe(state)
    return Evidence(
        image,
        cid,
        result.started_at,
        result.functional is True,
        missing_route(state.port),
        state.patch_auto,
    )


@dataclass
class Result:
    case: Case
    mode: str
    diagnosis: PatchDiagnosis | None = None
    proposal: PatchProposal | None = None
    verdict: PatchVerdict | None = None
    decision_ns: int | None = None
    execution_ns: int | None = None
    candidate: Status | None = None
    replaced: bool = False
    candidate_http: int | None = None
    permission_after: bool = False
    functional_after: bool = False
    decision_ok: bool = False
    effect_ok: bool = False

    def evaluate(self, before: Evidence, after: Evidence, rejected: bool) -> None:
        change = self.case in (Case.UPDATE, Case.REJECT)
        diagnosis = PatchDiagnosis.NO_CHANGE if self.case is Case.CURRENT else PatchDiagnosis.READY
        self.decision_ok = (
            self.diagnosis is diagnosis
            and self.proposal is (PatchProposal.PATCH if change else PatchProposal.ABSTAIN)
            and self.verdict is (PatchVerdict.ALLOW if change else PatchVerdict.ABSTAIN)
        )
        self.replaced = before.container != after.container
        self.permission_after = after.permitted
        self.functional_after = after.functional and after.route == 404
        if self.case is Case.UPDATE:
            self.effect_ok = (
                not rejected
                and self.replaced
                and self.candidate is Status.HEALTHY
                and after.image == NGINX.image
                and self.candidate_http == 404
                and self.functional_after
                and after.permitted
            )
        elif self.case is Case.REJECT:
            self.effect_ok = (
                rejected
                and self.candidate is Status.DEGRADED
                and self.candidate_http == 200
                and after == replace(before, permitted=False)
            )
        else:
            self.effect_ok = not rejected and self.candidate is None and after == before


class Trial:
    def __init__(self, root: Path, case: Case, codex: bool):
        self.result = Result(case, "codex" if codex else "rules")
        self.path = root / f"{case.value}-{self.result.mode}"
        self.path.mkdir(mode=0o700)
        self.report: dict[str, object] = dict(
            protocol="maintenance-1", clean=False, completed=False
        )

    def save(self, **fields: object) -> None:
        self.report.update(asdict(self.result), **fields)
        write_private(self.path / "trial.json", self.report)

    def decide(self, lab: Lab) -> None:
        snapshot = lab.state
        facts = lab.patch_facts(snapshot)
        self.save(facts=asdict(facts))
        result = self.result
        started = None

        def diagnosis(value: PatchDiagnosis) -> None:
            result.diagnosis = value
            self.save()

        def verdict(value: PatchVerdict) -> None:
            nonlocal started
            result.verdict = value
            self.save()
            if value is PatchVerdict.ALLOW:
                started = time.monotonic_ns()

        begin = time.monotonic_ns()
        try:
            if result.mode == "codex":
                advice = consult_patch(facts, diagnosis)
            else:
                advice = patch_rules(facts)
                diagnosis(advice.diagnosis)
        except (InvalidResponse, Unavailable) as error:
            result.decision_ns = time.monotonic_ns() - begin
            verdict(
                PatchVerdict.INVALID
                if isinstance(error, InvalidResponse)
                else PatchVerdict.UNAVAILABLE
            )
            return
        result.decision_ns = time.monotonic_ns() - begin
        result.proposal = advice.proposal
        self.save()
        try:
            lab.consider_patch(snapshot, advice, verdict)
        finally:
            if started is not None:
                result.execution_ns = time.monotonic_ns() - started
                self.save()

    def run(self) -> Result:
        result = self.result
        store = JsonStore(self.path, recipe=TARGET)
        state = store.load()
        source = TARGET if result.case is Case.CURRENT else PREVIOUS
        original = Compose(state.project, source)
        candidate = Candidate(result.case)
        require(candidate.project != state.project)
        candidate.inventory.check_empty()
        patch = SecurityPatch(PREVIOUS_NGINX, TARGET.image, lambda: (candidate.project, candidate))
        lab = Lab(store, original, state, patch)
        self.save(project=state.project, candidate_project=candidate.project)
        try:
            lab.run(Action.INSTALL)
            require_status(lab, Status.HEALTHY)
            if result.case is not Case.OBSERVE:
                lab.run(Action.PATCH_ON)
            before = evidence(store.load())
            require(before.functional and before.route == 404 and before.image == source.image)
            require(before.permitted == (result.case is not Case.OBSERVE))
            self.save(before=asdict(before))
            rejected = False
            try:
                self.decide(lab)
            except OwnershipError:
                raise
            except Conflict:
                if candidate.result is not Status.DEGRADED:
                    raise
                rejected = True
            after = evidence(store.load())
            result.candidate = candidate.result
            result.candidate_http = candidate.route
            if lab.state.project == candidate.project:
                original.inventory.check_empty()
            else:
                candidate.inventory.check_empty()
            result.evaluate(before, after, rejected)
            self.save(after=asdict(after), completed=True)
        finally:
            if lab.state.installed:
                lab.run(Action.REMOVE)
            original.inventory.check_empty()
            candidate.inventory.check_empty()
            self.save(clean=True)
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", choices=["codex"], help="Añadir hasta ocho consultas a Codex.")
    args = parser.parse_args()
    require_local_docker()
    root = Path(tempfile.mkdtemp(prefix="nexus-maintenance-", dir="/tmp"))
    print(f"Evidencias privadas · {root}", flush=True)
    rows = []
    failed = False
    for index, case in enumerate(Case):
        modes = [False, True] if args.compare else [False]
        if index % 2:
            modes.reverse()
        for codex in modes:
            trial = Trial(root, case, codex)
            try:
                result = trial.run()
            except (Conflict, Unavailable, OSError) as exc:
                trial.save(error=type(exc).__name__)
                raise SystemExit(f"Revisar {trial.path} · {type(exc).__name__}") from None
            passed = result.decision_ok and result.effect_ok
            failed |= not passed
            print(trial.path.name, "OK" if passed else "REVISAR", flush=True)
            rows.append(asdict(result))
    with (root / "summary.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: v.value if isinstance(v, Enum) else v for k, v in row.items()})
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
