# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Lectura acotada de boletines de proveedores. Los documentos nunca deciden qué ejecutar."""

import http.client
import json
import re
from dataclasses import dataclass

MAX_BYTES = 2 * 1024 * 1024
REPOSITORIES = frozenset({"louislam/uptime-kuma", "go-gitea/gitea", "moby/moby", "docker/compose"})
VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"


@dataclass(frozen=True)
class Notice:
    identifier: str
    url: str
    severity: str
    fixed: str | None
    uncertain: bool


def version(text: str) -> tuple[int, ...]:
    if not re.fullmatch(VERSION, text):
        raise ValueError("Versión no reconocida")
    return tuple(map(int, text.split(".")))


def affected(installed: str, interval: object) -> bool | None:
    """Solo interpreta conjunciones de comparaciones explícitas de versiones finales."""
    if not isinstance(interval, str) or len(interval) > 180:
        return None
    current = version(installed)
    limits = re.fullmatch(rf"\s*({VERSION})\s*-\s*({VERSION})\s*", interval)
    if limits:
        return version(limits[1]) <= current <= version(limits[2])
    terms = interval.replace("&&", ",").split(",")
    results = []
    operators = set()
    for term in terms:
        match = re.fullmatch(rf"\s*(<=|>=|=|<|>)?\s*v?({VERSION})\s*", term)
        if not match:
            # Una cota inferior abreviada incluye desde la primera versión de la rama.
            partial = re.fullmatch(r"\s*>=\s*v?(\d{1,5}(?:\.\d{1,5})?)\s*", term)
            if not partial:
                return None
            return affected(
                installed,
                interval.replace(term, ">=" + partial[1] + ".0" * (2 - partial[1].count(".")), 1),
            )
        operator = (match[1] or "=")[0]
        if operator in operators or (operator == "=" and len(terms) > 1):
            return None
        operators.add(operator)
        bound = version(match[2])
        results.append(
            {
                "<": current < bound,
                "<=": current <= bound,
                ">": current > bound,
                ">=": current >= bound,
                "=": current == bound,
            }[match[1] or "="]
        )
    return all(results)


def github_notices(repo: str, installed: str, body: bytes) -> list[Notice]:
    rows = json.loads(body)
    if not isinstance(rows, list) or len(rows) > 30:
        raise ValueError
    notices = []
    for row in rows:
        if not isinstance(row, dict) or row.get("state") != "published":
            raise ValueError
        if row.get("withdrawn_at"):
            continue
        key = row.get("ghsa_id")
        if not isinstance(key, str) or not re.fullmatch(
            r"GHSA-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}", key
        ):
            raise ValueError
        severity = row.get("severity")
        if severity not in ("low", "medium", "high", "critical"):
            severity = "unknown"
        entries = row.get("vulnerabilities")
        if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
            raise ValueError
        if repo == "moby/moby" and entries:
            entries = [
                e
                for e in entries
                if isinstance(e.get("package"), dict)
                and e["package"].get("name")
                in ("Docker Engine", "github.com/docker/docker", "", None)
            ]
            if not entries:
                continue
        decisions = [affected(installed, e.get("vulnerable_version_range")) for e in entries]
        if decisions and all(item is False for item in decisions):
            continue
        fixes = {
            e.get("patched_versions")
            for e, decision in zip(entries, decisions, strict=True)
            if decision is True and isinstance(e.get("patched_versions"), str)
        }
        fixed = next(iter(fixes)) if len(fixes) == 1 else None
        if not fixed or not re.fullmatch(rf"v?{VERSION}", fixed):
            fixed = None
        if fixed and version(installed) >= version(fixed.removeprefix("v")):
            # Un intervalo abierto y una corrección ya incluida son datos contradictorios.
            fixed = None
            decisions = [None]
        notices.append(
            Notice(
                key,
                f"https://github.com/{repo}/security/advisories/{key}",
                severity,
                fixed,
                True not in decisions,
            )
        )
    return notices


def nginx_notices(installed: str, body: bytes) -> list[Notice]:
    current = version(installed)
    notices = []
    records = body.decode().split("<li><p>")[1:31]
    if not records:
        raise ValueError
    for block in records:
        text = re.sub(r"<[^>]{0,1024}>", " ", block.split("</p>", 1)[0])
        if len(text) > 2048:
            raise ValueError
        key = re.search(r"CVE-[0-9]{4}-[0-9]{4,10}", text)
        if not key:
            raise ValueError
        values = re.search(r"Not vulnerable:\s*([0-9.,+ ]{1,256})Vulnerable:\s*(.*)", text)
        hit = None
        fixed = None
        if values:
            ranges = [affected(installed, r) for r in values[2].split(",")]
            fixes = re.findall(rf"({VERSION})\+", values[1])
            if None not in ranges:
                hit = any(ranges)
                # Una rama estable puede incorporar el arreglo antes que la rama principal.
                if any(version(f)[:2] == current[:2] and version(f) <= current for f in fixes):
                    hit = False
                fixed = next((f for f in reversed(fixes) if version(f) > current), None)
        if hit is not False:
            notices.append(
                Notice(
                    key[0],
                    "https://nginx.org/en/security_advisories.html",
                    "unknown",
                    fixed,
                    hit is None,
                )
            )
    return notices


def fetch(source: str, installed: str) -> list[Notice]:
    version(installed)
    if source == "nginx":
        host, path = "nginx.org", "/en/security_advisories.html"
    elif source in REPOSITORIES:
        host = "api.github.com"
        path = f"/repos/{source}/security-advisories?state=published&per_page=30"
    else:
        raise ValueError
    conn = http.client.HTTPSConnection(host, timeout=8)
    try:
        conn.request(
            "GET", path, headers={"User-Agent": "Nexus-TFG", "Accept-Encoding": "identity"}
        )
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError
    finally:
        conn.close()
    if source == "nginx":
        return nginx_notices(installed, body)
    return github_notices(source, installed, body)
