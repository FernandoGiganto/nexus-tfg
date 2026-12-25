#!/bin/sh
set -eu
cd "$(dirname "$0")"
ruff check nexus tests
ruff format --check nexus tests
python3 -m mypy nexus
sh -n install.sh
node --check web/app.js
node --check tests/browser.cjs
python3 -m unittest discover -s tests -v
