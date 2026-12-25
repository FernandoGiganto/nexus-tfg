#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
python3 -c 'import sys; assert sys.version_info >= (3,10)' || { echo "Se necesita Python 3.10 o posterior"; exit 1; }
# El ejecutor y el panel dependen de rutas y puertos de esta máquina.
if [ -n "${DOCKER_CONTEXT:-}" ] || [ -z "${DOCKER_HOST:-}" ]; then
  endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
else
  endpoint=$DOCKER_HOST
fi
case "$endpoint" in
  unix:///*) ;;
  *) echo "NEXUS requiere un socket Unix de Docker local" >&2; exit 1 ;;
esac
unset DOCKER_CONTEXT
export DOCKER_HOST="$endpoint"
docker compose version
docker info >/dev/null || { echo "Comprueba el acceso del usuario al motor Docker local"; exit 1; }
exec python3 -m nexus
