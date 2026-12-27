# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
# Funciones POSIX para preparar el anfitrión. No ejecutar este archivo directamente.
# La fuente y el fondo pertenecen al emulador de terminal.
accent= reset= done_mark="✓" next_mark="›"
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
    if [ -z "${NO_COLOR+x}" ]; then
        accent=$(printf '\033[1;33m')
        reset=$(printf '\033[0m')
    fi
    if [ "${NEXUS_NERD:-0}" = 1 ]; then
        done_mark=""
        next_mark=""
    fi
fi

step() {
    printf '  %s%s%s  %s\n' "$accent" "$next_mark" "$reset" "$1"
}

completed() {
    printf '  %s%s%s  %s\n' "$accent" "$done_mark" "$reset" "$1"
}

run_apt() {
    if [ "${NEXUS_VERBOSE:-0}" = 1 ] || [ ! -x /bin/bash ]; then
        sudo apt-get "$@"
    else
        /bin/bash ./scripts/apt-progress.sh "$@"
    fi
}

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

confirm_change() {
    printf '  ?  %s [s/N] ' "$1" >&2
    read -r answer || return 1
    case "$answer" in
        s|S) return 0 ;;
        *) return 1 ;;
    esac
}

is_wsl() {
    [ -z "${WSL_DISTRO_NAME:-}${WSL_INTEROP:-}" ] || return 0
    case "$(uname -r)" in
        *microsoft*|*Microsoft*) return 0 ;;
        *) return 1 ;;
    esac
}

docker_hint() {
    is_wsl || return 0
    printf '%s\n' "WSL · Si usas Docker Desktop, inícialo en Windows y activa esta distribución en Settings > Resources > WSL Integration. Evita instalar otro motor con APT." >&2
}

inspect_context() {
    # La CLI puede escribir su aviso en stdout en lugar de devolver un socket.
    while ! endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}') || [ -z "$endpoint" ]; do
        printf '%s\n' "No se pudo leer el contexto de Docker." >&2
        docker_hint
        if [ "$mode" = run ] && is_wsl && confirm_change "¿Reintentar tras activar la integración?"; then
            hash -r
            continue
        fi
        fail "Comprueba 'docker context inspect' y 'docker version'."
    done
}

require_local_endpoint() {
    case "$1" in
        unix:///*) ;;
        *) docker_hint; fail "NEXUS requiere un socket Unix de Docker local." ;;
    esac
}

prepare_packages() {
    platform=$1
    package_mode=$2
    set --
    if ! command -v python3 >/dev/null; then
        set -- "$@" python3
    else
        python3 -c 'import sys; sys.exit(sys.version_info < (3,10))' ||
            fail "Se necesita Python 3.10 o posterior."
    fi
    if ! command -v docker >/dev/null; then
        set -- "$@" docker.io docker-compose-v2
    elif ! docker compose version >/dev/null 2>&1; then
        # Evitar mezclar paquetes de Ubuntu con Docker CE o instalaciones manuales.
        dpkg-query -W -f='${Status}' docker.io 2>/dev/null | grep -qx 'install ok installed' ||
            fail "Falta Compose. Instala el complemento del mismo proveedor que Docker."
        set -- "$@" docker-compose-v2
    fi
    if [ "$#" -gt 0 ]; then
        printf '  Paquetes pendientes · %s\n' "$*"
        [ "$package_mode" != "--check" ] || fail "Diagnóstico incompleto. Faltan dependencias."
    else
        [ "$package_mode" = run ] && [ ! -e "${NEXUS_STATE:-.state}/accounts.json" ] || return 0
        command -v sudo >/dev/null || return 0
    fi
    case "$platform" in
        ubuntu:22.04|ubuntu:24.04|ubuntu:26.04) ;;
        *) [ "$#" -eq 0 ] && return 0
           fail "La preparación automática requiere Ubuntu 22.04, 24.04 o 26.04. Aporta las dependencias en otra distribución." ;;
    esac
    command -v sudo >/dev/null || fail "La instalación de paquetes requiere sudo."
    if [ "$#" -gt 0 ]; then
        printf '%s\n' "  APT instalará lo que falta. Docker puede iniciar servicios y crear redes."
        confirm_change "¿Continuar con APT?" || fail "Instalación cancelada."
    fi
    upgrade=no
    printf '%s\n' "  Actualizar Ubuntu puede reiniciar servicios o requerir un reinicio."
    if [ "${NEXUS_VERBOSE:-0}" != 1 ]; then
        printf '%s\n' "  Para ver la lista completa, inicia con ./install.sh --verbose."
    fi
    if confirm_change "¿Actualizar los paquetes del sistema con APT?"; then
        upgrade=yes
    elif [ "$#" -eq 0 ]; then
        return 0
    fi
    step "Actualizando los índices de APT…"
    run_apt update --error-on=any || fail "Falló la actualización de índices. Revisa la conexión y los repositorios de APT."
    if [ "$upgrade" = yes ]; then
        step "Actualizando Ubuntu sin retirar paquetes…"
        run_apt --no-remove --with-new-pkgs upgrade || fail "Actualización interrumpida. Revisa el mensaje de APT antes de continuar."
    fi
    if [ "$#" -gt 0 ]; then
        step "APT · Instalando $*…"
        run_apt --no-remove install "$@" || fail "No se completó la instalación. Comprueba los paquetes disponibles y el repositorio Universe."
    fi
    completed "Preparación con APT completada"
    if [ -f /var/run/reboot-required ]; then
        printf '%s\n' "Ubuntu solicita reiniciar. Hazlo cuando puedas interrumpir los servicios."
    fi
}

start_local_engine() {
    [ "$endpoint" = unix:///var/run/docker.sock ] && [ ! -S /var/run/docker.sock ] || return 0
    [ -d /run/systemd/system ] && command -v sudo >/dev/null || return 0
    dpkg-query -W -f='${Status}' docker.io 2>/dev/null | grep -qx 'install ok installed' || return 0
    systemctl is-active --quiet docker.service && return 0
    offer_engine_start
}

offer_engine_start() {
    confirm_change "¿Iniciar Docker con systemd? Puede activar redes y contenedores." || fail "Inicio cancelado."
    step "Iniciando el motor Docker…"
    sudo systemctl start docker.service || fail "No se pudo iniciar Docker. Revisa 'systemctl status docker.service'."
}
