#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
python3 -c 'import sys; assert sys.version_info >= (3,10)' || { echo "Se necesita Python 3.10 o posterior"; exit 1; }
docker compose version
docker info >/dev/null || { echo "Comprueba el acceso del usuario al motor Docker local"; exit 1; }
exec python3 -m nexus
