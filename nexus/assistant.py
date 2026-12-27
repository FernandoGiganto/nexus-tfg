# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Consultas locales sobre una única instantánea, sin acceso al motor ni a las cuentas."""

import unicodedata
from dataclasses import dataclass

from .domain import State, Status


@dataclass(frozen=True)
class Answer:
    text: str
    review: bool = False


def _normalize(text: str) -> str:
    words = unicodedata.normalize("NFD", text.casefold())
    plain = "".join(c for c in words if not unicodedata.combining(c))
    return " ".join(plain.strip(" ¿?¡!.").split())


def recovery_summary(state: State) -> str:
    if state.status is Status.UNVERIFIED:
        return "Intervención bloqueada. Revisa la identidad de los recursos en Docker."
    if not state.installed:
        return "El plan inicial solo observa."
    if not state.auto:
        return "Solo observación. El arranque es manual."
    if state.attempted:
        return "Intento consumido. No quedan arranques automáticos autorizados."
    return "Queda un intento automático si el contenedor se detiene."


def answer(
    state: State, application: str, label: str, message: str, *, failure: str = ""
) -> Answer:
    query = _normalize(message)
    if query in {"estado", "como esta", "que estado tiene", "esta operativo"}:
        if state.status is Status.DEGRADED and failure:
            return Answer(f"{label} · Degradado. {failure} {recovery_summary(state)}")
        return Answer(f"{label} · {state.status.value}. {recovery_summary(state)}")
    if query in {"recuperacion", "politica", "se recuperara solo", "por que no arranca"}:
        return Answer(recovery_summary(state))
    if query in {"historial", "eventos", "que ha pasado", "que ha ocurrido"}:
        events = [message for _, message in state.events[:5]]
        return Answer("\n".join(events) if events else "Todavía no hay eventos.")
    for verb in ("instala", "instalar", "quiero instalar", "reinstala", "reinstalar"):
        if query in {verb, f"{verb} {_normalize(application)}", f"{verb} {_normalize(label)}"}:
            query = "plan"
            break
    if query in {"plan", "revisar plan", "plan de instalacion"}:
        if state.installed:
            return Answer(f"{label} ya está instalado. Estado actual · {state.status.value}.")
        if state.status is Status.UNVERIFIED:
            return Answer(recovery_summary(state))
        storage = " Se reutilizará el volumen conservado." if state.retained else ""
        return Answer(f"Plan de {label} pendiente de confirmación.{storage}", review=True)
    return Answer(f"Para {label} puedes pedir estado, recuperación, historial o plan.")


def copy_request(message: str, application: str, label: str) -> str | None:
    query = _normalize(message)
    for service in (label, application):
        query = query.removesuffix(" de " + _normalize(service))
    if query in {
        "copias",
        "copias de seguridad",
        "mis copias",
        "ver copias",
        "lista de copias",
        "backups",
    }:
        return "list"
    if query in {
        "restaurar",
        "restaura",
        "restaurar copia",
        "restaura la ultima copia",
        "restaura una copia",
        "restaurar la ultima copia",
        "restaurar una copia",
    }:
        return "restore"
    for verb in ("haz", "hazme", "crea", "crear", "quiero", "quiero hacer", "hacer", "prepara"):
        if query in {
            f"{verb} {item}"
            for item in ("una copia", "copia", "una copia de seguridad", "un backup", "backup")
        }:
            return "create"
    return None
