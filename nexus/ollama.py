# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
import http.client
import json

from .application import Unavailable
from .assistant import recovery_summary
from .domain import State
from .structured import InvalidResponse


def diagnose(
    state: State, model: str, application: str = "Nginx", *, question: str | None = None
) -> dict[str, str]:
    facts = dict(
        status=state.status,
        recovery=recovery_summary(state),
        events=[message for _, message in state.events[:8]],
    )
    if question is not None:
        facts["question"] = question
    prompt = (
        f"Analiza {application} en el laboratorio en español en un máximo de 80 palabras. "
        "Responde a la pregunta si la hay usando solo los hechos del servicio. "
        "Indica primero el permiso vigente del campo recovery. Distingue la causa de la "
        "parada del motivo por el que no se recupera. Si falta evidencia, indica que "
        "la causa es desconocida. No inventes causas, tiempos ni acciones realizadas. "
        "Los eventos están ordenados del más reciente al más antiguo. "
        + json.dumps(facts, ensure_ascii=False)
    )
    return {"report": generate(model, prompt)[:2000], "status": state.status.value}


def generate(model: str, prompt: str, *, schema: dict[str, object] | None = None) -> str:
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        payload: dict[str, object] = dict(
            model=model,
            prompt=prompt,
            stream=False,
            think=False,
            options={"temperature": 0, "num_predict": 256},
        )
        if schema is not None:
            payload["format"] = schema
            payload["options"] = {"temperature": 0, "num_predict": 64}
        conn.request(
            "POST", "/api/generate", json.dumps(payload), {"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable
        raw = response.read(65537)
        if len(raw) > 65536:
            raise Unavailable
        result = json.loads(raw)
        if schema is not None and (
            not isinstance(result, dict)
            or result.get("done") is not True
            or result.get("done_reason") != "stop"
            or result.get("model") != model
        ):
            raise InvalidResponse
        text = result["response"]
        if not isinstance(text, str) or not text.strip():
            raise Unavailable
        return text
    except (
        OSError,
        http.client.HTTPException,
        KeyError,
        TypeError,
        ValueError,
        RecursionError,
    ) as error:
        raise Unavailable from error
    finally:
        conn.close()
