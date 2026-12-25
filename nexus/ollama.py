import http.client
import json

from .application import Unavailable
from .assistant import recovery_summary
from .domain import State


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
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        payload = dict(
            model=model,
            prompt=prompt,
            stream=False,
            think=False,
            options={"temperature": 0, "num_predict": 256},
        )
        conn.request(
            "POST", "/api/generate", json.dumps(payload), {"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable
        raw = response.read(65537)
        if len(raw) > 65536:
            raise Unavailable
        text = json.loads(raw)["response"]
        if not isinstance(text, str) or not text.strip():
            raise Unavailable
        return {"report": text[:2000], "status": state.status.value}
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
