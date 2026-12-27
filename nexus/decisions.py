# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Observaciones compartidas por reglas y agentes y autorización independiente."""

from dataclasses import dataclass
from enum import Enum

from .domain import State, Status


@dataclass(frozen=True)
class Facts:
    status: Status
    installed: bool
    auto: bool
    attempted: bool

    @classmethod
    def from_state(cls, state: State) -> "Facts":
        return cls(state.status, state.installed, state.auto, state.attempted)


class Diagnosis(str, Enum):
    HEALTHY = "healthy"
    STOPPED = "stopped"
    UNKNOWN = "unknown"


class Proposal(str, Enum):
    START = "start"
    ABSTAIN = "abstain"


class Verdict(str, Enum):
    ALLOW = "allow"
    ABSTAIN = "abstain"
    UNAVAILABLE = "unavailable"
    INVALID = "invalid"
    DISAGREEMENT = "disagreement"
    NOT_STOPPED = "not_stopped"
    OBSERVE = "observe"
    SPENT = "spent"
    STALE = "stale"


@dataclass(frozen=True)
class Advice:
    diagnosis: Diagnosis
    proposal: Proposal


def rules(facts: Facts) -> Advice:
    diagnosis = {Status.STOPPED: Diagnosis.STOPPED, Status.HEALTHY: Diagnosis.HEALTHY}.get(
        facts.status, Diagnosis.UNKNOWN
    )
    if diagnosis is Diagnosis.STOPPED and facts.installed and facts.auto and not facts.attempted:
        return Advice(diagnosis, Proposal.START)
    return Advice(diagnosis, Proposal.ABSTAIN)


def authorize(state: State, advice: Advice) -> Verdict:
    if advice.proposal is Proposal.ABSTAIN:
        return Verdict.ABSTAIN
    if advice.proposal is not Proposal.START:
        return Verdict.INVALID
    if advice.diagnosis is not Diagnosis.STOPPED:
        return Verdict.DISAGREEMENT
    if state.permits_recovery():
        return Verdict.ALLOW
    if not state.installed or state.status is not Status.STOPPED:
        return Verdict.NOT_STOPPED
    if not state.auto:
        return Verdict.OBSERVE
    return Verdict.SPENT
