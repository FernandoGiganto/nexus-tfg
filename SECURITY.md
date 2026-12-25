# Seguridad del laboratorio

## Ámbito de confianza

Versión experimental para un administrador en una VM Linux privada. Se confía en el usuario del sistema, el directorio de instalación, el navegador, el motor Docker local y su configuración. La red externa, las páginas de otros orígenes, los servicios gestionados y las respuestas del modelo quedan fuera de ese perímetro. Mantén el panel en bucle local. Para acceder desde otro equipo utiliza el túnel SSH del README.

## Amenazas y controles

| Riesgo | Medida aplicada | Verificación |
|---|---|---|
| Reutilizar un enlace de terminal | Canje único bajo bloqueo en cinco minutos. Sesión distinta con caducidad absoluta de ocho horas | tests/test_access.py |
| Solicitudes desde otro origen | Autorización explícita, comprobación de Host y Origin, política de contenido y rechazo del monitor como orden HTTP | tests/browser.cjs |
| Alteración de permisos persistentes | Directorio privado, rechazo de enlaces simbólicos en archivos de control, escritura temporal privada y validación de tipos | tests/test_isolation.py y tests/test_contracts.py |
| Contenedor con privilegios innecesarios | UID y GID 101, sin capacidades, raíz de solo lectura, espacio temporal limitado, sin volúmenes del anfitrión y con límites de memoria y procesos | tests/test_isolation.py y prueba real de Compose |
| Acción duplicada o permiso perdido | Persistir el intento antes del arranque. Ante un error de escritura se detiene la operación | tests/test_lab.py |
| Instrucción emitida por el modelo | Diagnóstico opcional y de solo lectura, últimas ocho entradas y estado resumido, presentación como texto | tests/test_lab.py y revisión de web/app.js |

## Operación y respuesta

- El enlace inicial aparece en la consola. No redirijas la salida a registros compartidos. El navegador retira el fragmento y guarda la sesión en sessionStorage. Un script malicioso del mismo origen podría leerla. No se admiten extensiones del panel ni scripts externos.
- Si se filtra la credencial, detén el proceso para invalidarla. Revisa los contenedores y el estado del laboratorio antes de volver a arrancar. La caducidad de la sesión no cancela permisos de mantenimiento concedidos. Selecciona Observar para desactivar la recuperación.
- El endurecimiento del contenedor se aplica a nuevas instalaciones. Para actualizar un Nginx de prueba antiguo, usa Retirar y vuelve a instalarlo. El digest garantiza reproducibilidad y requiere actualizar la referencia deliberadamente. Queda pendiente evaluar vulnerabilidades de la imagen antes de cualquier despliegue fuera del laboratorio.
- Comunica problemas de forma privada al responsable del repositorio. Incluye revisión, comportamiento observado y pasos mínimos sin credenciales ni datos domésticos.

## Riesgos pendientes

La API y el ejecutor todavía comparten proceso y permisos de Docker. El estado local no resiste a un usuario con permisos equivalentes. El servidor HTTP de desarrollo carece de protección completa frente a saturación. Antes de ampliar el acceso se requiere aislar el ejecutor, verificar la propiedad de los recursos, acotar solicitudes y añadir gestión de identidades y revocación individual. El diario local no es una auditoría independiente.

Referencias de diseño sobre [permisos del motor Docker](https://docs.docker.com/engine/security/) y [gestión de sesiones de OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
