# NEXUS · Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR.
"""Configuración cerrada de Gitea y alta local del primer administrador."""

import re
from typing import Any

from .application import FirstLogin, Unavailable
from .docker_resources import docker

CONFIG = "/var/lib/gitea/custom/conf/app.ini"
ADMIN = "nexus-admin"

# El secreto se genera dentro del volumen. Ninguna clave pasa por la plantilla.
START = """umask 077
cd /var/lib/gitea
if [ ! -e secret ]; then
    test ! -e custom/conf/app.ini && test ! -e data/gitea.db || exit 1
    gitea generate secret SECRET_KEY > secret
fi
test -s secret
exec /usr/local/bin/docker-entrypoint.sh"""


def settings() -> dict[str, Any]:
    return dict(
        entrypoint=["/usr/bin/dumb-init", "--", "sh", "-ec"],
        command=[START],
        tmpfs=[
            "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
            "/etc/gitea:rw,noexec,nosuid,nodev,size=1m,mode=0700,uid=1000,gid=1000",
        ],
        environment={
            "GITEA_APP_INI": CONFIG,
            "GITEA__database__DB_TYPE": "sqlite3",
            "GITEA__security__SECRET_KEY_URI": "file:/var/lib/gitea/secret",
            "GITEA__security__INSTALL_LOCK": "true",
            "GITEA__server__DISABLE_SSH": "true",
            "GITEA__server__OFFLINE_MODE": "true",
            "GITEA__server__PUBLIC_URL_DETECTION": "auto",
            "GITEA__service__DISABLE_REGISTRATION": "true",
            "GITEA__service__REQUIRE_SIGNIN_VIEW": "true",
            "GITEA__repository__FORCE_PRIVATE": "true",
            "GITEA__actions__ENABLED": "false",
            "GITEA__packages__ENABLED": "false",
        },
    )


def provision(container: str) -> FirstLogin:
    result = docker(
        "container",
        "exec",
        container,
        "gitea",
        "-c",
        CONFIG,
        "admin",
        "user",
        "create",
        "--username",
        ADMIN,
        "--email",
        "admin@example.invalid",
        "--admin",
        "--random-password",
        "--random-password-length",
        "32",
        "--must-change-password=true",
    )
    passwords = re.findall(r"^generated random password is '([!-~]{32})'$", result, re.MULTILINE)
    if len(passwords) != 1:
        raise Unavailable
    return FirstLogin(ADMIN, passwords[0])
