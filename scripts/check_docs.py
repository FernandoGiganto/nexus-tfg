# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Verifica que los enlaces locales del manual y la memoria sobrevivan a las refactorizaciones."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
documents = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
broken = []
for document in documents:
    for target in re.findall(r"\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
        path = target.split("#", 1)[0]
        if not path or path.startswith(("https://", "http://")):
            continue
        resolved = (document.parent / path).resolve()
        if not resolved.is_relative_to(ROOT) or not resolved.exists():
            broken.append(f"{document.relative_to(ROOT)} -> {target}")
if broken:
    raise SystemExit("\n".join(broken))
print(f"Referencias locales verificadas en {len(documents)} documentos.")
