# Manual de NEXUS 0.11

[Repositorio](../../README.md) · [Memoria](../memoria/README.md) · [Seguridad](../../SECURITY.md)

## 1. Preparar una máquina de laboratorio

Usa una VM Linux privada con Git, una cuenta ordinaria y acceso a los registros de imágenes. La instalación de referencia usa Ubuntu Server 24.04 con sudo y el componente Universe de APT disponible. El instalador también admite preparar paquetes en Ubuntu 22.04 y 26.04 cuando los repositorios los ofrecen. En estas dos versiones se ha simulado la gestión de paquetes. El camino con dependencias ya presentes se ha probado en Debian 13. La [instalación en VM limpia](https://github.com/FernandoGiganto/nexus-tfg/actions/runs/51855494884) verificó la persistencia de Kuma al reinstalar, el arranque del panel y la recuperación de un sitio Nginx mientras el otro seguía detenido tras reiniciar Ubuntu.

El repositorio es privado y requiere una cuenta autorizada. No escribas credenciales en la URL.

```sh
git clone https://github.com/FernandoGiganto/nexus-tfg.git
cd nexus-tfg
./install.sh
```

Para inspeccionar antes de arrancar, usa `./install.sh --check`. Si faltan dependencias, terminará con un código distinto de cero. Este modo no instala paquetes, no descarga imágenes ni crea el directorio de estado.

| Situación | Qué hace el instalador |
|---|---|
| Python 3.10 o posterior, Docker y Compose disponibles | Comprueba el puerto, la ruta de estado y el acceso al motor |
| Faltan dependencias en una versión de Ubuntu admitida | Indica los paquetes pendientes y pregunta antes de actualizar índices e instalar mediante APT |
| Docker de otro proveedor sin Compose | Se detiene para evitar mezclar paquetes de orígenes diferentes |
| Usuario sin escritura sobre el socket convencional | Puede ofrecer iniciar el proceso con el grupo docker mediante sudo. Esta autorización concede control sobre el anfitrión durante la ejecución |
| Otra distribución sin dependencias | Muestra los requisitos pendientes y se detiene |

En Ubuntu se utilizan los paquetes de la distribución [docker.io](https://packages.ubuntu.com/noble/docker.io) y [docker-compose-v2](https://packages.ubuntu.com/noble/docker-compose-v2). Revisa los cambios que propone APT. Puedes cancelar antes de instalar. El script no modifica permanentemente los grupos del usuario. Consulta las [implicaciones del acceso al motor](https://docs.docker.com/engine/install/linux-postinstall/).

### Primer arranque en Ubuntu

1. Ejecuta `./install.sh` como usuario habitual. La terminal muestra la distribución, comprueba el contexto Docker y enumera los paquetes que faltan. Si necesitas instalarlos, responde `s` a la pregunta sobre APT.
2. Elige si quieres actualizar también Ubuntu. Con `s`, el instalador actualiza los índices y solicita a APT las actualizaciones disponibles que se puedan aplicar sin retirar paquetes. Con `n`, continúa con las dependencias que hayas autorizado. Si ya hay administrador y se cumplen los requisitos, el arranque omite esta pregunta.
3. Revisa las propuestas de APT en la terminal. La actualización puede reiniciar servicios. Si Ubuntu señala que el equipo necesita reiniciarse, programa el reinicio cuando puedas detenerlo. NEXUS no reinicia la máquina.
4. El instalador muestra las versiones, comprueba el puerto y el estado, y conecta con Docker. Si el motor de Ubuntu está detenido y falta el socket convencional, puede ofrecer iniciar el servicio mediante systemd. La solicitud de acceso al grupo docker es independiente.
5. Si el instalador detecta la CLI de Codex en la ruta habitual, puedes ofrecerla al administrador. Cada consulta externa se elige en el chat. La opción requiere una sesión de ChatGPT ya configurada y utiliza su cuota.
6. Para gestionar el servidor desde el navegador, elige el [arranque persistente](#arranque-persistente-con-systemd) cuando se ofrezca. En modo manual, deja abierta la terminal del panel.
7. Docker descarga la imagen del panel si falta. Espera al mensaje **Acceso privado** antes de abrir el navegador. Los servicios del catálogo se descargan cuando los elijas.

Si APT falla, revisa el último mensaje y vuelve a ejecutar el instalador tras resolver el problema. Los paquetes ya instalados se detectarán en la siguiente ejecución.

### Salida de terminal

`./install.sh` muestra el paso actual y resume las líneas repetidas de APT en español e inglés. Durante la instalación verás los contadores de descargas, desempaquetado y configuración en una línea que se actualiza. Las preguntas de APT y sudo siguen activas. La descarga de Docker omite el progreso de cada capa. El enlace de registro se muestra en su propia línea. Evita compartirlo.

| Orden | Cuándo usarla |
|---|---|
| `./install.sh --verbose` | Ver el listado completo de paquetes y el detalle de las descargas desde el inicio |
| `NO_COLOR=1 ./install.sh` | Mantener el progreso sin color |
| `NEXUS_NERD=1 ./install.sh` | Usar los iconos si tu terminal tiene OpenMono Nerd o una fuente Nerd compatible |

La tipografía y el fondo se eligen en el emulador de terminal. El instalador conserva esa configuración. Si la salida está redirigida o la terminal es básica, NEXUS imprime líneas simples. Sin Bash, APT conserva su salida habitual. El modo detallado vuelve a ejecutar el instalador con las mismas comprobaciones y permisos. NEXUS no guarda una copia del registro de terminal.

### Diagnóstico en WSL 2

Si el instalador vuelve al prompt antes de mostrar la cabecera en una revisión anterior, actualiza el clon con `git pull --ff-only`. Desde la misma distribución en la que has clonado el repositorio, ejecuta las comprobaciones por separado.

```sh
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker version
docker compose version
./install.sh --check
```

La primera orden debe indicar un socket Unix local. La segunda debe mostrar tanto el cliente como el servidor. Si solo aparece el cliente, comprueba el motor y los permisos. Evita publicar la salida completa o el enlace privado del panel.

Si usas Docker Desktop, abre **Settings → Resources → WSL Integration** en Windows. Activa la distribución que utilizas y aplica los cambios. Si el instalador te ofrece reintentar, responde `s` después de aplicar los cambios. Docker recomienda [evitar dos instalaciones en la misma distribución](https://docs.docker.com/desktop/features/wsl/). Si ya usas Desktop y NEXUS ofrece instalar Docker con APT, cancela y revisa la integración.

Cuando aparezca «Motor Docker local accesible», ejecuta `./install.sh` y mantén la terminal abierta. La prueba automática de instalación completa se realiza en Ubuntu Server con QEMU. La regresión de WSL simula la respuesta de la CLI.

## 2. Registrar el administrador y gestionar el acceso

Conserva la terminal abierta. En el primer inicio, el enlace privado permite crear un administrador durante cinco minutos. Si compartes el enlace antes de registrar tu cuenta, detén el panel con Ctrl+C y ejecuta de nuevo `./install.sh`. Utiliza el enlace recién generado. Al completar el alta, el enlace se invalida. Si aparece una cuenta que desconoces, detén el ensayo y revisa el estado antes de continuar. Elige un nombre de 3 a 32 caracteres que empiece por una letra minúscula y contenga únicamente letras de la a a la z, números, guiones o guiones bajos. Utiliza una contraseña única de 15 a 128 caracteres y guárdala en tu gestor de contraseñas.

![Alta de la cuenta inicial](capturas/alta.png)

En los siguientes arranques abre la dirección local sin fragmento y usa esas credenciales. La sesión dura hasta ocho horas y se conserva al recargar la pestaña. **Salir** la invalida en el servidor. Un nuevo inicio de sesión con la misma cuenta sustituye la sesión previa. Si actualizas desde 0.3 y conservas el directorio de estado, la primera alta mantiene el proyecto y su política.

![Inicio de sesión de NEXUS](capturas/inicio.png)

Desde **Accesos**, el administrador puede crear cuentas de consulta. Elige el servicio al crear cada cuenta. Los lectores ven el estado y el historial de ese servicio, sin controles de despliegue, diagnóstico o recuperación. **Revocar acceso** elimina la cuenta de consulta e invalida su sesión. El cambio se refleja en su próximo sondeo.

![Administración de lectores](capturas/accesos.png)

Para hacer el alta desde otro equipo, abre en él un túnel con el mismo puerto en ambos extremos.

```sh
ssh -N -L 8787:127.0.0.1:8787 usuario@servidor
```

Si el puerto está ocupado, puedes probar `NEXUS_PORT=18787 ./install.sh --check` y luego `NEXUS_PORT=18787 ./install.sh`. Sustituye también ambos números del túnel. Mantén en privado el enlace y no lo incluyas en capturas o informes.

### Tailscale

Esta opción permite administrar NEXUS desde el móvil o un portátil. El acceso a los sitios y aplicaciones conserva su configuración local. No abras puertos en el router.

1. En el primer arranque interactivo, responde `s` a **¿Activar Tailscale?**. Pulsa Intro para continuar en local. Si ya tienes administrador, detén el panel y usa `./install.sh --tailscale` en la misma instalación. Conserva el directorio de estado y el puerto si los personalizaste.
2. Abre en privado el enlace de autorización que muestra Tailscale. Comprueba la red y el nombre del nodo que aparece en la terminal. Dispones de cuatro minutos para autorizarlo. Si aparece **Needs approval**, revisa el dispositivo en **Machines → … → Approve**. Habilita HTTPS si se solicita y deja **Funnel** desactivado. El nombre DNS del nodo figurará en el [registro público de certificados](https://tailscale.com/kb/1153/enabling-https). Restringe el puerto 443 del nodo a los dispositivos o usuarios previstos mediante la política de tu red.
3. Si falta el administrador, créalo con el enlace local de cinco minutos. En el otro dispositivo, instala [Tailscale](https://tailscale.com/download), conéctalo a la misma red y abre la dirección HTTPS que aparece junto a **Tailscale**. Introduce el usuario y la contraseña de NEXUS. El enlace de alta solo funciona por el acceso local.
4. Prueba con el móvil usando datos móviles. Comprueba que puedes iniciar sesión y que el panel muestra el proyecto. Desconecta Tailscale en el móvil y comprueba que una pestaña privada nueva ya no carga el panel. El botón para abrir el puerto local de una aplicación se oculta en HTTPS.

El instalador recuerda el nodo y lo comprueba al arrancar, también con systemd. En WSL mantén activos Windows, Docker Desktop, la distribución y NEXUS. Si ves **Solo acceso local**, comprueba la conexión, la aprobación y la vigencia del nodo. Detén NEXUS y reintenta con `./install.sh --tailscale`. Si cambió el nombre o la identidad del nodo, revisa el cambio en Tailscale antes de volver a vincularlo.

Para desactivar el acceso, detén NEXUS y ejecuta `./install.sh --local`. Si usas systemd, detén antes la unidad y vuelve a arrancarla después de cerrar la ejecución manual. El instalador conserva las claves locales del nodo. Para revocarlo, elimínalo también en **Machines** de la consola de Tailscale. Protege las copias del directorio de estado.

#### Si Windows muestra DNS_PROBE_FINISHED_NXDOMAIN

El navegador necesita resolver el nombre antes de contactar con el panel. Comprueba primero que responde la dirección local de la terminal. Mantén en marcha NEXUS. Si abres la dirección HTTPS desde Windows, instala y conecta el [cliente de Windows](https://tailscale.com/docs/install/windows) con la misma red que el nodo. El navegador y el contenedor de WSL tienen conexiones independientes.

Abre PowerShell en Windows. Sustituye el ejemplo por el nombre completo de tu nodo, sin el prefijo HTTPS ni la barra final.

```powershell
tailscale status
Resolve-DnsName -Name nexus-ejemplo.red.ts.net
```

Comprueba que el cliente ve el nodo de NEXUS. Si falla la [resolución del nombre](https://tailscale.com/docs/reference/dns-in-tailscale), revisa [MagicDNS](https://tailscale.com/docs/features/magicdns) y la aceptación del DNS de Tailscale en Windows. Si el nombre se resuelve, vuelve a probar en el navegador. Evita publicar el inventario de equipos, los enlaces de alta o las credenciales.

### Arranque persistente con systemd

En la primera ejecución interactiva de `./install.sh`, responde **s** cuando se ofrezca mantener NEXUS activo. Abre el enlace local y crea tu cuenta en el navegador. El frontal de registro se cerrará automáticamente. Vuelve una última vez al instalador, comprueba el directorio, el usuario y el puerto, y autoriza el servicio con sudo. Cuando aparezca **NEXUS activo**, inicia sesión en la misma pestaña. Ya puedes cerrar la terminal. También puedes solicitar este recorrido inicial con `./install.sh --setup-service`.

Si cancelas la autorización final, la cuenta se conserva y el panel queda apagado. Para una instalación existente sigue los pasos siguientes. El servicio requiere Linux con systemd, sudo, grupo docker y Docker en el socket convencional. Se admite una instalación por servidor. Usa rutas permanentes que contengan letras ASCII, números, puntos, barras, guiones y guiones bajos. Mantén la copia del repositorio en una ubicación de confianza.

1. Detén el proceso manual con Ctrl+C. Desde el mismo repositorio y como usuario habitual, ejecuta `./install.sh --enable-service`. Si personalizaste la instalación, vuelve a indicar las mismas variables al activar el servicio. Por ejemplo, `NEXUS_PORT=18787 ./install.sh --enable-service`.
2. Revisa las rutas y el puerto. Confirma con **s** si aceptas que el servicio tenga acceso a Docker cada vez que arranque el sistema. El proceso recibe el grupo docker durante su ejecución. Tu cuenta conserva sus grupos.
3. Comprueba `systemctl is-enabled nexus-tfg.service` y `systemctl is-active nexus-tfg.service`. Deben indicar `enabled` y `active`. Accede al panel con el usuario y la contraseña existentes. Puedes cerrar la terminal. Si accedes por un túnel SSH tendrás que volver a abrirlo al reconectar.
4. Después de reiniciar el servidor, verifica el panel y el sitio por separado. El monitor solo arrancará Nginx si dispone de un permiso sin consumir y el contenedor está detenido. En observación puede ser necesario arrancarlo manualmente.

Para mantenimiento usa `sudo systemctl stop nexus-tfg.service` y después `sudo systemctl start nexus-tfg.service`. Consulta los fallos con `sudo journalctl -u nexus-tfg.service -b`. Para volver al modo manual o cambiar la configuración, ejecuta `./install.sh --disable-service` desde la copia original y confirma. La retirada conserva cuentas, políticas y contenedores. Retira la unidad antes de mover el repositorio.

### Recuperar el acceso de administración

1. Detén NEXUS con Ctrl+C o con `sudo systemctl stop nexus-tfg.service`. Se cierran las sesiones y se pausa la vigilancia. Nginx permanece en su estado actual.
2. Desde el repositorio y con el usuario de Linux propietario del estado, ejecuta `./install.sh --reset-admin` en una terminal interactiva. Si utilizabas una ruta personalizada, indica la misma con `NEXUS_STATE`.
3. Comprueba el directorio indicado y escribe el nombre de administrador que se muestra. Si la instalación es incorrecta, cancela con Ctrl+C antes de confirmar la nueva contraseña.
4. Escribe dos veces una contraseña diferente de entre 15 y 128 caracteres. La terminal oculta la entrada. Evita pasar contraseñas por argumentos, variables o tuberías.
5. Tras la confirmación, ejecuta `./install.sh` con el mismo estado o `sudo systemctl start nexus-tfg.service` si usas systemd. Accede con la contraseña nueva. Comprueba el sitio y la política. Un permiso ya consumido sigue agotado.

Si aparece «El estado está en uso», comprueba qué instancia de NEXUS sigue activa. Si falta la instalación, revisa la ruta y que hayas completado el alta inicial. Conserva los archivos de cuentas y bloqueo. Para sustituir la contraseña de un lector, revoca su cuenta desde **Accesos** y vuelve a crearla.

## 3. Instalar el primer servicio

Selecciona **Sitio 1**. Al actualizar desde 0.4 encontrarás aquí el proyecto anterior y sus lectores. El **Sitio 2** empieza vacío. Conserva los archivos de estado junto con las cuentas. Antes de actualizar, detén el panel y haz una copia privada de todo el directorio de estado. Una vez guardadas las cuentas en formato 2, la versión anterior ya no podrá abrirlas.

![Primera pantalla del asistente](capturas/asistente.png)

1. Mantén **Solo observar** para el primer ensayo. Si eliges **Autorizar un arranque automático**, el permiso se activará únicamente tras una primera comprobación satisfactoria.
2. Pulsa **Revisar plan**. Comprueba el identificador del proyecto, la imagen, los límites y la política. **Volver** permite cambiar la elección sin desplegar nada.
3. Pulsa **Instalar Nginx**. La descarga inicial puede tardar. Espera al estado **Operativo** y comprueba el historial.
4. Si el navegador está en el servidor, usa **Abrir sitio**. Debe aparecer el identificador del proyecto. Si usas un túnel, el sitio tiene su propio puerto local. Reenvíalo por separado con el número que muestra el panel.

<details>
<summary>Ver la revisión del plan en pantalla móvil</summary>

![Plan de instalación con un intento autorizado](capturas/revision-movil.png)

</details>

### Asistente por servicio

Abre **Asistente** en el servicio que quieres consultar. Solo está disponible con una cuenta de administración. La selección de la barra lateral o las pestañas determina a qué proyecto se aplica la consulta.

| Mensaje local | Resultado |
|---|---|
| `estado` | Último estado observado y permiso de arranque |
| `historial` | Hasta cinco eventos recientes, del más nuevo al más antiguo |
| `recuperación` | Indica si el arranque es manual, está autorizado, se ha consumido o está bloqueado |
| `plan` o `instalar` | Abre la revisión en observación si el servicio aún no está instalado |
| `copias` | Muestra las copias del servicio seleccionado |
| `haz una copia de seguridad` | Prepara la copia y muestra el alcance de la pausa |
| `restaura la última copia` | Muestra la fecha y solicita el nombre de un perfil nuevo |

Prueba **Sitio 2** con el mensaje `Quiero instalar Nginx`. Compara el proyecto, la imagen, la red, los límites y los datos con el formulario. La revisión vuelve a **Solo observar** incluso si habías marcado un arranque. Para cambiar esa política pulsa **Volver**, elige la opción y revisa de nuevo el plan. Solo al pulsar **Instalar** se solicita el despliegue. Escribir el nombre de otra aplicación no cambia de servicio.

![Plan del segundo sitio solicitado por chat](capturas/chat.png)

[Ver el asistente en móvil](capturas/chat-movil.png)

### Consultar a Codex

1. Desde una cuenta ordinaria y de confianza del servidor, ejecuta `codex login status`. El piloto se verificó con la CLI 0.180.0 instalada en `/usr/local/bin`. Si falta la sesión de ChatGPT, consulta la [guía de autenticación](https://developers.openai.com/codex/auth/). Usa el directorio de usuario predeterminado. No copies credenciales a NEXUS.
2. En la instalación inicial puedes aceptar la opción de Codex si aparece. Para habilitarlo en un arranque manual inicia el panel con `NEXUS_MODEL=codex ./install.sh`. El acceso a Docker sigue siendo necesario para NEXUS. No hace falta cargar un modelo local.
3. En un servicio instalado abre **Asistente** y marca **Preguntar a Codex**. Comprueba el aviso antes de enviar la pregunta. La consulta consume cuota y envía a OpenAI la pregunta, la aplicación, su estado y el permiso vigente. Evita información confidencial. NEXUS excluye el historial de eventos del contexto de Codex.
4. Si el servicio está detenido, prueba con `¿Queda algún arranque autorizado?`. Contrasta la respuesta con el permiso calculado por NEXUS. El texto generado no activa ninguna operación. Desmarca la opción para volver a la consulta local. Si falta sesión, cuota o conectividad, la consulta falla y la supervisión continúa.

![Aviso antes de enviar la consulta a Codex](capturas/codex.png)

[Vista móvil](capturas/codex-movil.png) · [Piloto de recuperación con agentes](../experimentos/README.md)

### Consultar a Ollama

Con el modelo local configurado y un servicio instalado, marca **Preguntar a…** y escribe, por ejemplo, `¿Por qué no se intentó otro arranque?`. La opción se mantiene hasta desmarcarla o cambiar de servicio. Mientras esté activa, las respuestas son texto de diagnóstico. Contrasta el texto de Ollama con la línea de NEXUS que muestra el estado y el permiso al formular la pregunta. Si la situación cambia, comprueba el historial y vuelve a consultar. No incluyas contraseñas, tokens ni información privada. Si el modelo falla, desmarca la opción para volver a las consultas locales.

El asistente muestra hasta seis intercambios. Cada pregunta es independiente. Cambiar de servicio, instalar, retirar, recargar la página o cerrar sesión borra la conversación de la vista. Los eventos del servicio se conservan por separado.

### Agente de seguridad

La terminal agrupa los avisos por componente y versión. Si llega una novedad, la línea resume el conjunto actual. Las coincidencias por versión y los avisos por verificar se cuentan por separado. Una alerta de gravedad crítica se indica incluso si la aplicación del aviso está por confirmar. El detalle se conserva en el panel mientras se ejecuta NEXUS.

Con Docker Desktop en WSL, revisa las [actualizaciones de Docker Desktop](https://docs.docker.com/desktop/settings-and-maintenance/settings/#updates) en Windows. Actualizar Ubuntu mediante APT solo actúa en la distribución. Para comprobar qué versión sirve las peticiones, usa `docker version --format '{{.Server.Version}}'` desde una cuenta con acceso al motor, o consulta Docker Engine en el panel. Programa la interrupción de los contenedores antes de actualizar.

1. Entra como administrador y despliega **Seguridad**. El servicio seleccionado se identifica por su imagen verificada. También se consulta la versión de Docker Engine y Compose. La vigilancia sigue funcionando con el navegador cerrado mientras NEXUS esté en ejecución. Usa systemd para mantenerla después de reiniciar la VM.
2. Despliega cada componente para revisar la hora de consulta, los identificadores y los enlaces a la fuente. Las coincidencias indican que la versión entra en el intervalo publicado. **Verificar versión** significa que el formato o las correcciones publicadas requieren revisión manual. Comprueba los módulos activos y los posibles parches de tu distribución antes de concluir que el aviso te afecta.
3. En una instancia anterior de Nginx, pulsa **Aplicar parche** para una sola sustitución o **Activar parches automáticos** para permitir las transiciones revisadas del catálogo. Este permiso es independiente de **Un arranque**. Solo se actúa con el servicio operativo. Tras la autorización, el monitor comprueba el cambio pendiente en su próximo ciclo.
4. Comprueba el historial y abre el nuevo puerto local. Si usas un túnel SSH, actualízalo. El parche conserva la instancia lógica y sus permisos, pero crea un proyecto nuevo. Si falla la comprobación del candidato se conserva el anterior y se desactiva el reintento automático. Si el historial pide revisar un proyecto, comprueba los identificadores en Docker antes de retirar cualquier recurso.
5. Pulsa **Desactivar parches automáticos** para revocar el permiso. Retirar el servicio descarta también esa autorización. Las aplicaciones con volumen y los componentes del anfitrión requieren mantenimiento manual.

![Control de parches de la instancia de laboratorio](capturas/seguridad.png)

[Ver el control de parches en móvil](capturas/seguridad-movil.png)

El agente consulta hasta 30 boletines por fuente cada 15 minutos y vuelve a intentarlo a los 5 minutos si falla la consulta. Conserva en memoria el último resultado correcto del proceso. **Sin coincidencias** se limita a esa muestra. Si la fuente falla, revisa la fecha del último resultado. Con systemd puedes consultar los avisos locales mediante `journalctl -u nexus-tfg.service`.

El catálogo de partida actualiza el sitio estático de Nginx 1.27.5 a 1.30.9. El inventario aún no incluye paquetes internos de las imágenes, Python, Ollama ni servicios ajenos a NEXUS.

### Ensayar el mantenimiento sin cambiar los servicios del panel

En una máquina de laboratorio con Docker local y Compose, ejecuta desde la raíz del repositorio `python3 -m scripts.maintenance`. Prueba las reglas en cuatro situaciones. Si quieres compararlas con dos roles de Codex, ejecuta `python3 -m scripts.maintenance --compare codex` con la sesión de ChatGPT iniciada. Consume hasta ocho consultas. El chat del panel continúa en modo de lectura.

Busca `summary.csv` en la ruta privada que aparece en la terminal. En el caso `reject` se espera una propuesta de parche autorizada. El candidato devuelve 200 en la ruta inexistente y NEXUS debe descartarlo. Comprueba que `replaced` y `permission_after` sean falsos y que `functional_after` sea verdadero. Si aparece **REVISAR**, consulta el registro de ese caso antes de repetir. [Protocolo y resultados](../experimentos/README.md#piloto-de-mantenimiento--versión-1).

### Importar un parche firmado

El propietario de la máquina puede incorporar una revisión posterior de Nginx 1.30.x. Esta función de laboratorio requiere OpenSSH con soporte para [firmas de archivos](https://man.openbsd.org/ssh-keygen). La distribución es manual. El proyecto todavía no publica una clave oficial ni ofrece un canal de descarga de parches.

1. Comprueba por un canal independiente la clave pública Ed25519 del responsable de revisar las imágenes. Conserva la clave privada fuera del servidor. Comprueba también el origen de la imagen, el digest, la compatibilidad y las instancias con parcheo automático.
2. Detén NEXUS. Si usas systemd, ejecuta `sudo systemctl stop nexus-tfg.service`. Haz una copia privada del estado. Guarda la clave pública de confianza en `.state/patch-authority.pub` al configurar la autoridad por primera vez. Si cambiaste `NEXUS_STATE`, utiliza ese directorio en todos los pasos.
3. Recibe el manifiesto ASCII `parche.json` y su firma contigua `parche.json.sig`. Desde la raíz del repositorio ejecuta como propietario del estado `python3 -m nexus.updates /ruta/parche.json`. Un rechazo deja el catálogo anterior intacto.
4. Inicia de nuevo NEXUS con `./install.sh` o `sudo systemctl start nexus-tfg.service`. Comprueba **Seguridad** y la respuesta del nuevo puerto. Las instancias con permiso automático pueden cambiar en el primer ciclo. Las demás requieren autorización individual.

Para preparar la entrega en el equipo de firma, el responsable crea un objeto JSON con exactamente cuatro campos. `from` es la referencia completa del último destino del catálogo, incluido su digest. `version` indica una revisión superior de 1.30, `digest` contiene `sha256:` y 64 cifras hexadecimales minúsculas, y `expires` es la fecha límite de importación en segundos Unix enteros. Firma los bytes definitivos con `ssh-keygen -Y sign -f /ruta/clave-de-publicacion -n nexus-patch-v1 parche.json`. No edites el archivo tras firmar.

Conserva `patches.json` y la clave pública junto al resto del estado. Cada arranque verifica el historial completo, hasta 32 revisiones. Si falla, revisa los archivos y restaura la copia coherente. Cambiar la clave o borrar el historial puede impedir el arranque. La caducidad limita las altas nuevas y permite seguir usando las revisiones ya aceptadas.

### Crear un perfil

1. Como administrador pulsa **+** en Servicios. Escribe un nombre único de hasta 18 caracteres. Admite letras españolas, cifras y separadores simples como espacios y guiones.
2. Elige Nginx, Uptime Kuma o Gitea. Ajusta la memoria y los procesos entre el valor inicial y el cuádruple. Comprueba que la VM dispone de recursos suficientes.
3. En **Prueba funcional** puedes mantener la opción básica o añadir una segunda comprobación. La elección se guarda al crear el perfil. Los perfiles anteriores mantienen la opción básica.
4. Pulsa **Crear perfil**. El servicio queda sin instalar. Puedes revisar el plan en el formulario o pedirlo por chat. Comprueba el nombre seleccionado antes de instalar o conceder permisos.
5. Desde **Accesos**, asigna lectores a esta instancia. Para eliminar su perfil, revoca antes los accesos y retira el servicio. **Eliminar perfil** solo aparece si no hay recursos ni datos conservados. La baja mantiene el archivo de historial local.

![Alta de un servicio con límites propios](capturas/perfil.png)

[Formulario en móvil](capturas/perfil-movil.png)

El botón de alta desaparece al alcanzar doce perfiles adicionales. Las plantillas fijan la imagen, las pruebas disponibles y el almacenamiento. Los perfiles con volumen conservado siguen contando para el límite.

#### Interpretar el resultado

| Plantilla | Prueba básica | Opción ampliada | Qué añade |
| --- | --- | --- | --- |
| Nginx | Contenido | Contenido y 404 | Exige un 404 al pedir `/nexus-absent`. |
| Uptime Kuma | API de entrada | API y panel web | Busca el nombre de Kuma y el elemento raíz de la aplicación en `/dashboard`. |
| Gitea | Base de datos y caché | Datos, caché y acceso | Busca los campos de usuario y contraseña en `/user/login`. |

Si falla la prueba básica verás **Fallo HTTP**. NEXUS solo realiza la segunda petición cuando la primera pasa. Si falla la segunda, verás **Degradado** y el motivo. En el chat local escribe `estado` para consultarlo. El supervisor sigue comprobando el servicio y conserva el intento de arranque. Cuando vuelvan a pasar ambas pruebas, verás **Operativo**.

Por ejemplo, la portada de Biblioteca puede responder correctamente aunque el servidor devuelva 200 para cualquier ruta inexistente. En ese caso revisa cómo gestiona Nginx las rutas. En Kuma y Gitea comprueba también si ha cambiado el HTML tras una actualización. La prueba lee la página sin ejecutar JavaScript ni iniciar sesión.

![Biblioteca responde en portada y falla al comprobar la ruta inexistente](capturas/degradado.png)

### Comparar dos sitios

Instala **Sitio 2** en **Solo observar**. Comprueba que cada sitio tiene su propio proyecto y puerto. Si cambias de sitio durante la revisión, el asistente descarta el plan y vuelve a la observación. Al volver a entrar en el panel como administrador se abre **Sitio 1**.

Simula una caída en el segundo sitio y selecciona el primero. Los indicadores de la barra lateral muestran el estado de cada servicio. En móvil se muestran en las pestañas. Selecciona un servicio para consultar la política. El historial, las acciones y el diagnóstico corresponden al sitio seleccionado. Antes de confirmar una parada o retirada comprueba su nombre.

![Sitio 1 operativo con el intento agotado y Sitio 2 detenido en observación](capturas/servicios.png)

**Retirar** elimina los recursos de un solo sitio. Conserva su historial y sus lectores para la próxima instalación. Revoca las cuentas de consulta antes de reutilizar el sitio si sus titulares ya no deben tener acceso.

### Uptime Kuma

1. En una VM privada, selecciona **Uptime Kuma** y deja **Solo observar**. Pulsa **Revisar plan**. Comprueba la imagen, el puerto local dinámico y el volumen nuevo para SQLite.
2. Pulsa **Instalar Uptime Kuma**. Cuando aparezca **Operativo**, pulsa **Abrir Uptime Kuma** y crea de inmediato su administrador. Usa una contraseña distinta de la de NEXUS. Si utilizas SSH, reenvía también el puerto de Kuma indicado por el panel.
3. Comprueba que puedes acceder a Kuma. **Operativo** indica que su API responde. Cada monitor de Kuma tiene su propio estado. Para ensayar una caída usa **Simular caída** y después **Arrancar**, o concede un único intento de recuperación.
4. Pulsa **Retirar**. Se eliminan el contenedor y la red. NEXUS conserva el volumen del proyecto con sus cuentas y configuración. Conserva también el archivo `state-kuma.json`.
5. Revisa el nuevo plan. Debe indicar **Reutilizar volumen conservado**. Pulsa **Reinstalar Uptime Kuma** y abre una ventana privada con el puerto actual. Comprueba el acceso con la cuenta anterior. Si aparece el alta inicial de nuevo, detente y revisa los datos.

![Plan inicial de Kuma en móvil](capturas/kuma-movil.png)

![Reinstalación de Uptime Kuma con el volumen anterior](capturas/kuma.png)

Si el volumen se ha perdido, ha cambiado o está conectado a otro contenedor, NEXUS bloquea la operación. Revisa el volumen local cuyo nombre es el identificador de proyecto seguido de `_data`. Evita cambiar etiquetas, borrar el estado o ejecutar limpiezas de volúmenes. La conservación al retirar no cubre la pérdida del disco. Para esta versión usa únicamente datos de prueba.

### Gitea

1. Selecciona **Gitea**, marca **Un arranque automático** si quieres ensayar la recuperación y pulsa **Revisar plan**. El servicio publica un puerto HTTP local. El registro, SSH y la ejecución de acciones están desactivados.
2. Pulsa **Instalar Gitea**. Guarda en un gestor de contraseñas las credenciales de `nexus-admin` antes de cerrar el diálogo. El panel solo muestra la contraseña en esta respuesta. No la incluyas en las evidencias del ensayo.
3. Pulsa **Abrir Gitea** e inicia sesión. Gitea pedirá una contraseña nueva. Si usas un túnel SSH al servidor, reenvía también el puerto de Gitea que muestra NEXUS y revísalo después de cada arranque.
4. Crea un repositorio privado de prueba con un README. Añade un archivo desde Gitea y anota su contenido y los identificadores de ambos commits. Provoca una parada desde NEXUS. Al volver a **Operativo**, comprueba el archivo y el historial.
5. Pulsa **Retirar** y conserva el volumen y el archivo `state-gitea.json`. Comprueba **Reutilizar volumen conservado** antes de reinstalar. Accede con la contraseña que elegiste en el paso 3 y repite la comprobación. El panel no genera otra cuenta.

![Plan de instalación de Gitea](capturas/gitea.png)

[Ver el plan en móvil](capturas/gitea-movil.png)

**Si se interrumpe el alta o pierdes la contraseña**, la reinstalación conserva el estado anterior. Desde la consola privada de la VM, verifica el proyecto y el identificador completo del contenedor antes de usar las herramientas de administración de Gitea. Consulta las cuentas con `docker exec ID gitea -c /var/lib/gitea/custom/conf/app.ini admin user list`, sustituyendo `ID` por el identificador verificado. Si falta el administrador, utiliza `admin user create` con contraseña aleatoria y cambio obligatorio. Si ya existe, sigue el procedimiento de recuperación de Gitea. El restablecimiento de NEXUS solo afecta al panel.

### Copias de Kuma y Gitea

1. Selecciona la instancia como administrador. Anota algo que puedas comprobar después, como el historial de un repositorio privado. Elige una ventana de mantenimiento. La copia contiene datos y secretos sin cifrar.
2. En **Asistente**, escribe `Haz una copia de seguridad`, o pulsa **Copias → Crear copia**. Puedes usar el asistente local sin conexión a Codex. Si eliges Codex, solo se le pide clasificar tu mensaje. El servicio lo determina la selección del panel.
3. Revisa el nombre y confirma en dos minutos. NEXUS detiene la aplicación si estaba operativa, copia su volumen y verifica el arranque. Si estaba detenida o retirada, la copia la deja así. Puedes cambiar de servicio mientras esperas. Comprueba el resultado en **Copias** y el estado en el historial.
4. Para recuperar una copia, elige **Restaurar** junto a la fecha o pide `Restaura la última copia`. Revisa la fecha, asigna un nombre libre y confirma. Hace falta espacio para otro perfil. Al terminar, pulsa **Abrir** junto al nombre del perfil nuevo. El original se conserva y el destino permanece sin arrancar.
5. Antes de probar el destino, retira el original desde NEXUS. Así evitas que dos instancias envíen avisos o usen las mismas integraciones. Revisa el plan del nuevo perfil y comprueba **Reutilizar volumen conservado**. Reinstálalo en **Solo observar** en una red de laboratorio. Comprueba el acceso y los datos anotados. Asigna los lectores y permisos de intervención por separado.

![Copia local de Kuma y comprobación del arranque](capturas/copias.png)

[Ver las copias en móvil](capturas/copias-movil.png)

El panel muestra las doce copias válidas más recientes por instancia y deja de crear copias al alcanzar ese límite. **Eliminar** borra de forma permanente la copia seleccionada tras una segunda confirmación. Se conserva el volumen. Si cambia el estado o caduca el plan, vuelve a prepararlo. Si falla el arranque, revisa el estado antes de rearmar permisos.

**Recuperación sin panel.** Como alternativa para el propietario del servidor, con NEXUS detenido, `./install.sh --backup list` enumera las copias y los servicios retirados. Usa `./install.sh --backup create gitea` únicamente con el volumen retirado o `./install.sh --backup restore ID "Copia local"` con el identificador de una copia. Mantén el mismo directorio de estado.

**Límites de esta versión.** Cada copia contiene `manifest.json` y `volume.tar` bajo `.state/backups/ID/` o el directorio de estado configurado. Usa únicamente copias propias de la misma imagen del catálogo y conserva la carpeta completa con permisos privados. El archivo admite hasta 512 MiB de contenido y 20 000 entradas de tipo archivo regular o directorio en formato USTAR. Se rechazan enlaces, permisos especiales y propietarios distintos del usuario de la aplicación. Reserva espacio para el volumen restaurado y una segunda serialización temporal. El almacenamiento local comparte el riesgo de pérdida del disco con el original.

Si aparece un error de verificación, conserva la copia y el volumen de origen. Revisa los permisos, el espacio libre, los montajes y la imagen del catálogo. Evita las limpiezas globales de Docker. Una interrupción puede dejar un volumen pendiente de revisión.

## 4. Comprobar la recuperación

Con **Observar** activo, pulsa **Simular caída** y confirma. El estado cambiará a **Detenido**. Espera un ciclo de comprobación para comprobar que el contenedor sigue detenido. Autoriza **Un arranque** y revisa cómo aparece el intento en el registro. Tras verificar el sitio, el permiso se mostrará consumido.

![Resultado de la prueba de recuperación](capturas/recuperacion.png)

Otra caída requiere **Rearmar regla** o un arranque manual. Cerrar la pestaña no detiene la vigilancia. Selecciona **Observar** para desactivar futuras intervenciones. Para terminar el ensayo, pulsa **Retirar** y detén NEXUS con Ctrl+C o con `sudo systemctl stop nexus-tfg.service`. Si quieres conservar Nginx, omite la retirada y conserva el directorio de estado.

### Identidad sin verificar

El monitor desactiva la recuperación automática si detecta recursos que no coinciden con la instalación. Comprueba en el servidor el identificador de proyecto que muestra el panel, los identificadores completos de Docker y qué contenedores están conectados a la red. Puedes consultar los recursos sin modificarlos con estas órdenes. Sustituye el valor de ejemplo por el proyecto que ves en el panel.

```sh
proyecto=nexus-123456abcdef
docker container ls -a --no-trunc --filter "label=com.docker.compose.project=$proyecto"
docker network ls --no-trunc --filter "label=com.docker.compose.project=$proyecto"
docker network inspect --format '{{json .Containers}}' "${proyecto}_default"
```

Usa una cuenta con acceso al motor local. Mantén la salida de diagnóstico en el servidor. Si detectas un recurso ajeno, averigua su procedencia antes de intervenir. Evita borrar o desconectar recursos por su nombre. Cuando desaparezca el conflicto, espera una nueva comprobación del monitor, verifica el sitio y decide si quieres autorizar otro intento.

![Bloqueo de intervenciones en la vista móvil durante el ensayo con una red compartida](capturas/identidad.png)

**Instalaciones anteriores.** Si conservas un sitio creado con la plantilla de Nginx de la versión 0.4 sin identificadores guardados, sigue estos pasos.

1. Detén NEXUS con Ctrl+C o con `sudo systemctl stop nexus-tfg.service`. Conserva el proyecto y el directorio de estado.
2. Desde el repositorio, ejecuta `./install.sh --link-project` con el usuario propietario y el mismo `NEXUS_STATE`. Puede solicitar acceso temporal al grupo Docker.
3. Contrasta los dos identificadores con tu inventario. Si reconoces el sitio, confirma los primeros doce caracteres del identificador del contenedor. Si tienes dudas, cancela con Ctrl+C.
4. Inicia el panel y comprueba el sitio. La vinculación deja el proyecto en observación. El procedimiento rechaza proyectos ya vinculados, configuraciones incompatibles y recursos sustituidos durante la confirmación.

## 5. Resolver incidencias frecuentes

| Síntoma | Comprobación |
|---|---|
| El enlace ya se usó | Inicia sesión con tu cuenta. Solo antes del primer registro puedes reiniciar el panel para renovar el enlace |
| No hay acceso al motor | Verifica que el servicio de Docker y el socket Unix local están disponibles. No abras el socket a todos los usuarios |
| El directorio de estado se rechaza | Comprueba propietario y permisos 0700. Evita enlaces simbólicos y el directorio web |
| El estado indica fallo HTTP | Revisa la respuesta y el historial. No se concede un arranque automático por un fallo de contenido |
| El permiso figura como consumido y el sitio continúa detenido | El intento se registra antes de llamar a Docker. Tras una interrupción, revisa el historial y comprueba el estado del servicio antes de elegir **Rearmar regla**. Reiniciar NEXUS conserva el intento consumido |
| El panel se ha cerrado | Ejecuta de nuevo el instalador desde el mismo directorio y con la misma ruta de estado. Comprueba la política antes del siguiente ensayo |

## 6. Lista de aceptación de la instalación limpia

- [ ] Registrar versión de Ubuntu, arquitectura, recursos asignados, revisión Git e instantánea.
- [ ] Confirmar que el diagnóstico inicial detecta dependencias ausentes sin modificar el entorno.
- [ ] Cancelar la preparación y verificar que no se ha invocado APT.
- [ ] Repetir y aprobar la preparación. Registrar paquetes, duración y solicitudes de privilegios.
- [ ] Crear un perfil sin instalar, reiniciar y comparar identificador, nombre, prueba funcional y límites. Comprobar que un lector solo ve su instancia y bloquea la baja hasta su revocación.
- [ ] Ejecutar `python3 -m unittest discover -s tests -p test_updates.py` para comprobar la importación y el rechazo de manifiestos con claves temporales, sin modificar el catálogo del servidor.
- [ ] Instalar Nginx en observación, comprobar el identificador desde un cliente y guardar la evidencia sin credenciales.
- [ ] Reiniciar el panel y comprobar que conserva el identificador y la política sin reinstalar paquetes.
- [ ] Comprobar el segundo sitio tras retirar el primero y verificar que se conserva su historial. Retirar el segundo sitio.
- [ ] Comparar el plan solicitado por chat con el formulario y comprobar que el servicio sigue sin instalar antes de confirmar.
- [ ] Comprobar la consulta de boletines y activar y revocar el permiso de parcheo sin alterar la política de recuperación.
- [ ] En Kuma, crear una cuenta y acceder con ella en una sesión nueva tras reinstalar.
- [ ] En Gitea, cambiar la contraseña inicial y comparar el contenido y el historial de un repositorio privado tras recuperar y reinstalar.
- [ ] Restaurar una copia de Kuma o Gitea en un perfil independiente y repetir la comprobación de contenido sin arrancar el original.

## 7. Reproducir la prueba en GitHub Actions

En **Actions → Instalación en VM limpia → Run workflow**, selecciona la revisión que quieres comprobar. El ensayo usa una VM QEMU desechable en un runner de GitHub. La máquina recibe los archivos de la revisión por un archivo de Git, sin credenciales del repositorio. El registro conserva la versión y el resumen SHA-256 de la imagen.

Las líneas de diagnóstico sobre paquetes ausentes y la primera cancelación voluntaria son controles negativos. A continuación el ensayo aprueba las dependencias, omite la actualización general, espera al aviso de cambio de grupo y comprueba la respuesta del panel, la creación del administrador, el cierre y el nuevo inicio de sesión. La señal 15 al final corresponde al apagado de QEMU. Consulta el estado final del trabajo y el resultado de las pruebas para determinar si se completó.

Al completar el registro se crea un perfil sin instalar. El ensayo comprueba que conserva su proyecto, sus límites y la prueba **Contenido y 404** tras reiniciar Ubuntu y el panel. Al final se elimina el perfil y se verifica su ausencia del inventario. Las pruebas de firma utilizan claves efímeras en directorios temporales. La VM ejecuta también los cuatro casos del piloto con reglas y un control que introduce un segundo arranque manual. El observador debe detectar ese arranque aunque el sitio responda correctamente. También ejecuta los cuatro casos de mantenimiento con reglas, incluido el rechazo de un candidato que devuelve 200 en una ruta inexistente. La VM no necesita credenciales de Codex ni consulta proveedores de modelos.

Las pruebas de Kuma y Gitea también crean una copia en frío y arrancan otro perfil con un volumen nuevo. Antes de activar systemd se prueban la recuperación y reinstalación de Kuma y de Gitea con datos temporales y la sustitución del proyecto estático por la versión corregida de Nginx. La segunda fase activa systemd, instala dos sitios Nginx y reinicia Ubuntu. Solo el primero dispone de un intento de recuperación. El ensayo compara los identificadores de arranque del sistema, comprueba el rechazo de la sesión anterior y verifica el contenido HTTP. Después induce otra caída y reinicia el panel para comprobar que el permiso agotado sigue sin autorizar otro arranque. Tras retirar el primero, compara el historial del segundo, lo arranca manualmente y verifica su respuesta. Finalmente retira el segundo proyecto y la unidad. La prueba no mide aún el tiempo hasta el primer servicio desde el navegador ni sustituye la lista de aceptación manual.
