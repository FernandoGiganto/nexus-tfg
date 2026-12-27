# Decisión 001 · Monolito modular con puertos y adaptadores

**Estado** — Adoptada para el prototipo de un servidor.

El experimento exige poder sustituir la estrategia de decisión sin cambiar las operaciones disponibles, la política ni la prueba funcional. El núcleo serializa los cambios sobre la aplicación de prueba. La decisión 002 separa la interfaz HTTP del proceso que controla Docker.

## Dependencias del código

```mermaid
flowchart TD
    main[__main__ · ensamblaje] --> panel_process
    main --> gateway
    panel_process -. canal privado .-> api
    main --> compose
    main --> storage
    gateway --> application
    gateway --> assistant
    assistant --> domain
    gateway --> ollama
    ollama --> assistant
    ollama --> application
    compose --> docker_resources
    docker_resources --> application
    compose --> application
    application --> domain
    storage --> domain
```

- **domain** define los estados, las órdenes públicas y la condición de arranque. Solo una combinación de las 64 posibles autoriza la recuperación automática.
- **application** coordina las operaciones y define los contratos Runtime y Store. El monitor interno y las órdenes del ejecutor comparten el bloqueo de escritura. Las lecturas obtienen la última instantánea inmutable publicada.
- **compose** traduce operaciones concretas a Compose y comprueba el marcador HTTP. **storage** conserva el formato JSON inicial y valida los permisos al cargar. **ollama** recibe una instantánea y devuelve texto.
- **api** valida el origen y sirve el panel. **gateway** valida la sesión y traduce las solicitudes. **__main__** crea los adaptadores, adquiere el bloqueo del directorio y controla la vida del monitor.

## Fallos y consecuencias

El monitor registra el intento antes del arranque. Si falla la escritura, se cancela la acción. Si el proceso cae entre la escritura y la ejecución, puede perderse un intento autorizado. Se prioriza evitar un segundo arranque inadvertido. El usuario puede rearmar la regla tras inspeccionar el servicio.

La sustitución del archivo JSON es atómica en el mismo sistema de archivos. No existe una transacción conjunta con Docker. Una interrupción durante la instalación o retirada puede requerir reconciliar el estado. El historial conserva cien eventos y no sustituye al registro externo del futuro experimento.

La decisión 007 describe la comprobación de identidad previa a cada intervención.

## Alternativas y evolución

Distribuir cada módulo como servicio añadiría fallos de red, despliegues y autenticación entre componentes al laboratorio. Se aplaza esa complejidad hasta que exista una necesidad de aislamiento o escalado. El segundo servicio del catálogo permitirá identificar qué partes del adaptador Nginx merecen extraerse. El futuro agente propondrá una acción y se evaluará con la misma autorización y comprobación posterior que las reglas.

# Decisión 002 · Separar la interfaz HTTP del ejecutor

**Estado** — Adoptada en la versión 0.2.

El componente más expuesto interpreta HTTP y sirve la interfaz. Arranca sin privilegios en un contenedor de Python con dos montajes de lectura. Antes de anunciar disponibilidad, comprueba el UID, las capacidades efectivas, la prohibición de adquirir privilegios, los sistemas de archivos de solo lectura y la ausencia del socket estándar. El proceso anfitrión conserva la sesión, las políticas, el monitor, el almacenamiento y las operaciones Docker. El usuario sigue ejecutando un único script.

## Contrato de comunicación

El frontal transmite una lista JSON por línea con la ruta y la autorización. Las rutas de cuentas, perfiles y chat admiten un tercer elemento con campos específicos. El ejecutor responde con el código HTTP y un objeto JSON. El canal usa la entrada y salida estándar del contenedor con el registro de Docker desactivado. Se evita abrir otro puerto para el ejecutor. Nunca se debe imprimir información de depuración por este canal.

Desde 0.4 cada petición admite hasta 4096 bytes contando el salto de línea. Una trama truncada o excesiva cierra el canal. El ejecutor acepta el canje inicial, la lectura del estado, el diagnóstico y las acciones enumeradas en el dominio. El panel no selecciona proyecto, imagen, modelo, volumen ni argumentos de Compose. La IA devuelve texto. El monitor solo se activa desde el anfitrión.

## Costes y límites

