# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Decisión de parcheo sobre una transición que ya está en el catálogo local."""

from dataclasses import dataclass
from enum import Enum

from .domain import Status


@dataclass(frozen=True)
class PatchFacts:
    status: Status
    applicable: bool
    permitted: bool


class PatchDiagnosis(str, Enum):
    READY = "ready"
    NO_CHANGE = "no_change"
    UNHEALTHY = "unhealthy"


class PatchProposal(str, Enum):
    PATCH = "patch"
    ABSTAIN = "abstain"


@dataclass(frozen=True)
class PatchAdvice:
    diagnosis: PatchDiagnosis
    proposal: PatchProposal


class PatchVerdict(str, Enum):
    ALLOW = "allow"
    ABSTAIN = "abstain"
    INVALID = "invalid"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    DISAGREEMENT = "disagreement"
    UNHEALTHY = "unhealthy"
    INAPPLICABLE = "inapplicable"
    FORBIDDEN = "forbidden"


def patch_rules(facts: PatchFacts) -> PatchAdvice:
    if facts.status is not Status.HEALTHY:
        return PatchAdvice(PatchDiagnosis.UNHEALTHY, PatchProposal.ABSTAIN)
    if not facts.applicable:
        return PatchAdvice(PatchDiagnosis.NO_CHANGE, PatchProposal.ABSTAIN)
    proposal = PatchProposal.PATCH if facts.permitted else PatchProposal.ABSTAIN
    return PatchAdvice(PatchDiagnosis.READY, proposal)


def authorize_patch(facts: PatchFacts, advice: PatchAdvice) -> PatchVerdict:
    if advice.proposal is PatchProposal.ABSTAIN:
        return PatchVerdict.ABSTAIN
    if advice.proposal is not PatchProposal.PATCH:
        return PatchVerdict.INVALID
    if advice.diagnosis is not PatchDiagnosis.READY:
        return PatchVerdict.DISAGREEMENT
    if facts.status is not Status.HEALTHY:
        return PatchVerdict.UNHEALTHY
    if not facts.applicable:
        return PatchVerdict.INAPPLICABLE
    if not facts.permitted:
        return PatchVerdict.FORBIDDEN
    return PatchVerdict.ALLOW
