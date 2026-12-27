# Seguridad del laboratorio

## Ámbito de confianza

Versión experimental para un administrador en una VM Linux privada. Se confía en el usuario del sistema, el directorio de instalación, el navegador, el motor Docker local y su configuración. La red externa, las páginas de otros orígenes, los servicios gestionados y las respuestas del modelo quedan fuera de ese perímetro. Mantén la publicación de Docker en bucle local. Para acceder desde otro equipo utiliza el túnel SSH del README o habilita el acceso privado descrito en el manual.

## Amenazas y controles

| Riesgo | Medida aplicada | Verificación |
|---|---|---|
| Acceso del panel al motor | Contenedor con dos montajes de lectura, sin socket Docker. El ejecutor valida de nuevo la credencial y acepta una lista cerrada de acciones sin parámetros | tests/test_gateway.py y comprobación de aislamiento al arrancar |
| Reutilizar un enlace de terminal | Canje único bajo bloqueo en cinco minutos. Sesión distinta con caducidad absoluta de ocho horas | tests/test_access.py |
| Solicitudes desde otro origen | Autorización explícita, comprobación de Host y Origin, política de contenido y rechazo del monitor como orden HTTP | tests/browser.cjs |
| Alteración de permisos persistentes | Directorio privado, rechazo de enlaces simbólicos en archivos de control, escritura temporal privada y validación de tipos | tests/test_isolation.py y tests/test_contracts.py |
| Contenedor con privilegios innecesarios | UID y GID 101, sin capacidades, raíz de solo lectura, espacio temporal limitado, sin volúmenes del anfitrión y con límites de memoria y procesos | tests/test_isolation.py y prueba real de Compose |
| Acción duplicada o permiso perdido | Persistir el intento antes del arranque. Ante un error de escritura se detiene la operación | tests/test_lab.py |
| Instrucción emitida por el modelo | Diagnóstico opcional y de solo lectura, últimas ocho entradas y estado resumido, presentación como texto | tests/test_lab.py y revisión de web/app.js |

## Operación y respuesta

- El enlace inicial aparece en la consola. No redirijas la salida a registros compartidos. El navegador retira el fragmento y guarda la sesión en sessionStorage. Un script malicioso del mismo origen podría leerla. No se admiten extensiones del panel ni scripts externos.
- Si se filtra una sesión, detén el proceso para invalidarla. Una contraseña filtrada exige retirar el acceso a la instancia hasta sustituir las credenciales. Revisa los contenedores y el estado del laboratorio antes de volver a arrancar. La caducidad de la sesión no cancela permisos de mantenimiento concedidos. Selecciona Observar para desactivar la recuperación.
- El endurecimiento del contenedor se aplica a nuevas instalaciones. Para actualizar un Nginx de prueba antiguo, revisa primero la compatibilidad con el procedimiento de vinculación del manual. El digest garantiza reproducibilidad y requiere actualizar la referencia deliberadamente. Queda pendiente evaluar vulnerabilidades de la imagen antes de cualquier despliegue fuera del laboratorio.
- Comunica problemas de forma privada al responsable del repositorio. Incluye revisión, comportamiento observado y pasos mínimos sin credenciales ni datos domésticos.

## Acceso privado opcional