Hay una solicitud en curso por canal. Las operaciones largas pueden dejar la interfaz ocupada, mientras el monitor sigue en su hilo. Si se pierde el canal, el supervisor finaliza y detiene la vigilancia. El reinicio recupera el estado persistido e invalida las sesiones. Solo se genera un enlace si falta el administrador. La separación reduce los permisos del servidor HTTP, pero el frontal sigue viendo las credenciales de las sesiones que transmite. Véase [el modelo de amenazas](SECURITY.md).

# Decisión 003 · Preparación del entorno y alta guiada

**Estado** — Implementada en 0.3. La instalación de paquetes y el arranque se verificaron en Ubuntu 24.04.5 con QEMU y KVM.

El arranque se divide en una parte POSIX que puede ejecutarse antes de disponer de Python y una comprobación local en Python que valida puerto y estado. La preparación por APT se ofrece en Ubuntu 22.04, 24.04 y 26.04. La prueba completa del instalador usa 24.04. La actualización general tiene una confirmación independiente porque puede afectar a servicios ajenos al laboratorio. Una vez creada la cuenta y satisfechas las dependencias, el arranque omite APT. En otros sistemas compatibles se reutiliza el entorno existente. Esta elección reduce las combinaciones de gestores de paquetes que hay que mantener y probar.

La preparación funciona antes de instalar Python. En Ubuntu, `scripts/apt-progress.sh` emplea Bash para resumir la salida estándar de APT y propagar los fallos de la tubería. La entrada y el canal de errores siguen conectados al proceso original. La lectura tiene un límite de espera de 200 ms para mostrar preguntas sin salto de línea. El contador mide líneas reconocidas y se actualiza solo en una terminal interactiva. Las traducciones o formatos desconocidos se conservan. El modo detallado prescinde del filtro. Docker admite silenciar únicamente el progreso de descarga de la imagen del panel.

La cabecera se muestra antes de consultar el contexto de Docker. El script captura la salida estándar para obtener el socket y comprueba por separado el código de salida. Si falla la consulta o falta la dirección, muestra un diagnóstico propio y se detiene. En WSL el arranque interactivo permite repetir la consulta tras activar la integración. Cada intento debe devolver un socket Unix local. El modo de comprobación se limita a comunicar el fallo.

El asistente de alta presenta dos planes cerrados. Ambas órdenes comienzan en observación. En la variante con autorización se persiste el permiso únicamente tras verificar la primera respuesta funcional. Si la verificación falla, el usuario conserva la posibilidad de revisar el servicio desde el panel. El contrato de comunicación mantiene la prohibición de enviar argumentos libres al ejecutor.

La configuración persiste al volver a ejecutar el instalador. El inicio manual conserva el proceso en primer plano. La decisión 006 describe la ejecución opcional como servicio tras completar el alta.

# Decisión 004 · Identidad persistente y sesiones revocables

**Estado** — Adoptada en 0.4.

El ejecutor separa la identidad en disco de las sesiones en memoria. El registro inicial exige el enlace de consola y un directorio de cuentas vacío. Una vez creado el administrador, solo este puede dar de alta lectores. La pasarela exige una sesión vigente antes de consultar estado o solicitar cambios. El monitor continúa con la autorización previamente concedida aunque termine la sesión del administrador.

La trama conserva dos campos para las operaciones sobre servicios. Solo las rutas de cuentas admiten un tercer elemento JSON de hasta 2048 bytes en HTTP. Se validan los campos requeridos y se rechazan argumentos adicionales. El navegador no asigna roles. Una petición de estado nunca incluye verificadores, contraseñas o sales.

Al iniciar sesión se sustituye el token anterior de esa cuenta. El límite global de cinco fallos en sesenta segundos prioriza el uso del laboratorio por un grupo pequeño. Puede afectar a usuarios legítimos y desaparece al reiniciar. El canal serializa las operaciones de gestión de cuentas. Antes de paralelizarlas habría que revisar la atomicidad de la revocación y las escrituras concurrentes.

# Decisión 005 · Recuperación local del administrador

**Estado** — Implementada para el laboratorio de un único servidor.

Una contraseña olvidada impide utilizar el panel. Un flujo por correo requeriría mantener un canal de entrega y gestionar la caducidad y el canje de enlaces. La recuperación local aprovecha una autoridad que ya existe en este despliegue. El propietario del directorio privado puede intervenir desde la consola del servidor. Esta opción exige acceso a Linux y una pausa de la monitorización.

