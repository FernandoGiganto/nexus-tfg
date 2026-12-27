# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Plantillas cerradas y comprobaciones de disponibilidad de cada aplicación."""

import json
from dataclasses import dataclass

from .domain import Site

MAX_HTML_BYTES = 32 * 1024


@dataclass(frozen=True)
class ExtraCheck:
    key: str
    label: str
    path: str
    status: int
    failure: str
    markers: tuple[bytes, ...] = ()

    def accepts(self, status: int, content_type: str, body: bytes) -> bool:
        if status != self.status or len(body) > MAX_HTML_BYTES:
            return False
        if not self.markers:
            return True
        return content_type == "text/html" and all(marker in body for marker in self.markers)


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
    version: str
    upstream: str
    basic_label: str
    extra: ExtraCheck
    extended: bool = False
    previous: str | None = None
    older: tuple[tuple[str, str], ...] = ()
    data_path: str | None = None
    storage: str = ""
    icon: str = "server"
    notice: str = "La política se activa tras verificar la respuesta HTTP."

    @property
    def check_label(self) -> str:
        return self.extra.label if self.extended else self.basic_label

    def accepts(self, image: str) -> bool:
        return image in (self.image, self.previous) or any(image == ref for ref, _ in self.older)

    @property
    def persistent(self) -> bool:
        return self.data_path is not None


PREVIOUS_NGINX = (
    "nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10"
)
NGINX = Recipe(
    "Nginx",
    "nginx:1.30.9-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce",
    8080,
    "101:101",
    64,
    32,
    "/",
    6,
    "1.30.9",
    "nginx",
    basic_label="Contenido",
    extra=ExtraCheck(
        "not-found",
        "Contenido y 404",
        "/nexus-absent",
        404,
        "No se pudo verificar el 404 de una ruta inexistente.",
    ),
    previous=PREVIOUS_NGINX,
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
    "2.5.13",
    "louislam/uptime-kuma",
    basic_label="API de entrada",
    extra=ExtraCheck(
        "dashboard",
        "API y panel web",
        "/dashboard",
        200,
        "No se pudo verificar el panel de Kuma.",
        (b'id="app"', b"Uptime Kuma"),
    ),
    data_path="/app/data",
    storage="SQLite",
    icon="radar",
    notice="Crea el administrador de Kuma al terminar. Retirar el servicio conserva sus datos.",
)
GITEA = Recipe(
    "Gitea",
    "docker.gitea.com/gitea:28.5.0-rootless@sha256:90653821ae0010ec43d8cc186521dc4a967f24c48b28cece3200468e5409da06",
    3000,
    "1000:1000",
    512,
    192,
    "/api/healthz",
    45,
    "28.5.0",
    "go-gitea/gitea",
    basic_label="Base de datos y caché",
    extra=ExtraCheck(
        "login",
        "Datos, caché y acceso",
        "/user/login",
        200,
        "No se pudo verificar el formulario de acceso de Gitea.",
        (b'name="user_name"', b'name="password"', b'type="password"'),
    ),
    data_path="/var/lib/gitea",
    storage="SQLite",
    icon="layers",
    notice="Repositorios privados. Al terminar verás la contraseña inicial una sola vez.",
)
CATALOG = {Site.FIRST: NGINX, Site.SECOND: NGINX, Site.KUMA: KUMA, Site.GITEA: GITEA}


def label(site: Site) -> str:
    return {Site.FIRST: "Sitio 1", Site.SECOND: "Sitio 2"}.get(site, CATALOG[site].name)


def matches(recipe: Recipe, project: str, body: bytes) -> bool:
    if recipe.upstream == NGINX.upstream:
        return body.strip() == project.encode()
    if recipe.upstream not in (GITEA.upstream, KUMA.upstream) or len(body) > 1024:
        return False
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        return False
    if not isinstance(payload, dict):
        return False
    if recipe.upstream == GITEA.upstream:
        checks = payload.get("checks")
        if payload.get("status") != "pass" or not isinstance(checks, dict):
            return False
        for key in ("database:ping", "cache:ping"):
            entries = checks.get(key)
            if (
                not isinstance(entries, list)
                or not entries
                or not all(
                    isinstance(entry, dict) and entry.get("status") == "pass" for entry in entries
                )
            ):
                return False
        return True
    if payload.get("type") == "entryPage" and "entryPage" in payload:
        # Antes de configurar una página de entrada Kuma devuelve null.
        return payload["entryPage"] is None or isinstance(payload["entryPage"], str)
    slug = payload.get("statusPageSlug")
    return payload.get("type") == "statusPageMatchedDomain" and isinstance(slug, str) and bool(slug)
