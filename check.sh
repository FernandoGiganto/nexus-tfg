#!/bin/sh
# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
set -eu
cd "$(dirname "$0")"
ruff check nexus tests scripts
ruff format --check nexus tests scripts
python3 -m mypy --explicit-package-bases nexus scripts/vm_panel.py scripts/pilot.py scripts/pilot_events.py scripts/pilot_results.py scripts/maintenance.py
sh -n install.sh
sh -n scripts/bootstrap.sh
bash -n scripts/apt-progress.sh
bash -n scripts/test-vm.sh
python3 scripts/check_docs.py
node --check web/app.js
node --check tests/browser.cjs
python3 -m unittest discover -s tests -v
