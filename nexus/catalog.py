"""Plantillas cerradas y comprobaciones de disponibilidad de cada aplicación."""

import json
from dataclasses import dataclass

from .domain import Site


@dataclass(frozen=True)
class Recipe:
    name: str
    image: str
    port: int
    user: str
    memory_mb: int
    processes: int
    path: str
    retries: int
    persistent: bool = False


NGINX = Recipe(
    "Nginx",
    "nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10",
    8080,
    "101:101",
    64,
    32,
    "/",
    6,
)
KUMA = Recipe(
    "Uptime Kuma",
    "louislam/uptime-kuma:2.5.13-slim-rootless@sha256:fcd08ebd043fbd3ab05a5d58d908d64fe72d05afab67aa0616aa7e623c4bd227",
    3001,
    "1000:1000",
    384,
    128,
    "/api/entry-page",
    35,
    persistent=True,
)
CATALOG = {Site.FIRST: NGINX, Site.SECOND: NGINX, Site.KUMA: KUMA}


def matches(recipe: Recipe, project: str, body: bytes) -> bool:
    if recipe == NGINX:
        return body.strip() == project.encode()
    if recipe != KUMA or len(body) > 1024:
        return False
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(payload, dict):
        return False
    if payload.get("type") == "entryPage" and "entryPage" in payload:
        # Antes de configurar una página de entrada Kuma devuelve null.
        return payload["entryPage"] is None or isinstance(payload["entryPage"], str)
    slug = payload.get("statusPageSlug")
    return payload.get("type") == "statusPageMatchedDomain" and isinstance(slug, str) and bool(slug)
