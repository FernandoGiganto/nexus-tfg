# Funciones POSIX para preparar el anfitrión. No ejecutar este archivo directamente.
fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

confirm_change() {
    printf '%s [s/N] ' "$1" >&2
    read -r answer || return 1
    case "$answer" in
        s|S) return 0 ;;
        *) return 1 ;;
    esac
}

docker_hint() {
    if [ -z "${WSL_DISTRO_NAME:-}${WSL_INTEROP:-}" ]; then
        case "$(uname -r)" in
            *microsoft*|*Microsoft*) ;;
            *) return 0 ;;
        esac
    fi
    printf '%s\n' "WSL · Si usas Docker Desktop, inícialo en Windows y activa esta distribución en Settings > Resources > WSL Integration. Evita instalar otro motor con APT." >&2
}

require_local_endpoint() {
    case "$1" in
        unix:///*) ;;
        *) docker_hint; fail "NEXUS requiere un socket Unix de Docker local." ;;
    esac
}

prepare_packages() {
    platform=$1
    mode=$2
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
    [ "$#" -gt 0 ] || return 0
    printf 'Paquetes pendientes · %s\n' "$*"
    [ "$mode" != "--check" ] || fail "Diagnóstico incompleto. Faltan dependencias."
    [ "$platform" = "ubuntu:24.04" ] ||
        fail "La preparación automática requiere Ubuntu 24.04. Puedes aportar las dependencias en otra distribución."
    command -v sudo >/dev/null || fail "La instalación de paquetes requiere sudo."
    printf '%s\n' "APT actualizará su índice e instalará las dependencias. Docker puede iniciar su servicio y crear redes."
    confirm_change "¿Continuar con APT?" || fail "Instalación cancelada."
    sudo apt-get update
    sudo apt-get --no-remove install "$@"
}
