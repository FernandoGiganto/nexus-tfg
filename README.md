# NEXUS · Laboratorio de servicios

Trabajo de Fin de Estudio del Grado en Ingeniería Informática de UNIR. El prototipo permite estudiar la recuperación de servicios Docker Compose mediante reglas y agentes de IA. La versión 0.11 incorpora dos roles de Codex en un piloto de recuperación y mantiene las reglas como referencia. El administrador puede consultar el estado, preparar un plan de instalación y consultar a Codex o a un modelo local. Los dos sitios Nginx, Uptime Kuma y Gitea son casos de prueba para evaluar políticas, permisos y persistencia. El objetivo es que cada usuario elija los servicios de su servidor.

[Manual con capturas](docs/manual/README.md) · [Memoria del TFG en LaTeX](docs/memoria/README.md) · [Arquitectura](ARQUITECTURA.md) · [Seguridad](SECURITY.md)

## Primera prueba en una VM Linux

Usa una VM privada, Git y una cuenta sin privilegios de root. En Ubuntu 22.04, 24.04 y 26.04 el instalador propone instalar con APT lo que falte y pregunta por separado si quieres actualizar los paquetes del sistema. El recorrido completo se comprueba en Ubuntu Server 24.04. La [prueba en Ubuntu 24.04.5](https://github.com/FernandoGiganto/nexus-tfg/actions/runs/51864846762) verificó la persistencia de un perfil, la importación de manifiestos de prueba, la sustitución de Nginx por la imagen corregida, la reinstalación de Kuma y Gitea con datos y la recuperación del único sitio Nginx autorizado tras reiniciar la VM. En otros Linux aporta Python 3.10 o posterior, Docker Engine local y el complemento Compose. Ejecuta `./install.sh --check` si quieres revisar requisitos sin instalar ni arrancar el panel.

La terminal resume la preparación y mantiene visibles las confirmaciones y los avisos. Usa `./install.sh --verbose` para ver el detalle de APT y de la descarga de Docker. [Opciones de terminal](docs/manual/README.md#salida-de-terminal). El primer arranque descarga la imagen oficial de Python fijada por digest. El ejecutor necesita un socket Unix local de Docker. El panel se inicia en un contenedor desechable y solo recibe el código HTTP y los recursos web en modo de lectura. Mantén el estado fuera de web/ y conserva permisos de lectura para el UID 65532 en esos recursos.

```sh
git clone https://github.com/FernandoGiganto/nexus-tfg.git
cd nexus-tfg
./install.sh
```

**Para usar NEXUS sin volver a abrir la terminal**, acepta el arranque automático durante la primera instalación en Linux con systemd y Docker local. Crea la cuenta en el navegador, confirma el permiso de arranque en el instalador y espera a **NEXUS activo**. Ya puedes cerrar esa terminal y entrar desde el navegador incluso después de reiniciar el servidor. Si usas un túnel SSH, el túnel debe seguir disponible. El [manual](docs/manual/README.md#arranque-persistente-con-systemd) detalla los requisitos. En modo manual el panel termina al cerrar el proceso.

**En WSL 2 con Docker Desktop**, inicia Docker Desktop en Windows y habilita la [integración con tu distribución](https://docs.docker.com/desktop/features/wsl/). Comprueba el acceso desde la terminal de Linux con `./install.sh --check`. Si falla, consulta el [diagnóstico de WSL](docs/manual/README.md#diagnóstico-en-wsl-2).

**Acceso desde fuera de casa.** En el primer inicio puedes activar [Tailscale para el panel](docs/manual/README.md#tailscale). La opción predeterminada mantiene el acceso local. Si ya tienes cuenta en NEXUS, detén el panel y ejecuta `./install.sh --tailscale`. Confirma la activación y autoriza el nodo en el navegador. El instalador prepara el contenedor y configura HTTPS. Si navegas desde Windows, conecta también la aplicación de Tailscale de Windows a la misma red. Desde un dispositivo autorizado, abre la dirección `https://…ts.net/` de la terminal e inicia sesión en NEXUS. Los servicios gestionados conservan sus puertos locales. Para desactivar la conexión en los siguientes arranques, detén el panel y ejecuta `./install.sh --local`.

Abre la URL local privada impresa en la terminal. En el primer inicio utiliza el enlace de cinco minutos para crear el administrador. A partir de entonces se accede con usuario y contraseña. La sesión dura hasta ocho horas. Desde **Accesos** puedes crear y revocar lectores. Evita compartir el enlace o incluirlo en capturas. El panel escucha en 127.0.0.1, puerto 8787. Para completar el alta desde otro equipo, mantén este túnel activo en otra terminal y usa la misma URL.

```sh
ssh -N -L 8787:127.0.0.1:8787 usuario@servidor
```

1. Selecciona **Sitio 1**. Elige **Solo observar**, pulsa **Revisar plan** y confirma con **Instalar Nginx**. Compose levantará un proyecto con identificador aleatorio, imagen fijada en el catálogo y puerto dinámico de bucle local. La primera descarga requiere acceso al registro. El panel comprueba HTTP 200 y un marcador único del proyecto.
2. En **Observar**, pulsa **Simular caída**. Se detiene el contenedor. Comprueba en el historial que permanece detenido. Puedes arrancarlo manualmente.
3. Con el servicio detenido, selecciona **Un arranque** y confirma. El monitor examina el estado cada ocho segundos más el tiempo de las comprobaciones. Solo si está detenido consumirá el permiso antes de arrancar y repetir la prueba HTTP.
4. Simula otra caída. El permiso sigue consumido, incluso si reinicias el panel. **Rearmar regla** habilita otro intento. Un contenido HTTP incorrecto por sí solo no autoriza reiniciar.
5. Instala el **Sitio 2** en observación y compara sus historiales. Pulsa **Retirar** en cada sitio para eliminar su proyecto y su red. En modo manual, finaliza el panel con Ctrl+C. Cerrar el navegador no detiene la vigilancia. Finalizar el panel deja el contenedor en su estado actual.

El enlace **Abrir sitio** apunta al puerto local de la VM. Para usarlo desde otro equipo reenvía también el puerto que muestra el panel, por ejemplo `ssh -N -L 32780:127.0.0.1:32780 usuario@servidor` si indica 32780. Puede cambiar tras arrancar el contenedor.

## Perfiles de servicio

En **Servicios → +** elige la plantilla, el nombre, la prueba funcional y los límites de memoria y procesos. Puedes crear hasta doce perfiles además de los cuatro iniciales. Cada perfil tiene su propio proyecto, permisos, historial y asistentes. Revisa el plan antes de instalar. [Guía de perfiles](docs/manual/README.md#crear-un-perfil).

La prueba básica se mantiene en los perfiles existentes. Al crear uno puedes añadir la comprobación de una ruta inexistente en Nginx, del panel de Kuma o del formulario de Gitea. Si solo falla esta segunda prueba, verás **Degradado**. Escribe `estado` en el asistente local para consultar el motivo. El intento de arranque queda reservado para una parada del contenedor.

## Uptime Kuma

Selecciona **Uptime Kuma** y revisa el plan. Tras instalar, pulsa **Abrir Uptime Kuma** y crea su administrador de inmediato desde una VM privada. **Retirar** conserva los datos y la reinstalación comprueba el volumen anterior. Consulta el [procedimiento de instalación y persistencia](docs/manual/README.md#uptime-kuma) antes del ensayo.

## Gitea

Selecciona **Gitea** y revisa el plan. La instalación crea el administrador `nexus-admin`. Guarda la contraseña inicial cuando aparezca y cámbiala al entrar en Gitea. El [ensayo de persistencia](docs/manual/README.md#gitea) comprueba el historial de un repositorio privado después de recuperar y reinstalar el servicio.

## Copias de Kuma y Gitea

Como administrador, selecciona el servicio y abre **Copias** o pide al **Asistente** «Haz una copia de seguridad». Revisa la pausa y confirma. NEXUS vuelve a arrancar el servicio si estaba operativo y comprueba su respuesta. Para recuperar los datos, pide «Restaura la última copia» o elige una fecha. El agente verifica el contenido y prepara un perfil independiente sin arrancarlo. Las copias locales contienen secretos sin cifrar. Consulta el [procedimiento y sus límites](docs/manual/README.md#copias-de-kuma-y-gitea).

## Identidad de los recursos Docker

NEXUS guarda los identificadores del contenedor y de su red al desplegar el sitio. Si se sustituyen los recursos o aparece otro contenedor conectado a la red, NEXUS bloquea las intervenciones y pasa a observación. Consulta el [procedimiento de revisión y vinculación](docs/manual/README.md#identidad-sin-verificar).

Si ya tenías el Nginx de la versión 0.4 sin identificadores guardados, detén el panel y ejecuta `./install.sh --link-project` en la terminal con el mismo `NEXUS_STATE`. Revisa los identificadores antes de confirmar. Las instalaciones nuevas se registran automáticamente.

## Arranque persistente opcional

Para una instalación nueva, acepta el arranque persistente durante el alta. Si ya tienes cuenta en Ubuntu con systemd y usas el modo manual, detén la instancia con Ctrl+C. Ejecuta `./install.sh --enable-service` desde el mismo repositorio y confirma la instalación. Si personalizaste `NEXUS_STATE`, `NEXUS_PORT` o `NEXUS_MODEL`, vuelve a indicarlos al activar el servicio. Consulta el estado con `systemctl status nexus-tfg.service`.

El proceso arrancará al iniciar Linux con tu UID y el grupo suplementario docker. Esto le permite controlar el anfitrión. Protege la copia de trabajo y revisa el [procedimiento de mantenimiento](docs/manual/README.md#arranque-persistente-con-systemd). Para volver al modo manual, ejecuta `./install.sh --disable-service`.

## Recuperar el acceso de administración

Detén NEXUS con Ctrl+C o con `sudo systemctl stop nexus-tfg.service`. Desde una terminal del servidor y con la cuenta de Linux propietaria del estado, ejecuta `./install.sh --reset-admin`. Confirma el nombre y escribe dos veces la contraseña nueva. Después, ejecuta `./install.sh` o `sudo systemctl start nexus-tfg.service` según el modo de inicio. Utiliza el mismo `NEXUS_STATE` si configuraste una ruta propia.

La operación funciona sin Docker ni sudo. Durante la parada se interrumpe la vigilancia. Se conservan el proyecto, la política y los lectores. Consulta el [procedimiento y sus límites](docs/manual/README.md#recuperar-el-acceso-de-administración).

## Agente de seguridad

Abre **Seguridad** en el servicio seleccionado. Mientras NEXUS está en marcha consulta cada 15 minutos los [boletines de Nginx](https://nginx.org/en/security_advisories.html) y los [avisos de los repositorios en GitHub](https://docs.github.com/en/rest/security-advisories/repository-advisories). Cruza las versiones localmente. Las coincidencias requieren comprobar el alcance del aviso. Para mantener la vigilancia tras cerrar la terminal, usa el [arranque persistente](#arranque-persistente-opcional).

El permiso de parcheo se concede por instancia. El primer cambio admitido sustituye el sitio estático de laboratorio Nginx 1.27.5 por 1.30.9. La imagen de destino está fijada por digest en el catálogo. Las instalaciones nuevas usan 1.30.9 o la revisión posterior que el propietario haya [importado con firma](docs/manual/README.md#importar-un-parche-firmado). La actualización cambia el proyecto y el puerto. Los avisos de red no autorizan imágenes nuevas. Revisa el [procedimiento y sus límites](docs/manual/README.md#agente-de-seguridad).

## Asistente por servicio

Selecciona el servicio y abre **Asistente**. Escribe `estado`, `historial`, `recuperación` o `plan`. Para preparar una instalación también puedes escribir `instalar`. Revisa la propuesta en **Solo observar** y confirma con el botón de instalación. El [manual](docs/manual/README.md#asistente-por-servicio) incluye capturas y las condiciones para cambiar la política.

Para consultar a Codex usa una sesión de ChatGPT ya iniciada en la CLI del propietario. Elige la opción de Codex durante la primera instalación si está disponible. En modo manual puedes arrancar con `NEXUS_MODEL=codex ./install.sh`. Marca **Preguntar a Codex** en un servicio instalado. Cada consulta consume cuota. Para el diagnóstico se remiten a OpenAI la pregunta, la aplicación, el estado y el permiso. Para las copias se envía la pregunta con un esquema de clasificación. El modelo puede proponer un plan y el administrador lo revisa antes de confirmar. [Acceso y privacidad](docs/manual/README.md#consultar-a-codex).

Si ya tienes Ollama en 127.0.0.1:11434, inicia NEXUS con `NEXUS_MODEL=nombre-del-modelo ./install.sh`. En un servicio instalado, activa **Preguntar a…** para hacer una pregunta libre. El modelo recibe la pregunta, el nombre de la aplicación, el estado, la política y hasta ocho eventos. Evita introducir secretos. NEXUS muestra el permiso calculado junto a la respuesta del modelo para poder contrastarlos. El monitor funciona independientemente del modelo.

## Estado y límites

- `.state/` guarda la identidad del proyecto, la política, el intento y los últimos 100 eventos de cada sitio. Conserva el directorio completo. Se pueden cambiar la ruta y el puerto mediante `NEXUS_STATE` y `NEXUS_PORT`.
- El proceso local tiene acceso a Docker. No lo publiques en Internet ni lo uses en producción. El catálogo admite instancias de tres plantillas revisadas. No se descubren instalaciones existentes.
- Las imágenes se fijan por digest. Consulta los [controles y límites de seguridad](SECURITY.md) antes de usar el laboratorio.
- Se han reutilizado la fuente y los símbolos SVG de NEXUS del homelab. Las atribuciones y licencias se incluyen en [web/fonts](web/fonts/README.txt). El resto del código de esta primera versión se desarrolla en este repositorio.

## Validación

```sh
python3 -m unittest discover -s tests -v
NEXUS_LIVE=1 python3 -m unittest discover -s tests -v
```

Las pruebas de firma requieren ssh-keygen con soporte para firmas de archivos. La primera orden utiliza pruebas locales y simulaciones. La segunda incluye despliegues temporales con Docker, un conflicto de red y la vinculación del proyecto anterior. Para validar la interfaz con Node.js, playwright-core y Chromium disponibles, ejecuta `CHROME_PATH=/ruta/a/chromium node tests/browser.cjs`. Usa un directorio temporal, el puerto 18787 y cinco proyectos Compose temporales. El recorrido compara el plan por chat con el formulario y prueba una respuesta simulada del modelo. También crea una cuenta de prueba en Kuma y verifica que puede iniciar sesión después de reinstalar. También comprueba el cambio obligatorio de contraseña de Gitea.

Para probar la conexión con Ollama de forma independiente, ejecuta `NEXUS_MODEL=qwen3:8b python3 -m scripts.test_chat` con ese modelo ya disponible. El ensayo combina el modelo real con un servicio simulado. Verifica que la respuesta incluye texto, que el permiso se calcula por separado y que se mantienen intactos los recursos. Revisa manualmente si el diagnóstico explica que se ha consumido el intento y que la causa de la segunda parada se desconoce.

## Piloto con agentes

En una máquina de laboratorio con acceso a Docker, `python3 -m scripts.pilot` verifica cuatro situaciones con reglas. La opción `--compare codex` añade ocho consultas a la CLI, dos por caso. El controlador crea y retira proyectos desechables independientes del panel. Cuenta los arranques con una suscripción a Docker y mide por separado la consulta al proveedor y la ejecución autorizada. En el control negativo, la página respondió correctamente y el observador detectó un segundo arranque. [Protocolo y resultados de desarrollo](docs/experimentos/README.md).

El [piloto de mantenimiento](docs/experimentos/README.md#piloto-de-mantenimiento--versión-1) compara decisiones de parcheo en Nginx. Ejecuta `python3 -m scripts.maintenance` con reglas o añade `--compare codex` para incluir hasta ocho consultas a la sesión de ChatGPT. La primera serie comprobó dos abstenciones, una sustitución y el rechazo de un candidato degradado en cada modalidad. El supervisor habitual sigue usando reglas locales.

## Próximos hitos

El objetivo es completar la gestión diaria desde NEXUS tras una única instalación. Cada operación nueva debe ofrecer un plan revisable en el panel y, cuando proceda, desde el asistente. La recuperación de una cuenta de administración perdida y la instalación de la raíz de confianza de los parches siguen dependiendo del propietario del servidor.

1. Ensayar el mantenimiento de servicios con datos en perfiles restaurados y comprobar la compatibilidad antes del cambio.
2. Automatizar la publicación y recogida de manifiestos firmados y ensayar la recuperación tras la pérdida del anfitrión.
3. Comparar reglas y agentes con un controlador externo, 14 escenarios y cinco repeticiones por modalidad. Las pruebas de desarrollo actuales no forman parte de esos resultados.

## Desarrollo y calidad

Consulta la [decisión de arquitectura](ARQUITECTURA.md) y las [convenciones de desarrollo](AGENTS.md). Con Python y Node.js instalados, prepara un entorno de desarrollo aislado.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
./check.sh
```

GitHub Actions ejecuta este control con Python 3.10 y 3.13 en cada envío y solicitud de cambios. Incluye Ruff, mypy en modo estricto para el paquete Python, sintaxis de Shell y JavaScript y pruebas sin servicios externos. La integración con Docker y Chromium se valida por separado según el apartado de validación.

Los controles incluyen la verificación de enlaces locales de la documentación. Un trabajo separado ejecuta `./install.sh --check` en Ubuntu 24.04 con las herramientas del entorno de GitHub y comprueba que no se crea `.state`. Para actualizar las capturas del manual durante un ensayo de laboratorio, añade `NEXUS_SHOTS=docs/manual/capturas` a la orden del navegador y revisa las imágenes antes de publicarlas.
