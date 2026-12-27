# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Contrato compartido para las respuestas de un solo campo de texto."""

import json


class InvalidResponse(Exception):
    """El proveedor respondió fuera del contrato de salida estructurada."""


def single_text(raw: str, field: str) -> str:
    try:
        # Preservar cada par para rechazar claves repetidas, incluso si tienen el mismo valor.
        pairs = json.loads(raw, object_pairs_hook=tuple)
    except (ValueError, RecursionError) as error:
        raise InvalidResponse from error
    if not isinstance(pairs, tuple) or len(pairs) != 1:
        raise InvalidResponse
    key, value = pairs[0]
    if key != field or not isinstance(value, str) or not value.strip() or len(value) > 2000:
        raise InvalidResponse
    return value
