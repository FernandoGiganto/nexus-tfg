# Manual de NEXUS 0.3

[Repositorio](../../README.md) · [Memoria](../memoria/README.md) · [Seguridad](../../SECURITY.md)

## 1. Preparar una máquina de laboratorio

Usa una VM Linux privada con Git, una cuenta ordinaria y acceso a los registros de imágenes. El primer destino de instalación automática es Ubuntu Server 24.04 con sudo y el componente Universe de APT disponible. El camino con dependencias ya presentes se ha probado en Debian 13. La instalación completa en Ubuntu limpio sigue pendiente de validación.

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
| Faltan dependencias en Ubuntu 24.04 | Indica los paquetes pendientes y pregunta antes de actualizar índices e instalar mediante APT |
| Docker de otro proveedor sin Compose | Se detiene para evitar mezclar paquetes de orígenes diferentes |
| Usuario sin escritura sobre el socket convencional | Puede ofrecer iniciar el proceso con el grupo docker mediante sudo. Esta autorización concede control sobre el anfitrión durante la ejecución |
| Otra distribución sin dependencias | Muestra los requisitos pendientes y se detiene |

En Ubuntu se utilizan los paquetes de la distribución [docker.io](https://packages.ubuntu.com/noble/docker.io) y [docker-compose-v2](https://packages.ubuntu.com/noble/docker-compose-v2). Revisa los cambios que propone APT. Puedes cancelar antes de instalar. El script no modifica permanentemente los grupos del usuario. Consulta las [implicaciones del acceso al motor](https://docs.docker.com/engine/install/linux-postinstall/).

## 2. Abrir la sesión

Conserva la terminal abierta. El enlace privado aparece cuando el panel está listo. Es válido cinco minutos y se puede canjear una sola vez. La sesión dura hasta ocho horas y se conserva al recargar la misma pestaña. Para acceder desde otro equipo, abre en él un túnel con el mismo puerto en ambos extremos.

```sh
ssh -N -L 8787:127.0.0.1:8787 usuario@servidor
```

Si el puerto está ocupado, puedes probar `NEXUS_PORT=18787 ./install.sh --check` y luego `NEXUS_PORT=18787 ./install.sh`. Sustituye también ambos números del túnel. Mantén en privado el enlace y no lo incluyas en capturas o informes.

## 3. Instalar el primer servicio

![Primera pantalla del asistente](capturas/asistente.png)

1. Mantén **Solo observar** para el primer ensayo. Si eliges **Autorizar un arranque**, el permiso se activará únicamente tras una primera comprobación satisfactoria.
2. Pulsa **Revisar plan**. Comprueba el identificador del proyecto, la imagen, los límites y la política. **Volver** permite cambiar la elección sin desplegar nada.
3. Pulsa **Instalar Nginx**. La descarga inicial puede tardar. Espera al estado **Operativo** y comprueba el historial.
4. Si el navegador está en el servidor, usa **Abrir sitio**. Debe aparecer el identificador del proyecto. Si usas un túnel, el sitio tiene su propio puerto local. Reenvíalo por separado con el número que muestra la tarjeta.

<details>
<summary>Ver la revisión del plan en pantalla móvil</summary>

![Plan de instalación con un intento autorizado](capturas/revision-movil.png)

</details>

## 4. Comprobar la recuperación

Con **Observar** activo, pulsa **Simular caída** y confirma. El estado cambiará a **Detenido**. Espera un ciclo de comprobación para comprobar que el contenedor sigue detenido. Autoriza **Un arranque** y revisa cómo aparece el intento en el registro. Tras verificar el sitio, el permiso se mostrará consumido.

![Resultado de la prueba de recuperación](capturas/recuperacion.png)

Otra caída requiere **Rearmar regla** o un arranque manual. Cerrar la pestaña no detiene la vigilancia. Selecciona **Observar** para desactivar futuras intervenciones. Para terminar el ensayo, pulsa **Retirar** y después Ctrl+C en la terminal. Si quieres conservar Nginx, omite la retirada y conserva el directorio de estado.

## 5. Resolver incidencias frecuentes

| Síntoma | Comprobación |
|---|---|
| El enlace ya se usó | Vuelve a la pestaña original o reinicia el panel para obtener otro enlace |
| No hay acceso al motor | Verifica que el servicio de Docker y el socket Unix local están disponibles. No abras el socket a todos los usuarios |
| El directorio de estado se rechaza | Comprueba propietario y permisos 0700. Evita enlaces simbólicos y el directorio web |
| El estado indica fallo HTTP | Revisa la respuesta y el historial. No se concede un arranque automático por un fallo de contenido |
| El panel se ha cerrado | Ejecuta de nuevo el instalador desde el mismo directorio y con la misma ruta de estado. Comprueba la política antes del siguiente ensayo |

## 6. Lista de aceptación de la instalación limpia

- [ ] Registrar versión de Ubuntu, arquitectura, recursos asignados, revisión Git e instantánea.
- [ ] Confirmar que el diagnóstico inicial detecta dependencias ausentes sin modificar el entorno.
- [ ] Cancelar la preparación y verificar que no se ha invocado APT.
- [ ] Repetir y aprobar la preparación. Registrar paquetes, duración y solicitudes de privilegios.
- [ ] Instalar Nginx en observación, comprobar el identificador desde un cliente y guardar la evidencia sin credenciales.
- [ ] Reiniciar el panel y comprobar que conserva el identificador y la política sin reinstalar paquetes.
- [ ] Retirar el proyecto y comprobar que no se han alterado recursos ajenos.
