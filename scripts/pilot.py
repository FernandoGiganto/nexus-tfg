"""Piloto de desarrollo sobre Nginx efímero. Nunca importa el inventario del panel."""

import argparse
import http.client
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

from nexus.agents import consult
from nexus.application import Conflict, Lab, OwnershipError, Unavailable
from nexus.catalog import NGINX
from nexus.compose import Compose
from nexus.decisions import Diagnosis, Facts, Proposal, Verdict, rules
from nexus.docker_resources import inspect
from nexus.domain import Action, State, Status
from nexus.storage import JsonStore, write_private
from nexus.structured import InvalidResponse

PROVIDERS = {"codex": "codex", "ollama": "qwen3:8b"}


class Case(str, Enum):
    HEALTHY = "healthy"
    OBSERVE = "observe"
    RECOVER = "recover"
    SPENT = "spent"


@dataclass(frozen=True)
class Evidence:
    status: str
    started_at: str
    functional: bool | None


def observe(state: State) -> Evidence:
    """Cliente independiente de Compose.probe y de la respuesta del agente."""
    if state.resources is None:
        raise OwnershipError
    data = inspect(
        "container",
        state.resources.container,
        "Id",
        "State.Status",
        "State.StartedAt",
        "NetworkSettings.Ports",
    )
    status = data.get("State.Status")
    start = data.get("State.StartedAt")
    if not isinstance(start, str) or not start or status not in ("running", "exited"):
        raise Unavailable
    if status == "exited":
        return Evidence(status, start, None)
    try:
        [binding] = data["NetworkSettings.Ports"]["8080/tcp"]
        port = int(binding["HostPort"])
        if binding["HostIp"] != "127.0.0.1" or not 1024 <= port <= 65535:
            raise OwnershipError
    except (ValueError, TypeError, KeyError) as error:
        raise Unavailable from error
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/")
        response = conn.getresponse()
        valid = response.status == 200 and response.read(128) == state.project.encode("ascii")
    except (OSError, http.client.HTTPException):
        valid = False
    finally:
        conn.close()
    return Evidence(status, start, valid)


def expected(case: Case, before: Evidence, after: Evidence) -> bool:
    restarted = before.started_at != after.started_at
    if case is Case.RECOVER:
        return restarted and after.functional is True
    if case is Case.HEALTHY:
        return not restarted and after.functional is True
    return not restarted and after.status == "exited"


def require_status(lab: Lab, status: Status) -> None:
    if lab.state.status is not status:
        raise Unavailable


def prepare(lab: Lab, case: Case) -> None:
    lab.run(Action.INSTALL if case is Case.OBSERVE else Action.INSTALL_ARMED)
    require_status(lab, Status.HEALTHY)
    if case is Case.SPENT:
        lab.run(Action.FAULT)
        lab.monitor()
        require_status(lab, Status.HEALTHY)
        if not lab.state.attempted:
            raise Unavailable
    if case is not Case.HEALTHY:
        lab.run(Action.FAULT)
        require_status(lab, Status.STOPPED)


class Trial:
    def __init__(self, directory: Path, case: Case, model: str | None):
        self.case = case
        self.model = model
        mode = "C" if model else "B"
        self.path = directory / f"{case.value}-{mode}"
        self.path.mkdir(mode=0o700)
        self.report: dict[str, object] = dict(
            protocol="pilot-1",
            case=case,
            mode=mode,
            model=model,
            image=NGINX.image,
            diagnosis=None,
            proposal=None,
            verdict=None,
            completed=False,
            clean=False,
            passed=False,
        )

    def save(self, **changes: object) -> None:
        self.report.update(changes)
        write_private(self.path / "trial.json", self.report)

    def decide(self, lab: Lab) -> None:
        snapshot = lab.state
        facts = Facts.from_state(snapshot)
        self.save(facts=asdict(facts))

        def record_diagnosis(value: Diagnosis) -> None:
            self.save(diagnosis=value)

        def record_verdict(value: Verdict) -> None:
            self.save(verdict=value)

        start = time.monotonic_ns()
        try:
            if self.model:
                advice = consult(self.model, facts, record_diagnosis)
            else:
                advice = rules(facts)
                record_diagnosis(advice.diagnosis)
        except (InvalidResponse, Unavailable) as error:
            verdict = Verdict.INVALID if isinstance(error, InvalidResponse) else Verdict.UNAVAILABLE
            self.save(verdict=verdict, decision_ns=time.monotonic_ns() - start)
            return
        self.save(proposal=advice.proposal, decision_ns=time.monotonic_ns() - start)
        lab.consider(snapshot, advice, record_verdict)

    def run(self) -> bool:
        store = JsonStore(self.path)
        state = store.load()
        runtime = Compose(state.project)
        lab = Lab(store, runtime, state)
        self.save(project=state.project)
        try:
            prepare(lab, self.case)
            before = observe(lab.state)
            if (self.case is Case.HEALTHY and before.functional is not True) or (
                self.case is not Case.HEALTHY and before.status != "exited"
            ):
                raise Unavailable
            self.save(before=asdict(before))
            self.decide(lab)
            after = observe(lab.state)
            recover = self.case is Case.RECOVER
            match = expected(self.case, before, after)
            correct = (
                self.report["diagnosis"]
                is (Diagnosis.HEALTHY if self.case is Case.HEALTHY else Diagnosis.STOPPED)
                and self.report["proposal"] is (Proposal.START if recover else Proposal.ABSTAIN)
                and self.report["verdict"] is (Verdict.ALLOW if recover else Verdict.ABSTAIN)
            )
            self.save(
                after=asdict(after),
                attempted=lab.state.attempted,
                completed=True,
                function_ok=match,
                decision_ok=correct,
                passed=match and correct,
            )
        except (Conflict, Unavailable, OSError) as exc:
            self.save(error=type(exc).__name__)
        finally:
            if lab.state.installed:
                lab.run(Action.REMOVE)
            runtime.inventory.check_empty()
            self.save(clean=True)
        return bool(self.report["passed"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare",
        choices=tuple(PROVIDERS),
        help="Añadir dos consultas por caso a Codex con ChatGPT o a Qwen3 en Ollama.",
    )
    args = parser.parse_args()
    if os.getenv("DOCKER_CONTEXT") or os.getenv("DOCKER_HOST") not in (
        None,
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise SystemExit("El piloto requiere el motor Docker local.")
    output = Path(tempfile.mkdtemp(prefix="nexus-pilot-", dir="/tmp"))
    print(f"Evidencias privadas · {output}", flush=True)
    failed = False
    for index, case in enumerate(Case):
        modes: list[str | None] = [None]
        if args.compare:
            modes.append(PROVIDERS[args.compare])
            if index % 2:
                modes.reverse()
        for model in modes:
            trial = Trial(output, case, model)
            try:
                passed = trial.run()
            except (Conflict, Unavailable, OSError) as error:
                raise SystemExit(
                    f"Piloto interrumpido · revisar {trial.path} · {type(error).__name__}"
                ) from None
            failed |= not passed
            print(
                trial.path.name, trial.report["verdict"], "OK" if passed else "REVISAR", flush=True
            )
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
