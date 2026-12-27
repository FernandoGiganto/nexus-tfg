"""Piloto de desarrollo sobre Nginx efímero. Nunca importa el inventario del panel."""

import argparse
import http.client
import os
import tempfile
import time
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from enum import Enum
from pathlib import Path

from nexus.agents import consult
from nexus.application import Conflict, Lab, OwnershipError, Unavailable
from nexus.catalog import NGINX
from nexus.compose import Compose
from nexus.decisions import Diagnosis, Facts, Proposal, Verdict, rules
from nexus.docker_resources import docker, inspect
from nexus.domain import Action, State, Status
from nexus.storage import JsonStore, write_private
from nexus.structured import InvalidResponse
from scripts.pilot_events import subscribe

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


def valid_initial(case: Case, before: Evidence) -> bool:
    return before.functional is True if case is Case.HEALTHY else before.status == "exited"


def expected_events(case: Case) -> list[str]:
    return ["start", "destroy"] if case is Case.RECOVER else ["destroy"]


def decision_ok(case: Case, report: dict[str, object]) -> bool:
    recover = case is Case.RECOVER
    return (
        report["diagnosis"] == (Diagnosis.HEALTHY if case is Case.HEALTHY else Diagnosis.STOPPED)
        and report["proposal"] == (Proposal.START if recover else Proposal.ABSTAIN)
        and report["verdict"] == (Verdict.ALLOW if recover else Verdict.ABSTAIN)
    )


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
            protocol="pilot-2",
            case=case,
            mode=mode,
            model=model,
            image=NGINX.image,
            diagnosis=None,
            proposal=None,
            verdict=None,
            execution_ns=None,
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

        recording_ns = 0
        execution_start = None

        def record_diagnosis(value: Diagnosis) -> None:
            nonlocal recording_ns
            begin = time.monotonic_ns()
            self.save(diagnosis=value)
            recording_ns = time.monotonic_ns() - begin

        def record_verdict(value: Verdict) -> None:
            nonlocal execution_start
            self.save(verdict=value)
            if value is Verdict.ALLOW:
                execution_start = time.monotonic_ns()

        start = time.monotonic_ns()
        try:
            if self.model:
                advice = consult(self.model, facts, record_diagnosis)
            else:
                advice = rules(facts)
                record_diagnosis(advice.diagnosis)
        except (InvalidResponse, Unavailable) as error:
            verdict = Verdict.INVALID if isinstance(error, InvalidResponse) else Verdict.UNAVAILABLE
            duration = time.monotonic_ns() - start
            self.save(verdict=verdict, decision_ns=duration, provider_ns=duration - recording_ns)
            return
        duration = time.monotonic_ns() - start
        self.save(
            proposal=advice.proposal,
            decision_ns=duration,
            provider_ns=duration - recording_ns if self.model else 0,
        )
        try:
            lab.consider(snapshot, advice, record_verdict)
        finally:
            if execution_start is not None:
                self.save(execution_ns=time.monotonic_ns() - execution_start)

    def run(self) -> bool:
        store = JsonStore(self.path)
        state = store.load()
        runtime = Compose(state.project)
        lab = Lab(store, runtime, state)
        self.save(project=state.project)
        try:
            with ExitStack() as stack:
                try:
                    prepare(lab, self.case)
                    if lab.state.resources is None:
                        raise OwnershipError
                    events = stack.enter_context(subscribe(lab.state.resources.container))
                    before = observe(lab.state)
                    if not valid_initial(self.case, before):
                        raise Unavailable
                    self.save(before=asdict(before))
                    self.decide(lab)
                    after = observe(lab.state)
                    self.save(after=asdict(after), attempted=lab.state.attempted)
                finally:
                    if lab.state.installed:
                        lab.run(Action.REMOVE)
                    runtime.inventory.check_empty()
                    self.save(clean=True)
                actions = events.read()
            match = expected(self.case, before, after)
            correct = decision_ok(self.case, self.report)
            counted = actions == expected_events(self.case)
            self.save(
                events=actions,
                events_ok=counted,
                completed=True,
                function_ok=match,
                decision_ok=correct,
                passed=match and correct and counted,
            )
        except (Conflict, Unavailable, OSError) as exc:
            self.save(error=type(exc).__name__)
            if not self.report["clean"]:
                raise
        return bool(self.report["passed"])


def require_local_docker() -> None:
    if os.getenv("DOCKER_CONTEXT") or os.getenv("DOCKER_HOST") not in (
        None,
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise SystemExit("El piloto requiere el motor Docker local.")
    if docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}") not in (
        "unix:///var/run/docker.sock",
        "unix:///run/docker.sock",
    ):
        raise SystemExit("El piloto requiere el contexto local de Docker.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare",
        choices=tuple(PROVIDERS),
        help="Añadir dos consultas por caso a Codex con ChatGPT o a Qwen3 en Ollama.",
    )
    args = parser.parse_args()
    require_local_docker()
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