El instalador deriva la opción de recuperación antes de preparar paquetes o consultar Docker. El módulo de terminal comprueba la instalación existente y toma el mismo bloqueo exclusivo que el panel durante toda la operación. El arranque ordinario puede crear el directorio y el archivo de bloqueo. La recuperación solo abre los existentes. La cuenta se carga después de adquirir el bloqueo para evitar sobrescribir cambios de otra instancia.

El almacén de cuentas comparte las reglas de creación de credenciales entre alta y restablecimiento. La sustitución conserva el nombre, el rol y los registros de lectura. El formato en disco sigue siendo la versión 1. El monitor y las sesiones residen en el proceso detenido. Si se utiliza systemd, la parada explícita de la unidad mantiene el proceso detenido durante la intervención.

# Decisión 006 · Servicio opcional de systemd

**Estado** — Implementada para una instalación por anfitrión con el motor Docker del sistema.

El primer arranque se mantiene en primer plano para entregar el enlace de registro en la terminal. Después del alta, una unidad de sistema puede ejecutar el monitor y el frontal al arrancar Linux. Un servicio de usuario con inicio persistente exigiría resolver por separado el acceso al motor Docker tras cerrar sesión. Una unidad de sistema permite asignar el grupo suplementario solo al proceso del servicio y coordinar su arranque con Docker. El coste es que la instalación y la retirada requieren sudo y que la copia de trabajo queda vinculada a un proceso con control del motor.

La activación valida la cuenta, el estado, el puerto y las rutas. Solo se trasladan a la unidad el directorio, el UID, la ruta de estado, el puerto, el modelo opcional y el socket local fijo. Se prepara un archivo de root y se publica mediante enlace exclusivo para evitar sustituir una unidad existente. Si falla el arranque se intenta deshabilitar y retirar la unidad recién creada. Antes de retirarla se comprueban su propietario, su identificador y la ruta del repositorio.

El proceso gestionado requiere los archivos del alta previa y comparte el bloqueo del modo manual. Solo notifica disponibilidad a systemd tras recibir la señal del frontal aislado. Las sesiones siguen en memoria y la autorización del monitor se recupera del disco. La política de reinicio de systemd afecta al panel. La decisión de recuperar Nginx permanece en el dominio. Una parada solicitada por el operador permite restablecer las credenciales sin relanzar el monitor.

# Decisión 007 · Identidad del despliegue y operaciones por identificador

**Estado** — Implementada para el proyecto Nginx de un contenedor y una red privada.

El nombre del proyecto permite encontrar candidatos, pero se puede reutilizar. Antes del alta se comprueba que el espacio de nombres esté libre. Compose crea los recursos sin arrancar el contenedor, con una etiqueta aleatoria de instalación compartida entre este y la red. El ejecutor contrasta ambos identificadores completos y los guarda en el estado antes de solicitar el primer arranque. Un error de escritura interrumpe el alta. Pueden quedar recursos detenidos que requieren revisión manual.

El dominio conserva los identificadores como un valor inmutable. El ejecutor los pasa a las operaciones del adaptador. La pasarela los excluye del estado público y el contexto automático del modelo contiene observaciones resumidas. El adaptador consulta el inventario de Docker, los vínculos de red y los parámetros de la plantilla antes de actuar. El arranque, la parada y la retirada utilizan identificadores completos. La retirada vuelve a verificar la red una vez eliminado el contenedor. Esta estrategia añade llamadas al motor y evita que una operación colectiva sobre el proyecto afecte a un recurso recién añadido.

La falta de correspondencia cancela el permiso automático y oculta el puerto. El monitor continúa observando y un administrador puede conceder otro permiso tras resolver la incidencia. Para estados anteriores sin identificadores, la vinculación por terminal exige reconocer la plantilla, confirmar el identificador y repetir la inspección. No se asigna retroactivamente la etiqueta de instalación a un contenedor antiguo.

El catálogo futuro requerirá definir para cada plantilla los miembros y las conexiones permitidas. La regla de una única aplicación por red se limita a este sitio de prueba.

# Decisión 008 · Supervisión por servicio

**Estado** — Adoptada en 0.5 para dos sitios Nginx.

El identificador de servicio es estable y pertenece a una enumeración cerrada. Cada entrada tiene su propio proyecto Compose, almacén, bloqueo de operaciones y monitor. Al abrir el directorio, el ejecutor valida que los proyectos, los recursos registrados y las etiquetas de instalación sean distintos antes de iniciar los monitores. Una sonda lenta deja al otro monitor avanzar. El canal de órdenes del navegador sigue atendiendo una petición cada vez.

