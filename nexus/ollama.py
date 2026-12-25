import http.client
import json

from .application import Unavailable
from .domain import State


def diagnose(state: State, model: str, application: str = "Nginx") -> dict[str, str]:
    facts = dict(
        status=state.status,
        auto=state.auto,
        attempted=state.attempted,
        events=[message for _, message in state.events[:8]],
    )
    prompt = (
        f"Analiza {application} en el laboratorio en español en un máximo de 80 palabras. "
        "Distingue observaciones, causa probable y siguiente comprobación. "
        "No afirmes haber ejecutado acciones. Si faltan pruebas, indícalo. "
        "Los eventos están ordenados del más reciente al más antiguo. "
        "auto autoriza un arranque y attempted indica si se ha consumido. "
        + json.dumps(facts, ensure_ascii=False)
    )
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=60)
    try:
        payload = dict(
            model=model, prompt=prompt, stream=False, options={"temperature": 0, "num_predict": 256}
        )
        conn.request(
            "POST", "/api/generate", json.dumps(payload), {"Content-Type": "application/json"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise Unavailable
        text = json.loads(response.read(65536))["response"]
        if not isinstance(text, str) or not text.strip():
            raise Unavailable
        return {"report": text[:2000], "status": state.status.value}
    except (OSError, http.client.HTTPException, KeyError, TypeError, ValueError) as error:
        raise Unavailable from error
    finally:
        conn.close()
