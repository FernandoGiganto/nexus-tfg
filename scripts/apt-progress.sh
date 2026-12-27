#!/bin/bash
# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
# Solo se filtra la salida estándar. APT conserva stdin y sudo conserva su terminal.
set -uo pipefail

apt_progress() {
    local line status active=0 downloads=0 unpacked=0 configured=0
    local interactive=0
    if [[ -t 1 && ${TERM:-dumb} != dumb ]]; then interactive=1; fi

    while :; do
        # Una pregunta puede llegar sin salto de línea. No esperar al usuario
        # para mostrarla ni decidir en su nombre.
        if IFS= read -r -t 0.2 line; then
            case "$line" in
                Get:[0-9]*|Des:[0-9]*) ((downloads+=1)) ;;
                Unpacking\ *|Desempaquetando\ *) ((unpacked+=1)) ;;
                Setting\ up\ *|Configurando\ *) ((configured+=1)) ;;
                Hit:[0-9]*|Obj:[0-9]*|"(Reading database "*|"(Leyendo la base de datos "*|\
                "Preparing to unpack "*|"Preparando para desempaquetar "*|\
                "Processing triggers for "*|"Procesando disparadores para "*|\
                "Selecting previously unselected package "*|"Seleccionando el paquete "*|\
                "Reading package lists..."*|"Leyendo lista de paquetes..."*|\
                "Building dependency tree..."*|"Creando árbol de dependencias..."*|\
                "Reading state information..."*|"Leyendo la información de estado..."*|\
                "Calculating upgrade..."*|"Calculando la actualización..."*) continue ;;
                *)
                    if (( active )); then printf '\n'; active=0; fi
                    printf '%s\n' "$line"
                    continue ;;
            esac
            if (( interactive )); then
                if (( unpacked || configured )); then
                    printf '\r\033[K     Desempaquetados %d  ·  Configurados %d' "$unpacked" "$configured"
                else
                    printf '\r\033[K     Descargas %d' "$downloads"
                fi
                active=1
            fi
        else
            status=$?
            if [[ -n $line ]]; then
                if (( active )); then printf '\n'; active=0; fi
                printf '%s' "$line"
            fi
            if (( status <= 128 )); then break; fi
        fi
    done
    if (( active )); then printf '\n'; fi
}

# No usar -qq, que también aprueba la operación. Las advertencias van por stderr.
sudo apt-get "$@" -o APT::Get::Show-Upgraded=false -o Dpkg::Use-Pty=0 | apt_progress
