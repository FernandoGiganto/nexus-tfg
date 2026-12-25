# 2. Requisitos y trazabilidad

[Índice](README.md) · [Diseño](03-diseno.md)

## 2.1. Actores y límites

El administrador inicia NEXUS, elige una política y puede detener el ensayo o retirar el servicio. El monitor examina el estado en segundo plano. El motor Docker ejecuta los cambios y la aplicación gestionada proporciona una respuesta que puede observarse desde fuera del contenedor. El proveedor de IA, cuando está configurado, recibe observaciones resumidas y elabora una recomendación.

El prototipo se limita a una persona por instancia, una VM Linux privada y un proyecto de prueba. Se considera de confianza al administrador de la máquina. El navegador, la red y el modelo no deben poder elegir la ruta de un archivo del servidor, el nombre de una imagen arbitraria ni los argumentos de un comando.

## 2.2. Caso de uso principal

**CU-01. Desplegar y supervisar un sitio web.** El usuario dispone de acceso al servidor y ha clonado el repositorio. Al finalizar, debe poder identificar qué se ha instalado, si funciona y qué puede hacer el sistema ante una caída.

1. El usuario inicia el instalador. Si la máquina requiere paquetes compatibles, revisa la propuesta antes de permitir cambios.
2. El panel acepta una credencial inicial y abre una sesión. El administrador elige observación o un único arranque automático.
3. El panel presenta el proyecto, la imagen, el tipo de red, los límites y la política. El usuario puede volver atrás sin crear recursos.
4. Tras la confirmación, el ejecutor crea el proyecto. El verificador exige HTTP 200 y el marcador esperado. Solo una comprobación satisfactoria permite activar el arranque solicitado durante el alta.
5. Ante la parada del contenedor, el monitor aplica la política. Si procede arrancarlo, registra primero el consumo del permiso y comprueba después el resultado.
6. El usuario revisa el historial y decide si concede un nuevo intento, interviene o retira el proyecto.

**Excepciones relevantes.** Si el puerto del panel está ocupado, el arranque se interrumpe. Si la primera verificación falla, el servicio queda en observación. Si falla la persistencia del permiso, el arranque automático se cancela. Si el contenedor sigue activo y falla HTTP, la regla de arranque no es aplicable.

## 2.3. Matriz de trazabilidad de la versión 0.3

| ID | Objetivo | Criterio observable | Implementación | Evidencia y alcance |
|---|---|---|---|---|
| RF01 | OE1 | Diagnosticar el entorno sin instalar paquetes ni crear estado | [Instalador](../../install.sh) y [comprobación local](../../nexus/preflight.py) | [Pruebas del instalador](../../tests/test_bootstrap.py) y comprobación en Debian |
| RF02 | OE1 | Solicitar confirmación antes de usar APT en Ubuntu 24.04 | [Preparación](../../scripts/bootstrap.sh) | [APT simulado](../../tests/test_bootstrap.py). Pendiente la VM limpia |
| RF03 | OE1 | Revisar el plan, volver y desplegar con la política elegida | [Interfaz](../../web/app.js) | [Recorrido en Chromium](../../tests/browser.cjs) con ambas políticas |
| RF04 | OE2 | Conservar la observación si la primera verificación falla | [Aplicación](../../nexus/application.py) | [Prueba de sonda fallida](../../tests/test_lab.py) con motor simulado |
| RF05 | OE2 | Arrancar como máximo una vez por permiso y verificar el servicio | [Regla](../../nexus/domain.py) y [adaptador](../../nexus/compose.py) | [Ciclo Docker y fallo de persistencia](../../tests/test_lab.py) |
| RF06 | OE3 | Presentar un diagnóstico sin ejecutar su contenido | [Ollama](../../nexus/ollama.py) | [Respuesta simulada](../../tests/test_gateway.py). Pendiente el modelo real |
| RNF01 | OE2 | Rechazar credenciales caducadas, reutilización y órdenes ajenas al catálogo | [Acceso](../../nexus/access.py) y [pasarela](../../nexus/gateway.py) | [Sesiones](../../tests/test_access.py) y [órdenes](../../tests/test_gateway.py) |
| RNF02 | OE2 | Ejecutar el panel sin el socket de Docker ni montajes de escritura | [Lanzador](../../nexus/panel_process.py) y [servidor HTTP](../../nexus/api.py) | [Configuración](../../tests/test_gateway.py) y arranque real en Chromium |
| RNF03 | OE2 | Mantener el estado anterior y rechazar permisos de tipo incorrecto | [Persistencia](../../nexus/storage.py) | [Compatibilidad](../../tests/test_contracts.py) y [aislamiento](../../tests/test_isolation.py) |

## 2.4. Criterios aún pendientes

El catálogo ampliado deberá desplegar cuatro aplicaciones y distinguir las que admiten reversión. Una petición por chat y una selección equivalente en el catálogo deberán producir el mismo plan de operaciones. La comparación del OE4 exigirá que un evaluador pueda reconstruir para cada ensayo qué conocía el agente, qué propuso, qué se autorizó y qué observó el cliente.
