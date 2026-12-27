#!/bin/sh
# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
set -eu
cd "$(dirname "$0")"
umask 077
. ./scripts/bootstrap.sh

export NEXUS_VERBOSE=0
if [ "${1:-}" = --verbose ]; then
    export NEXUS_VERBOSE=1
    shift
fi
mode=${1:-run}
module=nexus
setup_service=no
export NEXUS_REMOTE=auto
case "$mode" in
    --help) echo "Uso: ./install.sh [--verbose] [--tailscale | --local | --check | --reset-admin | --setup-service | --enable-service | --disable-service | --link-project | --backup | --help]"; echo "Copias · ./install.sh --backup list | create SERVICIO | restore ID NOMBRE"; exit 0 ;;
    --tailscale|--local) export NEXUS_REMOTE="${mode#--}"; mode=run ;;
    --setup-service) setup_service=yes; mode=run ;;
    --link-project) module=nexus.link ;;
    --backup) module=nexus.backup ;;
    run|--check|--reset-admin|--enable-service|--disable-service) ;;
    *) fail "Opción desconocida. Consulta ./install.sh --help." ;;
esac
if [ "$mode" = --backup ]; then
    shift
else
    [ "$#" -le 1 ] || fail "Demasiados argumentos."
    set --
fi
[ "$(uname -s)" = Linux ] || fail "Se requiere Linux."
[ "$(id -u)" != 0 ] || fail "Usa una cuenta sin privilegios de root."
if [ "$mode" = --backup ]; then
    case "${1:-}" in
        create|restore) ;;
        *) exec python3 -B -E -s -m nexus.backup "$@" ;;
    esac
fi
if [ "$mode" = --reset-admin ]; then
    exec python3 -B -E -s -m nexus.recovery
fi
if [ "$mode" = --enable-service ] || [ "$mode" = --disable-service ]; then
    exec /usr/bin/python3 -B -E -s -m nexus.service "$mode"
fi
. /etc/os-release
printf '\n  %sNEXUS ·%s %s\n\n' "$accent" "$reset" "${PRETTY_NAME:-Linux}"
[ -z "${DOCKER_HOST:-}" ] || require_local_endpoint "$DOCKER_HOST"
if [ -n "${DOCKER_CONTEXT:-}" ] || [ -z "${DOCKER_HOST:-}" ]; then
    if command -v docker >/dev/null; then
        inspect_context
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
if [ "$mode" = --link-project ] || [ "$mode" = --backup ]; then
    prepare_packages "$ID:${VERSION_ID:-}" --check
else
    prepare_packages "$ID:${VERSION_ID:-}" "$mode"
fi
python_version=$(python3 --version) || fail "No se pudo ejecutar Python 3."
compose_version=$(docker compose version --short) || fail "No se pudo ejecutar Docker Compose."
completed "$python_version  ·  Compose ${compose_version#v}"
if [ "$mode" != --backup ]; then
    port_check=$(python3 -B -m nexus.preflight) || exit 1
    completed "$port_check"
fi
if [ "$mode" = run ]; then
    start_local_engine
    if [ ! -e "${NEXUS_STATE:-.state}/accounts.json" ]; then
        if [ -t 0 ] && [ -t 1 ] && [ -z "${NEXUS_MODEL+x}" ] && [ -x /usr/local/bin/codex ]; then
            step "Codex usará tu sesión de ChatGPT y cuota solo al elegirlo en el asistente."
            if confirm_change "¿Ofrecer Codex en el panel?"; then export NEXUS_MODEL=codex; fi
        fi
        if [ -d /run/systemd/system ] && [ -S /var/run/docker.sock ] &&
            { [ "$endpoint" = unix:///var/run/docker.sock ] || [ "$endpoint" = unix:///run/docker.sock ]; }; then
            if [ "$setup_service" = no ] && [ -t 0 ] && [ -t 1 ] &&
                confirm_change "¿Dejar NEXUS activo al cerrar la terminal y reiniciar Linux?"; then
                setup_service=yes
            fi
            if [ "$setup_service" = yes ]; then
                step "Crea la cuenta en el navegador y vuelve aquí para autorizar el servicio con sudo."
                set -- --registration-only
            fi
        fi
    fi
    if [ "$setup_service" = yes ] && [ "$#" -eq 0 ]; then
        fail "El alta persistente requiere una instalación nueva, systemd y el socket Docker convencional."
    fi
fi

launch_panel() {
    if [ "$setup_service" = yes ]; then
        # La autorización permanente se solicita desde el instalador con el UID original.
        "$@" || fail "Se interrumpió el alta. No se ha activado el servicio."
        exec /usr/bin/python3 -B -E -s -m nexus.service --enable-service
    fi
    exec "$@"
}
if ! docker info >/dev/null 2>&1; then
    if [ "$endpoint" != unix:///var/run/docker.sock ] || [ ! -S /var/run/docker.sock ] || [ -w /var/run/docker.sock ]; then
        docker_hint
        fail "Comprueba el servicio Docker y el acceso al socket local."
    fi
    [ "$mode" != "--check" ] || fail "La cuenta no tiene acceso de escritura al socket Docker. Ejecuta ./install.sh para revisar el acceso temporal."
    command -v sudo >/dev/null || fail "El acceso temporal al grupo docker requiere sudo."
    printf '%s\n' "El grupo docker permite controlar el anfitrión. Solo se usará en este proceso, sin cambiar tu cuenta."
    if [ "$mode" = --backup ]; then
        confirm_change "¿Usar el grupo docker para esta operación de copia?" || fail "Copia cancelada."
    else
        confirm_change "¿Arrancar NEXUS con el grupo docker mediante sudo?" || fail "Inicio cancelado."
    fi
    step "Solicitando acceso temporal a Docker…"
    # sudo autoriza setpriv. Python se inicia con el UID original y sin elevar privilegios.
    [ -x /usr/bin/setpriv ] || fail "Se necesita setpriv de util-linux."
    launch_panel sudo -- /usr/bin/setpriv --reuid="$(id -u)" --regid=docker --init-groups --no-new-privs \
        /usr/bin/env HOME="$HOME" DOCKER_HOST="$endpoint" NEXUS_PORT="${NEXUS_PORT:-8787}" \
        NEXUS_STATE="${NEXUS_STATE:-$PWD/.state}" NEXUS_MODEL="${NEXUS_MODEL:-}" NEXUS_VERBOSE="$NEXUS_VERBOSE" NEXUS_REMOTE="$NEXUS_REMOTE" \
        /usr/bin/python3 -B -m "$module" "$@"
fi
completed "Motor Docker local accesible."
[ "$mode" != "--check" ] || exit 0
launch_panel python3 -B -m "$module" "$@"