La red de Tailscale, sus administradores y el contenedor que termina TLS forman parte de la frontera de confianza si se activa esta opción. Limita la política de acceso del nodo al personal autorizado y al puerto TCP 443. La identidad de red por sí sola no concede una sesión de NEXUS. El nombre DNS puede aparecer en [registros públicos de transparencia de certificados](https://tailscale.com/kb/1153/enabling-https). El proxy puede ver credenciales y contenido. No actives el acceso en una red que no controles.

El alta requiere terminal y consentimiento. El contenedor del nodo ejecuta la imagen oficial por digest, con el usuario del instalador, sin capacidades, dispositivo TUN, socket Docker ni rutas anunciadas. Solo monta su estado privado. El panel comparte red con el nodo y carece de acceso a sus archivos. La publicación local sigue ligada a 127.0.0.1. La entrada local rechaza las conexiones por el bucle interno cuando comparte red con el nodo. El segundo servidor HTTP escucha en el puerto 443 del bucle interno, exige el nombre esperado, comprueba el origen HTTPS en cada POST y deniega el registro. Las cabeceras de identidad reenviadas carecen de autoridad.

En cada arranque, NEXUS comprueba el identificador, el nombre DNS y la configuración completa de Serve antes de conectar el panel. Rechaza Funnel y destinos adicionales. Las pruebas de `tests/test_tailnet.py` cubren el rechazo y la separación de accesos. La validación no detecta cambios posteriores hechos por el administrador de Docker. Conservar `.state/tailscale/` equivale a conservar la identidad del nodo. No compartas ese directorio ni los enlaces de alta. Tras un cierre forzado revisa en Docker si ha quedado un nodo en ejecución. Ante una filtración, revócalo en Tailscale, detén el panel, arranca con `--local` y revisa las cuentas.

## Riesgos pendientes

El proceso HTTP está separado del ejecutor. Un panel comprometido podría usar la credencial que transmite durante una sesión activa y solicitar las operaciones permitidas. El contenedor dispone de conectividad de red en el puente de Docker. Aunque la publicación del puerto se limita a 127.0.0.1, evita compartir el puente con cargas no fiables. El ejecutor mantiene acceso al motor local y consulta Ollama desde el anfitrión. El estado local no resiste a un usuario con permisos equivalentes. El servidor HTTP de desarrollo carece de protección completa frente a saturación. Antes de ampliar el acceso se requiere limitar la concurrencia y revisar la gestión de cuentas para entornos compartidos. El diario local no es una auditoría independiente.

Referencias de diseño sobre [permisos del motor Docker](https://docs.docker.com/engine/security/) y [gestión de sesiones de OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

## Preparación del anfitrión en 0.3

Ejecuta el instalador desde un clon de confianza con una cuenta ordinaria. En Ubuntu 22.04, 24.04 y 26.04 se presenta la lista de paquetes antes de modificar índices o iniciar la instalación. El script utiliza los repositorios configurados en la máquina y solicita a APT que no retire paquetes. Los paquetes pueden iniciar servicios y alterar la red del anfitrión. La actualización general requiere una segunda decisión y puede incluir paquetes ajenos a NEXUS. Se admiten dependencias nuevas y se rechazan retiradas. Cancelar un paso posterior conserva los cambios ya aplicados. El instalador avisa de un reinicio pendiente y deja la decisión al operador. Para iniciar un motor detenido mediante systemd exige el paquete docker.io, el destino local convencional sin socket y la aprobación del operador.

En el modo compacto APT conserva su confirmación. El instalador omite la lista de paquetes que se actualizarán y conserva el resumen de la operación. Si necesitas revisar cada nombre antes de decidir, inicia con `./install.sh --verbose`. El filtro se ejecuta con el usuario del instalador, fuera de sudo. El canal de errores permanece visible y el fallo de APT interrumpe el arranque. Ambos modos imprimen el enlace de alta si falta el administrador. No publiques registros que lo contengan.

Si la consulta del contexto de Docker falla, el instalador descarta su salida estándar. En WSL puede repetir la misma consulta por indicación del usuario. Si el fallo persiste, termina sin elegir un motor alternativo. La indicación para WSL depende del entorno y de la versión del núcleo. No concede permisos ni modifica el contexto. Comprueba qué motor controla el socket local antes de autorizar cambios, especialmente si varias distribuciones usan Docker Desktop.

Si la cuenta carece de acceso al socket convencional, el instalador puede solicitar ejecutar el proceso con el grupo docker durante esa sesión. La [documentación de Docker](https://docs.docker.com/engine/install/linux-postinstall/) advierte que ese permiso equivale a disponer de privilegios de root sobre el anfitrión. El script no amplía los permisos del socket y no incorpora la cuenta al grupo de forma permanente. Si no deseas conceder acceso, cancela el inicio.

## Cuentas y revocación en 0.4

El primer enlace solo permite registrar al administrador. Se mantienen los verificadores de contraseñas con sal aleatoria individual y scrypt en `.state/accounts.json`. El archivo se escribe con permisos 0600 fuera de los recursos web. Los parámetros proceden de la [guía de almacenamiento de contraseñas de OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). Las sesiones se invalidan por cierre, caducidad, sustitución o reinicio. Eliminar un lector revoca su sesión.

La contraseña atraviesa el frontal HTTP local. Limita la conexión al propio equipo o a un túnel SSH. Un frontal comprometido podría leer contraseñas y tokens. Usa credenciales exclusivas del laboratorio. El límite de intentos fallidos es global y podría bloquear temporalmente a otros usuarios. No elimines el fichero de cuentas para recuperar el acceso.

## Restablecimiento local

La autoridad para ejecutar `./install.sh --reset-admin` procede del control de la cuenta Linux propietaria del directorio privado y del archivo de cuentas. Confirmar el nombre evita actuar por error sobre otra instalación. Cualquier proceso con el mismo UID ya podría modificar esos archivos. Protege la cuenta del sistema y la terminal, especialmente si utilizas SSH. Ante una intrusión en el anfitrión, cambiar la contraseña de NEXUS por sí solo resulta insuficiente.

El panel y la recuperación comparten el bloqueo exclusivo del directorio. La recuperación exige detener el panel, lo que descarta las sesiones en memoria y pausa el monitor. Se conserva la autorización de mantenimiento existente. La escritura cambia únicamente el registro del administrador y utiliza una sal nueva. Si la terminal no permite ocultar la entrada, se cancela la lectura. No hay ruta HTTP de restablecimiento ni intervención de Docker o del modelo.

## Servicio de sistema opcional

La unidad se instala tras confirmar con sudo. Ejecuta el código del repositorio con el UID del propietario del estado y el grupo suplementario docker. Cualquiera que pueda modificar el código ejecutado o sustituir su ruta puede llegar a controlar el anfitrión. Mantén el repositorio y sus directorios superiores bajo control de usuarios de confianza. Detén el servicio antes de actualizar la copia de trabajo y revisa los cambios antes de arrancar. La restricción de escritura del sistema de archivos y la eliminación de capacidades no limitan la autoridad del socket de Docker.

La unidad contiene rutas y configuración visibles localmente. Evita incluir secretos en ellas. El arranque del servicio exige una cuenta de administración existente, descarta la salida estándar y no inicia el registro. Si el directorio de estado o la cuenta desaparecen, investiga la causa antes de volver a ejecutar el modo manual. La retirada del servicio conserva los archivos de estado y los proyectos Docker. Una interrupción durante la instalación puede requerir revisar el estado de la unidad con systemctl.

## Recursos gestionados por Docker

Los identificadores completos de contenedor y red se contrastan con el inventario local y con las etiquetas del proyecto. En despliegues nuevos se añade una etiqueta aleatoria por instalación. Esta etiqueta es visible para quien tiene acceso a Docker. Su función es comprobar la correspondencia, no autenticar al usuario. La autoridad de ejecución sigue en el proceso local y en la política de cada operación.

La detección de una red compartida se limita a los extremos que Docker informa en el momento de la inspección. Un contenedor ajeno detenido puede carecer de un extremo activo. Las consultas y las operaciones del motor no forman una transacción. Un proceso con control de Docker podría intervenir entre ambas. Reserva la VM para el laboratorio y evita gestores concurrentes del mismo proyecto.

Si una instalación queda incompleta, conserva el estado y comprueba los recursos antes de cualquier intervención. La vinculación local solo admite la plantilla anterior sin etiqueta de instalación y exige confirmación del operador. No sirve para sustituir los identificadores de una instalación existente. Las pruebas de colisión, sustitución y aislamiento están en [test_ownership.py](tests/test_ownership.py).

## Límites entre sitios en 0.5

El ejecutor admite dos identificadores, `web` y `web-2`. Se resuelven mediante una tabla de archivos internos. Cada lector solo puede consultar el sitio asignado, incluido el resumen inicial. El diagnóstico se reserva al administrador y recibe el estado del sitio solicitado. Una ruta desconocida o un intento de seleccionar otro proyecto mediante el cuerpo se rechazan antes de llamar a Docker.

El alcance de lectura se conserva al retirar y reinstalar Nginx en el mismo sitio, igual que el historial. Revoca los lectores antes de reutilizarlo para otro destinatario. Al actualizar, los lectores antiguos quedan adscritos al primer sitio. Guarda una copia privada del directorio completo con el panel detenido antes de cambiar de versión. Las versiones anteriores no admiten el formato 2 de cuentas.

Ambos sitios comparten anfitrión, ejecutor y motor Docker. Una cuenta administrativa comprometida puede intervenir en los dos. Una identidad duplicada en disco bloquea el arranque completo. Si falta el archivo secundario se inicializa un sitio vacío en observación para admitir instalaciones anteriores. Los recursos que hayan quedado huérfanos requieren revisión manual. Conserva los dos archivos y evita restaurarlos por separado.

## Datos de Uptime Kuma en 0.6

La cuenta de Kuma es independiente de las de NEXUS. El primer cliente que complete el alta controla la aplicación. Usa una VM privada de un único operador, termina el alta de inmediato y reenvía el puerto solo por un túnel de confianza. Una cuenta de lectura de NEXUS recibe el historial y el estado de Kuma sin el puerto. Cualquier proceso con acceso a la interfaz local de la VM podría descubrirlo. El cierre de sesión en NEXUS no revoca sesiones de Kuma.

El contenedor se ejecuta con UID y GID 1000, sin capacidades adicionales ni socket Docker. La raíz es de solo lectura y los datos se montan en `/app/data`. Se rechazan controladores distintos de local, opciones de montaje, etiquetas distintas, volúmenes compartidos y rutas imprevistas. El administrador del motor puede falsificar etiquetas o cambiar recursos entre dos comprobaciones. Se presupone su confianza.

El servicio puede realizar conexiones salientes. Limita la conectividad de la VM y usa únicamente destinos de prueba autorizados. La variante slim y los permisos reducidos limitan los tipos de monitor disponibles. NEXUS solo comprueba la API de entrada de Kuma. El diagnóstico local no recibe la base de datos, contraseñas ni destinos de los monitores.

La retirada conserva el volumen, los lectores y el historial. No existe una operación de purga desde el panel. Protege el volumen y el directorio de estado, también al hacer copias. Si falta el volumen registrado o si está ocupado, la intervención se bloquea. Revisa el inventario en el servidor antes de seguir. Las pruebas automatizadas eliminan exclusivamente sus volúmenes desechables tras verificar las etiquetas.

## Primer acceso a Gitea en 0.7

La [imagen rootless de Gitea](https://docs.gitea.com/installation/install-with-docker-rootless/) se ejecuta como 1000:1000, sin capacidades, con la raíz de solo lectura y un puerto HTTP ligado a la interfaz local. La plantilla deshabilita el alta pública, SSH, Actions y los paquetes. Los repositorios son privados. El servicio mantiene conectividad saliente. Restringe el tráfico de la VM y usa únicamente datos de laboratorio.

Gitea genera la contraseña de su administrador y exige cambiarla en el primer acceso. La contraseña inicial puede usarse hasta ese cambio. Solo se devuelve en la respuesta de instalación al administrador y se borra del diálogo al cerrarlo. El navegador, las herramientas de desarrollo, las extensiones y el canal de administración deben ser de confianza. Evita trazas HTTP y capturas durante el alta. Para el acceso remoto utiliza un túnel SSH al anfitrión.

La configuración, el secreto de aplicación, las cuentas y los repositorios comparten el volumen. Protege las copias con el mismo nivel de acceso. Una cuenta lectora de NEXUS no recibe el puerto ni la contraseña. La aplicación aplica su propia autenticación incluso a clientes locales. Una entrega interrumpida requiere revisar la cuenta desde la consola de la VM. El panel carece de una operación para leer o restablecer esa contraseña.

## Asistente por servicio en 0.8

La ruta de chat exige una sesión de administrador, un servicio del catálogo y los campos exactos `mode` y `message`. Admite hasta 300 caracteres imprimibles dentro de los límites de transporte. La consulta local usa una instantánea del servicio. La revisión del plan no crea recursos, no selecciona otra aplicación ni concede permisos de recuperación. La API sigue exigiendo autorización en la petición de instalación.

El modo de modelo requiere una aplicación instalada, un modelo configurado por el administrador del servidor y una selección explícita. En el modo Ollama se envían la pregunta actual, el nombre de la aplicación, el estado, la política y hasta ocho mensajes de eventos al adaptador local. NEXUS no incorpora credenciales ni el resto de la conversación al contexto. No pegues secretos en la pregunta. El operador de Ollama controla el tratamiento de esos datos. Usa un modelo local de confianza y revisa su configuración de red y registros.

La respuesta del modelo se limita a 2000 caracteres y se presenta como texto plano. Puede contener sugerencias equivocadas o engañosas. No ejecutes instrucciones sin comprobarlas. Las pruebas de `tests/test_assistant.py` y `tests/browser.cjs` cubren la denegación de acceso, el aislamiento de cada servicio y el tratamiento de respuestas simuladas que aparentan ser operaciones o controles.

## Vigilancia y parches en 0.9

El agente consulta por HTTPS las fuentes oficiales de Nginx, Gitea, Uptime Kuma, Moby y Docker Compose. Las peticiones identifican el proveedor o el repositorio. La dirección IP de salida es visible para esos proveedores. El agente no transmite inventarios, versiones, identificadores de proyecto, tokens ni registros. No sigue redirecciones y rechaza respuestas de más de 2 MiB. El lector comprueba los identificadores y reconstruye los enlaces. Las alertas se muestran al administrador y pueden aparecer en el registro local. Limita el acceso a ese registro.

Las reglas comparan versiones publicadas. Una coincidencia requiere comprobar la configuración, las correcciones retroportadas y el alcance del producto. Un fallo de fuente, un aviso sin rango interpretable y una consulta sin coincidencias se muestran por separado. El muestreo es limitado y la detección depende de la publicación de boletines. El resumen de terminal no constituye un historial de boletines. Los identificadores y enlaces se consultan en el panel con una sesión de administrador. La versión actual no ofrece cobertura completa de dependencias, detección de intrusiones ni avisos externos.

La instalación y los parches admiten solo imágenes fijadas en el catálogo de confianza. Ni una respuesta del modelo ni el contenido de un aviso pueden proporcionar la imagen de destino. El digest identifica el contenido aprobado. La revisión de la procedencia de la imagen sigue siendo responsabilidad de quien mantiene el catálogo. El permiso de parcheo es independiente del permiso de recuperación y se revoca ante una pérdida de identidad. Las actualizaciones del anfitrión y las migraciones de datos quedan excluidas. Revisa cualquier proyecto residual indicado en el historial tras una interrupción.

## Perfiles y autoridad de actualización en 0.10

Solo la administración puede crear y eliminar perfiles. El ejecutor rechaza campos adicionales, identificadores aportados en el alta, límites fuera de rango y nombres duplicados. Comprueba la memoria y el límite de procesos efectivos en Docker antes de intervenir. Los identificadores de perfil y de proyecto son independientes del nombre visible. Un perfil con lectores, instalación o volumen retenido no admite la baja. Los límites individuales no reservan capacidad global. Un administrador puede saturar la VM o acumular archivos históricos.

La autoridad de parches puede introducir código en las imágenes de Nginx. Usa una clave Ed25519 dedicada que se haya verificado por un canal independiente. El importador admite un manifiesto y una firma de hasta 4096 bytes cada uno, restringe el espacio de nombres y el repositorio y exige avance desde la referencia vigente. La firma acredita la procedencia del manifiesto. Quien publica debe verificar que el digest corresponde a la versión indicada y que la imagen es de confianza. El chat, la API y los boletines carecen de rutas de importación.

Se confía en el reloj y el directorio privado del propietario. El historial local registra la hora de aceptación. Un atacante con escritura local podría sustituir la clave, restaurar un historial antiguo o modificar el propio ejecutor. Aún no hay registro externo, rotación automática de claves ni revocación remota. Ante una posible filtración, detén el monitor, conserva las evidencias y revisa las imágenes y el estado desde una copia fiable antes de reanudarlo.

## Uso de Codex y piloto en 0.11

La sesión de ChatGPT está bajo control de la CLI del propietario. El adaptador solo admite el inicio de sesión de ChatGPT, excluye claves API del entorno del hijo y rechaza la ejecución como root. Utiliza un directorio de trabajo temporal vacío, modo de lectura, salida con esquema, sesiones efímeras y ejecución sin aprobaciones interactivas. Desactiva herramientas de shell, aplicaciones, complementos, búsquedas, imágenes, memorias y subagentes. Se descartan las salidas de diagnóstico del proceso. La CLI y su instalación local pertenecen a la frontera de confianza. Estas opciones no constituyen una máquina virtual ni garantizan que el proveedor no conserve datos. La protección del sistema de archivos de systemd puede impedir las escrituras propias de la CLI. El recorrido probado usa una cuenta ordinaria fuera de la unidad.

El chat remoto se activa con `NEXUS_MODEL=codex`. El administrador puede transmitir a OpenAI una pregunta libre, el nombre de la aplicación, el estado y el permiso. El piloto solo incluye hechos enumerados y la clasificación validada. Las instrucciones fijas y los esquemas acompañan las consultas. No incluyas identificadores privados ni secretos en el texto. Una sesión de administrador comprometida puede consumir cuota. Mantén el acceso local. No se transfieren credenciales al panel ni a GitHub Actions.

Las propuestas admitidas son arranque y abstención. Los fallos del proveedor y las respuestas inválidas quedan registrados y no conceden permisos. Ninguna orden, ruta, identificador de recurso o argumento de Docker procede de la salida generada. El piloto conserva estado y tiempos en un directorio privado de /tmp. Protege las trazas locales y publica únicamente los campos revisados del resumen.

## Observación del piloto

El controlador requiere acceso al socket local de Docker, con los mismos privilegios sobre el anfitrión que el resto del piloto. La suscripción de observación realiza una petición GET filtrada por el identificador completo del contenedor efímero. Solo conserva las acciones de arranque y retirada. Los atributos del evento pueden incluir etiquetas y se descartan. El panel y los agentes no reciben el flujo ni el socket. Los nombres de las acciones, los tiempos y los resultados se validan antes de exportar una serie completa. El CSV no autentica el origen de la evidencia. Conserva los archivos privados y limita la ejecución a un laboratorio de confianza.

## Comprobaciones funcionales por perfil

El perfil solo admite la clave básica o la adicional de su plantilla. El adaptador consulta por GET el puerto de bucle local verificado en Docker. Las rutas están fijadas en el catálogo. Las peticiones no llevan cookies ni credenciales y no siguen redirecciones. El tiempo de espera del socket es de dos segundos por operación. En la prueba adicional de HTML se lee como máximo un byte más de 32 KiB para rechazar documentos que excedan ese límite. La de Nginx solo requiere el código de respuesta. El panel y el chat reciben mensajes predefinidos, sin el cuerpo de la respuesta.

Un servicio que reproduzca los indicadores esperados puede superar la prueba sin funcionar correctamente. Tampoco se comprueba la ejecución de JavaScript ni la autenticación. La identificación del puerto depende del motor y del anfitrión de confianza. Una degradación requiere revisión y no concede al agente permiso para reiniciar ni cambiar la configuración.

## Piloto de mantenimiento

`python3 -m scripts.maintenance` opera sobre proyectos efímeros sin volumen en el Docker local. La variante `--compare codex` usa la sesión de ChatGPT del usuario. A las instrucciones fijas se añaden el estado, la aplicabilidad de la transición, el diagnóstico y el permiso. El modelo solo puede devolver categorías de diagnóstico y las propuestas `patch` o `abstain`. No recibe identificadores, direcciones, imágenes ni secretos de NEXUS. El adaptador de la CLI sigue necesitando su sesión local.

Una respuesta inválida, la falta del proveedor o un permiso revocado bloquean el cambio. Fallar al registrar la autorización también impide crear el candidato. El ensayo no añade al panel ninguna orden de inyección de fallos. El cliente de verificación y el ejecutor comparten el anfitrión y confían en el mismo motor. El directorio privado en `/tmp` contiene identificadores de laboratorio y las marcas de arranque. Solo el resumen de campos cerrados se destina a publicación. Los resultados son locales y carecen de autenticación de origen.

## Copias de aplicaciones

Las copias de Kuma y Gitea incluyen datos, cuentas y secretos de la aplicación **sin cifrar**. Se guardan en `backups/` dentro del estado local. El directorio de cada copia requiere permisos privados y los dos archivos se crean con modo 0600. Solo se admiten archivos regulares privados del propietario con un único enlace. Los resúmenes permiten detectar cambios respecto a una referencia conocida. Quien pueda escribir en el estado podría sustituir una copia y su identificador. Guarda aparte la referencia y protege cualquier réplica fuera del equipo. No importes archivos de terceros ni adjuntes los datos a un informe.

El administrador puede solicitar copias, restauraciones y eliminaciones desde el panel, incluso a través del acceso privado. Una sesión comprometida podría interrumpir una aplicación, duplicar secretos en otro volumen, agotar espacio o borrar copias. La confirmación protege frente a errores de uso y repeticiones, pero quien controla la sesión puede solicitar y confirmar su propio plan. El panel limita la creación a doce copias por instancia. No ofrece descarga ni importación. Los lectores carecen de acceso al inventario. El borrado se limita al manifiesto y al archivo del identificador revisado.

El chat de copias solo prepara una revisión. Al seleccionar Codex se envía la pregunta con un esquema cerrado. La respuesta nunca define rutas, identificadores, permisos ni nombres de destino. El ejecutor exige el plan de un solo uso, la sesión original, el mismo estado y un plazo de dos minutos. El inventario muestra metadatos de copias compatibles y la restauración comprueba el contenido. Un elemento ausente de la lista podría estar dañado o pertenecer a otra versión. Conserva una réplica independiente.

Antes y después de cada operación del auxiliar se comprueban la identidad y los usuarios del volumen. Para copiar un servicio instalado solo se admite el contenedor esperado y detenido. Para el volumen retirado o el destino se exige que no tenga usuarios. La inicialización de la raíz del volumen nuevo y vacío utiliza un proceso aislado con la capacidad CHOWN. Ese proceso nunca recibe el archivo. Los lectores y escritores de datos se ejecutan como 1000:1000, sin capacidades, red ni acceso al socket Docker. La copia circula por la entrada o salida estándar. El auxiliar no monta directorios del anfitrión. La imagen de Python es la del panel fijada por digest.

El lector acota el tamaño, el número de entradas y la profundidad. El escritor crea los archivos de forma exclusiva y rechaza rutas absolutas, componentes de retroceso, permisos especiales y enlaces. Solo procesa el archivo en el volumen nuevo. Verificar los bytes y la cabecera SQLite no certifica que las cuentas estén en buen estado o que los datos sean fiables. Al arrancar una copia, los monitores y las integraciones podrían reanudar comunicaciones con sus destinos. Usa un laboratorio aislado, revisa las credenciales y evita mantener dos instancias activas con los mismos datos.

## Alta y arranque persistente

En el primer inicio interactivo se puede ofrecer el acceso a Codex si existe su ejecutable. El instalador permite conservar esa selección en la unidad de systemd. La cuenta y la cuota de ChatGPT siguen siendo las del propietario. Cada consulta externa requiere elegir el proveedor en el asistente.

El alta temporal del modo persistente solo admite el registro local. Se cierra sin entregar una sesión al navegador y sin iniciar supervisores. La instalación de la unidad exige el consentimiento final desde la terminal del propietario, con el proceso de alta ya cerrado. La API carece de una ruta para ejecutar sudo o instalar la unidad. Protege el repositorio y las rutas de estado antes de conceder acceso permanente al motor.
