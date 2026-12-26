#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
. ./scripts/bootstrap.sh

mode=${1:-run}
module=nexus
case "$mode" in
    --help) echo "Uso: ./install.sh [--check | --reset-admin | --enable-service | --disable-service | --link-project | --help]"; exit 0 ;;
    --link-project) module=nexus.link ;;
    run|--check|--reset-admin|--enable-service|--disable-service) ;;
    *) fail "Opción desconocida. Consulta ./install.sh --help." ;;
esac
[ "$#" -le 1 ] || fail "Demasiados argumentos."
[ "$(uname -s)" = Linux ] || fail "Se requiere Linux."
[ "$(id -u)" != 0 ] || fail "Usa una cuenta sin privilegios de root."
if [ "$mode" = --reset-admin ]; then
    exec python3 -B -E -s -m nexus.recovery
fi
if [ "$mode" = --enable-service ] || [ "$mode" = --disable-service ]; then
    exec /usr/bin/python3 -B -E -s -m nexus.service "$mode"
fi
. /etc/os-release
printf 'NEXUS · %s\n' "${PRETTY_NAME:-Linux}"
[ -z "${DOCKER_HOST:-}" ] || require_local_endpoint "$DOCKER_HOST"
if [ -n "${DOCKER_CONTEXT:-}" ] || [ -z "${DOCKER_HOST:-}" ]; then
    if command -v docker >/dev/null; then
        # La CLI puede escribir el aviso en stdout, capturado por la asignación.
        if ! endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}') || [ -z "$endpoint" ]; then
            docker_hint
            fail "No se pudo leer el contexto de Docker. Comprueba 'docker context inspect' y 'docker version'."
        fi
    else
        docker_hint
        [ -z "${DOCKER_CONTEXT:-}" ] || fail "No se puede validar el contexto Docker."
        endpoint=unix:///var/run/docker.sock
    fi
else
    endpoint=$DOCKER_HOST
fi
require_local_endpoint "$endpoint"
unset DOCKER_CONTEXT
export DOCKER_HOST="$endpoint"
if [ "$mode" = --link-project ]; then
    prepare_packages "$ID:${VERSION_ID:-}" --check
else
    prepare_packages "$ID:${VERSION_ID:-}" "$mode"
fi
python3 --version
docker compose version
python3 -B -m nexus.preflight
if ! docker info >/dev/null 2>&1; then
    docker_hint
    [ "$mode" != "--check" ] || fail "El usuario no tiene acceso al motor Docker o el servicio está detenido."
    [ "$endpoint" = unix:///var/run/docker.sock ] && [ -S /var/run/docker.sock ] &&
        [ ! -w /var/run/docker.sock ] && command -v sudo >/dev/null ||
        fail "Comprueba el servicio Docker y el acceso al socket local."
    printf '%s\n' "El grupo docker permite controlar el anfitrión. Solo se usará en este proceso, sin cambiar tu cuenta."
    confirm_change "¿Arrancar NEXUS con el grupo docker mediante sudo?" || fail "Inicio cancelado."
    # sudo autoriza setpriv. Python se inicia con el UID original y sin elevar privilegios.
    [ -x /usr/bin/setpriv ] || fail "Se necesita setpriv de util-linux."
    exec sudo -- /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs \
        /usr/bin/env HOME="$HOME" DOCKER_HOST="$endpoint" NEXUS_PORT="${NEXUS_PORT:-8787}" \
        NEXUS_STATE="${NEXUS_STATE:-$PWD/.state}" NEXUS_MODEL="${NEXUS_MODEL:-}" \
        /usr/bin/python3 -B -m "$module"
fi
printf '%s\n' "Motor Docker local accesible."
[ "$mode" != "--check" ] || exit 0
exec python3 -B -m "$module"