El panel consulta `/api/overview` para entrar en un sitio autorizado. Después utiliza `/api/services/{id}/{acción}`. El ejecutor resuelve el identificador, comprueba los permisos y obtiene el estado del servicio seleccionado. La selección pertenece a la pestaña. Cambiar de sitio descarta el plan en revisión y el informe anterior. Las rutas históricas de servicio designan siempre el primer sitio y pasan por el mismo control de acceso.

Conservar `state.json` para el sitio original y añadir `state-web-2.json` permite actualizar instalaciones existentes y guardar un intento sin reescribir los eventos vecinos. El coste es que una lectura conjunta puede reflejar instantes distintos. Para operaciones que abarquen varios servicios habría que definir cómo confirmar o deshacer cambios parciales.

La cuenta de administración es global. Cada lector recibe acceso a un sitio. Los registros antiguos se interpretan con alcance limitado al primero. La siguiente escritura de cuentas guarda el formato 2 para impedir que una versión anterior ignore el alcance. Una lista arbitraria de proyectos exigiría gestionar altas y bajas de identificadores y la vigencia de los permisos cuando se reutilicen.

# Decisión 009 · Catálogo y ciclo de vida de los datos

**Estado** — Adoptada en 0.6.

El catálogo asocia los identificadores existentes a Nginx y añade `kuma`. Define la imagen fijada por digest, el puerto interno, el usuario, los límites y la prueba HTTP. La pasarela entrega al navegador los valores del plan. El ejecutor reconstruye el despliegue a partir del catálogo local y solo admite las operaciones enumeradas. La política de un intento y el bloqueo por proyecto se reutilizan sin añadir condiciones específicas de Kuma al dominio.

Uptime Kuma utiliza SQLite y un volumen local externo a Compose. Una ruta del anfitrión permitiría inspeccionar los archivos directamente, pero exigiría gestionar permisos y rutas distintas en cada servidor. El volumen reduce esa configuración y exige un procedimiento específico para copiar o restaurar datos. La primera descarga precede a la creación del volumen.

El contenedor y la red cambian al reinstalar. El volumen conserva una etiqueta aleatoria propia y el nombre del proyecto. El archivo `state-kuma.json` guarda la referencia en los recursos mientras está instalado y en `retained` mientras está retirado. Una reinstalación exige encontrar el volumen anterior libre y con las etiquetas correctas. El panel solo recibe un indicador booleano. Una interrupción entre la creación y la primera escritura puede dejar recursos sin registrar. Se requiere revisión local antes de reutilizarlos.

La sonda de Nginx compara el marcador del proyecto. La de Kuma comprueba el tipo y el campo correspondiente de la respuesta de `/api/entry-page`. El valor inicial de `entryPage` puede ser nulo. La prueba de disponibilidad evita iniciar sesión en cada sondeo. La persistencia se verifica por separado en un navegador con una cuenta desechable.

## Interfaz

Se sigue la variante Matte Black de NEXUS, con OpenMono Nerd y símbolos locales. Los servicios se seleccionan en la barra lateral o en pestañas en móvil. El estado se resume mediante un indicador con nombre accesible. Las acciones muestran el destino al confirmar. El historial aparece desde el primer evento. Las instrucciones extensas se mantienen en el manual.

# Decisión 010 · Primer acceso y persistencia de Gitea

**Estado** — Adoptada en 0.7.

La receta fija el destino del volumen. En Gitea el mismo volumen contiene la configuración, el secreto de aplicación, SQLite y los repositorios. El directorio alternativo de configuración de la imagen se monta en memoria. Se simplifica así la comprobación de propiedad y se evita un volumen anónimo. Este diseño acopla el crecimiento de los repositorios al espacio disponible para la base de datos. Retirar conserva el volumen. Su pérdida exige una copia independiente.

La sonda de Gitea exige una respuesta satisfactoria de la base de datos y de la caché en `/api/healthz`. La prueba de integración verifica por separado el contenido y el historial Git. El supervisor puede así trabajar sin una cuenta de la aplicación.

Permitir que el primer visitante se registrase expondría el alta a otros procesos locales. La plantilla bloquea la instalación interactiva y el registro. Tras verificar la disponibilidad de una instalación nueva, el adaptador comprueba de nuevo el contenedor e invoca la utilidad de Gitea con argumentos fijos. La contraseña aleatoria viaja como resultado de la operación hasta el administrador. El estado del laboratorio y el registro de eventos quedan fuera de ese recorrido. En una reinstalación se omite el alta. Una interrupción entre la creación de la cuenta y la entrega de la respuesta exige intervención local.

# Decisión 011 · Consultas y planes comunes a los servicios

**Estado** — Adoptada en 0.8.

El catálogo del servidor suministra al panel el nombre de cada instancia, el símbolo, los avisos y el tipo de almacenamiento. La navegación y la asignación de lectores se construyen con los servicios autorizados. Dos instancias de una misma aplicación comparten plantilla y pueden tener permisos diferentes. Los identificadores y las recetas siguen definidos en el servidor. Admitir perfiles aportados por el usuario requerirá validar sus recursos y definir cómo verificar su funcionamiento.

El asistente recibe el destino en la ruta y la pregunta en el cuerpo de la petición. El módulo `assistant` consulta una instantánea inmutable y reconoce un conjunto limitado de expresiones. Una petición de instalación válida devuelve la misma vista que usa el formulario. El navegador abre la revisión en observación. Confirmar es una segunda petición que pasa por las comprobaciones ordinarias del ejecutor. El permiso automático nunca se deduce del texto.

En el modo opcional de modelo se remite a Ollama una pregunta independiente y un resumen del servicio. La respuesta del modelo solo puede aportar texto. NEXUS calcula el permiso a partir de la misma instantánea, se lo facilita al modelo y lo presenta de forma independiente para poder contrastar la interpretación. NEXUS descarta cualquier otro campo generado. Mantener el historial breve en la vista reduce los datos que recibe el modelo, a costa de tener que repetir el contexto de una pregunta anterior. Mientras responde se ocupa el canal del panel. Los monitores se ejecutan por separado.

# Decisión 012 · Vigilancia de avisos y parcheo por instancia

**Estado** — Adoptada en 0.9.

El agente de seguridad es un proceso de decisión basado en reglas. Un hilo consulta boletines públicos y mantiene resultados por componente y versión. El adaptador HTTP solo admite proveedores fijos. Recibe documentos acotados, extrae identificadores e intervalos y compara versiones en el servidor. El hilo no invoca operaciones de despliegue. El registro de terminal agrupa los avisos por componente cuando aparecen entradas nuevas o cambian sus datos. Distingue coincidencias e incertidumbre y señala la presencia de avisos críticos. La vista de administración conserva los identificadores y enlaces del último resultado en memoria. Al reiniciar, los avisos pueden volver a aparecer. La conexión a las fuentes puede fallar sin detener la recuperación.

El catálogo local contiene la transición revisada entre dos imágenes fijadas por digest. Actualizar a la última etiqueta disponible permitiría reaccionar antes, pero introduciría código sin revisar, posibles cambios incompatibles y una dependencia directa de la respuesta remota. La versión 0.9 exigía incorporar cada transición en una revisión de confianza de NEXUS. El monitor puede aplicarla incluso si un boletín deja de estar disponible. El permiso de parcheo comienza desactivado y se conserva por servicio.

La sustitución solo se admite para el sitio estático sin volumen. El ejecutor consume de forma preventiva el permiso, prepara otro proyecto, comprueba la imagen y la respuesta HTTP del candidato y vuelve a verificar el original. Guarda la nueva identidad y restituye el permiso antes de retirar el anterior. Tras un fallo previo al cambio, conserva el proyecto original y trata de retirar el candidato. El coste es necesitar recursos para dos instancias y cambiar de puerto y de identificador. Los datos de usuario exigen un procedimiento de copia, migración y restauración independiente.

Si se interrumpe el proceso entre operaciones de Docker y la escritura de estado, puede quedar un proyecto adicional. El historial conserva los nombres que permiten localizarlo. Si la retirada del original falla después de la sustitución, se mantiene el candidato verificado, se revoca el permiso de parcheo y se registra una advertencia. La versión anterior puede seguir accesible hasta su retirada manual.

# Decisión 013 · Instancias configurables y catálogo firmado

**Estado** — Adoptada en 0.10.

El registro de instancias de `nexus/registry.py` conserva los cuatro identificadores anteriores. Deriva cada perfil de una plantilla del servidor y guarda solo su nombre, plantilla y dos límites. El identificador aleatorio se usa en las rutas y en las asignaciones de lectura. El canal del panel serializa las altas y bajas. Al crear un perfil se escribe primero el estado vacío y después se publica el registro mediante sustitución de archivo. Una interrupción puede dejar un estado sin referencias, pero el registro no lo adopta automáticamente. El arranque exige el estado de cada perfil registrado.

Cada instancia tiene un supervisor. La baja señala su finalización, espera al hilo y conserva el historial en disco. El agente de seguridad recorre una copia del inventario y agrupa consultas por componente y versión. El límite de doce perfiles adicionales acota los hilos y las peticiones simultáneas al motor. La plantilla determina el volumen, la prueba y las capacidades. Aceptar Compose libre ampliaría la compatibilidad y permitiría al navegador solicitar montajes del anfitrión.

La importación local mediante `nexus/updates.py` usa el bloqueo del estado y [OpenSSH](https://man.openbsd.org/ssh-keygen) para verificar los bytes del manifiesto. La clave de confianza se instala por separado. El catálogo conserva las referencias anteriores para identificar servicios aún pendientes de migración. Cada importación avanza desde el último destino y cada instancia autorizada puede pasar directamente al más reciente porque el sitio estático carece de datos que migrar. La firma permite separar la revisión de la imagen de una nueva publicación del ejecutor. El coste actual es interrumpir la supervisión al importar, conservar la clave y revalidar hasta 32 firmas en cada inicio. Una instalación sin historial no necesita OpenSSH para iniciar el panel.

# Decisión 014 · Separar la propuesta, el permiso y la verificación

**Estado** — Piloto en 0.11.

El panel mantiene el supervisor basado en reglas y el diagnóstico de solo lectura. El piloto de terminal crea instancias desechables y opera con la misma función de autorización y el mismo método de arranque del supervisor. Esta separación evita que una prueba con un proveedor externo consuma permisos de instalaciones existentes.

`nexus/decisions.py` reduce el estado a cuatro hechos. El modo B aplica una regla. En C, `nexus/agents.py` consulta dos veces al mismo proveedor. Un rol clasifica el estado y el otro recibe los hechos y la clasificación para proponer arranque o abstención. La salida se valida contra un vocabulario cerrado. El administrador elige el proveedor fuera de la sesión web. Se han probado [Codex CLI](https://developers.openai.com/codex/noninteractive/) con la sesión de ChatGPT del usuario y [Ollama con esquema JSON](https://docs.ollama.com/capabilities/structured-outputs). El primero evita la carga local de inferencia a cambio de dependencia de la cuenta, la red y la cuota. El segundo permite reproducir la primera serie en un equipo con el modelo disponible.

La consulta transcurre fuera del bloqueo de la instancia. Al volver, el ejecutor exige la misma instantánea en memoria y repite la sonda. Incluso si el operador anuló y volvió a conceder el permiso, la instantánea ha cambiado y se descarta la propuesta. Antes del arranque se guarda el veredicto y se persiste el intento consumido. Un fallo de escritura interrumpe la acción. La autorización registrada por sí sola no acredita una llamada al motor.

El controlador examina la fecha del último arranque en Docker y comprueba por HTTP el identificador de proyecto sin consumir el diagnóstico como evidencia. Ambos verificadores usan el mismo anfitrión y motor. Una comparación de dos instantes detecta cambios del último arranque, aunque no cuenta todos los eventos intermedios. La decisión 016 incorpora el recuento al segundo protocolo del piloto.

# Decisión 015 · Acceso privado opcional al panel

**Estado** — Integración en laboratorio. Pendiente el ensayo entre dispositivos.

El túnel SSH sigue disponible para la primera alta. Para consultas frecuentes desde el móvil, [Tailscale Serve](https://tailscale.com/kb/1312/serve) permite conservar una dirección HTTPS privada. El administrador debe aprobar el nodo y controlar la política de red. La disponibilidad pasa a depender de un proveedor externo y el nombre del certificado se registra públicamente.

`nexus/tailnet.py` gestiona un nodo propio en espacio de usuario. Así se evita modificar la VPN, las rutas o el DNS del anfitrión. La contrapartida es otro contenedor con estado persistente. El nodo publica el puerto local de Docker. El panel comparte su espacio de red y mantiene los dos montajes originales de lectura. Serve termina TLS en el puerto 443 del nodo y reenvía al mismo puerto del bucle interno. Así, la aplicación evita abrir un segundo puerto de destino en la red privada. El umbral para puertos sin privilegios se fija en 443 dentro del espacio de red. El acceso local rechaza conexiones al bucle interno cuando se comparte la red, ya que el cliente en espacio de usuario puede reenviar allí tráfico de otros puertos. Separar las dos entradas permite restringir el alta al canal local sin deducir la procedencia de cabeceras reenviadas.

La opción predeterminada conserva la instalación local. Tras la autorización interactiva se guarda la identidad verificada en `remote.json`. Un arranque posterior comprueba el mismo nodo y destino. Si falla la preparación, se retira el contenedor creado y el panel vuelve al modo local. Si Docker no confirma la retirada, se interrumpe el arranque. La opción `--local` retira la preferencia y deja la revocación del nodo en manos del propietario de la red.

# Decisión 016 · Recuento de arranques en el piloto

**Estado** — Aplicada al segundo protocolo del piloto.

Las marcas de inicio permiten detectar que hubo un arranque. Dos arranques consecutivos también producen una marca nueva. Para comprobar el límite de RF20 se añade una suscripción a los [eventos del motor](https://docs.docker.com/reference/cli/docker/system/events/) antes de la observación inicial. El historial retrospectivo del motor es limitado. La suscripción evita tener que recuperar ese historial o sincronizar el reloj del motor con el controlador.

El adaptador `scripts/pilot_events.py` consulta la versión de la API local y abre un flujo HTTP por el socket Unix. Filtra por tipo, identificador completo del contenedor y acciones `start` y `destroy`. El controlador espera la confirmación HTTP antes de decidir y lee el flujo después de retirar el proyecto. El evento de retirada permite distinguir una abstención observada de un flujo truncado. Los límites de lectura protegen frente a respuestas incompletas o excesivas. Si falla la observación se intenta la limpieza y el ensayo queda incompleto.

El piloto conserva la comprobación HTTP y la comparación de marcas. El recuento aporta una medida adicional independiente de la propuesta del agente. Los tres mecanismos comparten anfitrión y confían en el motor. La suscripción cubre un solo contenedor por ensayo. No atribuye una operación a una persona ni garantiza la recepción de todos los eventos bajo saturación.

# Decisión 017 · Comprobaciones funcionales por perfil

**Estado** — Aplicada a las tres plantillas.

Una portada válida puede ocultar un error de enrutamiento. El administrador elige al crear el perfil si quiere una segunda petición tras superar la comprobación básica. El registro valida la clave contra la plantilla y conserva la opción básica cuando falta el campo en un perfil anterior. El catálogo define la ruta, el código esperado, los indicadores de contenido y el mensaje de fallo. Así se pueden observar dos instancias con criterios distintos sin aceptar destinos ni código del navegador.

El adaptador diferencia el fallo básico de la degradación. En ambos casos se bloquea el parcheo automático y se conserva el intento de arranque. Solo una parada comprobada permite consumirlo. El asistente local explica la degradación con el mensaje del catálogo. La política del dominio sigue siendo independiente de HTTP.

La opción ampliada añade una conexión local por comprobación básica satisfactoria. Un cambio de marcado puede generar un aviso aunque la aplicación funcione. Por ello, al revisar una imagen de Kuma o Gitea hay que validar también la respuesta de su página en las pruebas de integración.

# Decisión 018 · Separar la propuesta de parcheo de la aceptación del candidato

**Estado** — Aplicada al piloto de mantenimiento y a la autorización del supervisor.

La regla de recuperación solo decide si arrancar un contenedor. Sustituirlo por otra imagen exige un permiso propio y evaluar un segundo proyecto. El módulo `nexus/maintenance.py` distingue la aplicabilidad técnica, la propuesta y el veredicto. El supervisor usa reglas locales. Solo el piloto admite dos consultas opcionales a Codex. Reutiliza el ejecutor de parches del panel para que las dos modalidades se sometan a las mismas comprobaciones.

El primer rol recibe el estado funcional y la aplicabilidad. El segundo incorpora el diagnóstico y el permiso. El ejecutor vuelve a comprobar el servicio bajo su bloqueo, descarta respuestas obsoletas y exige que el veredicto quede registrado antes de preparar el candidato. El catálogo determina ambas imágenes. Los servicios con volumen quedan excluidos. Si el candidato falla, el ejecutor conserva el original y desactiva el reintento.

Los casos de actualización y rechazo son indistinguibles antes de la ejecución. El ensayo cambia una respuesta de Nginx en la configuración temporal del segundo candidato. Un cliente adicional comprueba la ruta antes de su retirada. La traza distingue una decisión incorrecta, una abstención, un cambio aplicado y un candidato descartado. La prueba requiere recursos para dos proyectos simultáneos. La espera del modelo y las comprobaciones añaden tiempo que se mide por separado.

# Decisión 019 · Copia en frío y restauración en un perfil independiente

**Estado** — Aplicada a los volúmenes de Kuma y Gitea.

Retirar una instancia conserva el volumen. Si se pierde ese volumen, reinstalar el contenedor deja de ser suficiente. La primera implementación, que se conserva como alternativa de recuperación, se ejecuta con el panel detenido, bajo su bloqueo exclusivo y con el servicio retirado. Así se evita copiar una base SQLite mientras la aplicación escribe en ella. El coste es una ventana sin servicio y sin supervisión del panel. Una copia en caliente exigiría coordinar, entre otros elementos, la base de datos de Gitea y sus repositorios.

El propietario elige una instancia de NEXUS, sin introducir rutas de Docker. El contenedor auxiliar lee el volumen en modo de solo lectura y transmite un TAR sin compresión. El directorio privado de cada copia contiene ese archivo y un manifiesto con la referencia de la imagen, la instancia, la fecha, los límites del perfil, la prueba y el resumen SHA-256. El identificador de 32 cifras hexadecimales procede del resumen del manifiesto. El directorio aparece con su nombre definitivo al terminar la escritura.

Para restaurar se validan el manifiesto, la imagen y la copia antes de crear otro volumen. Se reconstruyen los archivos en ese volumen vacío y se vuelven a serializar en orden estable. Si los resúmenes coinciden, se publica un perfil con nombre nuevo, sin instalación ni permisos de intervención. El operador elige cuándo arrancarlo y comprueba la aplicación. La comparación de archivos es independiente de la prueba de acceso al servicio.

El espacio adicional puede alcanzar dos veces el tamaño de la copia durante la restauración. El contenedor auxiliar y los servicios comparten el mismo motor local. Una interrupción entre la creación del volumen y la publicación del perfil puede dejar un recurso sin registrar. Si falla la restauración se intenta retirar únicamente el volumen nuevo, previa verificación de identidad y ausencia de usuarios.

# Decisión 020 · Gestión desde NEXUS tras el alta

**Estado** — Aplicada al arranque persistente y a las copias locales.

El recorrido ordinario de administración comienza en el panel. El instalador conserva la autorización del anfitrión. En un servidor con systemd puede abrir un frontal temporal limitado al registro local. Tras crear la cuenta revoca la sesión recién emitida, responde al navegador y cierra el frontal. El instalador espera a que se liberen el puerto y el bloqueo, y pide la autorización de sudo desde la cuenta original. El servicio definitivo valida la cuenta y el estado. La transición obliga a iniciar sesión una vez y evita transferir la contraseña o la sesión entre procesos. Si se cancela el último paso, se conserva la cuenta. El modo manual sigue disponible.

La decisión 019 exigía detener la supervisión para copiar una instancia. El agente de copias comparte el bloqueo del servicio con el monitor y ejecuta el trabajo en un hilo independiente. Se admite un solo trabajo de copia, restauración o borrado a la vez. Mientras dure se bloquean las altas y bajas de perfiles y las órdenes sobre el origen. Las demás instancias siguen bajo supervisión. El cierre normal espera al auxiliar. La lista se reconstruye desde los manifiestos y el resultado del último trabajo se conserva en memoria.

El formulario y el asistente usan el mismo plan. El asistente local reconoce peticiones acotadas. Si se elige Codex, el modelo puede proponer crear, consultar o restaurar, o abstenerse. La pasarela exige una nueva petición del administrador para confirmar. Solo se puede proponer el borrado desde la lista. El plan caduca en dos minutos y se vincula a la sesión, la instancia, la operación, la copia y el estado observado. Un plan nuevo sustituye al anterior.

Si el servicio está operativo, el ejecutor suspende la recuperación automática antes de detenerlo. Solo vuelve a habilitar el permiso anterior tras verificar la respuesta del mismo contenedor, conservando el consumo previo. Si falla la escritura intenta recuperar el servicio tras verificar su identidad. Una identidad dudosa bloquea la intervención. Si la instancia estaba detenida o retirada, la copia no la arranca. Una interrupción durante la pausa puede requerir un arranque manual desde el panel. El perfil restaurado permanece sin desplegar para evitar duplicar integraciones activas.
