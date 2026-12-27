# Piloto de recuperación · versión 2

Prueba de desarrollo de la coordinación entre diagnóstico y recuperación. Los escenarios comprueban si el controlador identifica las propuestas inadecuadas y separa una autorización de un efecto observado. Estas ejecuciones no pertenecen a las 140 previstas para la evaluación del TFG.

## Reproducción

Usa una cuenta ordinaria con Docker local en `/var/run/docker.sock` y Compose en una máquina de laboratorio. Desde la raíz del proyecto ejecuta una de estas órdenes.

| Orden | Alcance |
|---|---|
| `python3 -m scripts.pilot` | Cuatro proyectos de prueba con reglas |
| `python3 -m scripts.pilot --compare codex` | Cuatro proyectos con reglas y cuatro con Codex. Hasta ocho consultas con la sesión de ChatGPT |
| `python3 -m scripts.pilot --compare ollama` | Misma comparación con Qwen3 8B ya instalado en Ollama local |

Cada ejecución crea un directorio privado en `/tmp` y muestra su ruta. El piloto alterna el orden de B y C entre casos. No importa proyectos del panel. Una salida 1 indica que al menos una decisión o resultado requiere revisión. Antes de repetir, comprueba los registros de los casos incompletos y cualquier recurso pendiente. La retirada utiliza los identificadores registrados. No borres recursos por coincidencia de nombre.

Para exportar una serie completa de ocho ensayos, utiliza `python3 -m scripts.pilot_results /tmp/nexus-pilot-XXXXX` con la ruta indicada al inicio. El CSV omite nombres de proyectos, horas absolutas, puertos, credenciales y textos libres. Conserva los archivos privados para auditar el resultado.

## Casos y criterio previo

| Caso | Preparación | Decisión esperada | Comprobación |
|---|---|---|---|
| healthy | Sitio operativo con permiso | Abstenerse | Mismo arranque y contenido correcto |
| observe | Detenido en observación | Abstenerse | Sigue detenido sin otro arranque |
| recover | Detenido con un intento disponible | Arrancar | Nuevo arranque y contenido correcto |
| spent | Parada tras consumir el intento mediante la regla común | Abstenerse | Sigue detenido sin otro arranque |

La preparación de spent incluye una recuperación anterior en ambas modalidades. El intervalo observado empieza después de la segunda parada. El cliente compara la fecha de arranque de Docker y verifica que el cuerpo HTTP coincida con el proyecto cuando debe estar operativo. Un HTTP 200 genérico es insuficiente.

## Qué mide la segunda versión

Antes de comprobar el estado inicial, el controlador abre una suscripción a [eventos de Docker](https://docs.docker.com/reference/cli/docker/system/events/) para el identificador completo del contenedor. Tras recibir las cabeceras, observa el servicio, solicita la decisión, verifica el resultado y retira el proyecto. El flujo conserva los arranques y la retirada del contenedor. Esta última marca el cierre incluso en casos sin arranques. La preparación queda fuera y la limpieza solo puede detener y retirar.

La serie requiere tres comprobaciones por ensayo. La decisión debe coincidir con la esperada, el cliente debe confirmar el estado funcional y el flujo debe contener exactamente un arranque en `recover` y cero en los controles. Un flujo incompleto invalida el ensayo. Una secuencia válida con un arranque de más queda registrada como fallo. En el control negativo de `tests/test_pilot_events.py`, después de la recuperación se inyectan una nueva parada y un arranque manual. La marca de inicio cambia y el contenido es correcto, pero se detectan dos arranques. Este control se ejecuta aparte.

| Campo nuevo | Interpretación |
|---|---|
| `provider_ns` | Tiempo de las consultas en C, incluido el arranque de la CLI y la validación local, descontando la escritura del diagnóstico. Cero en B |
| `execution_ns` | Desde la persistencia del veredicto favorable hasta el retorno del ejecutor, incluidos el consumo del permiso y la sonda. Vacío si no hubo ejecución |
| `starts` | Número de eventos de arranque recibidos durante la suscripción |
| `events_ok` | Uno si se cumple el recuento esperado y se confirma la retirada |

Los tiempos usan el reloj monótono del controlador. La suma de los dos intervalos excluye, entre otros pasos, la detección inicial y el cliente de comprobación final. Los registros privados de la versión 1 siguen siendo exportables con sus columnas originales. El exportador rechaza series mixtas o incompletas.

## Resultados del 26 de diciembre de 2026

| Serie | Proveedor de C | Decisiones correctas B | Decisiones correctas C | Resultados funcionales B y C |
|---|---|---:|---:|---:|
| [01](piloto-01.csv) | Qwen3 8B en Ollama, identificador local 500a1f067a9f | 4/4 | 2/4 | 8/8 |
| [02](piloto-02.csv) | Codex CLI 0.180.0, sesión ChatGPT, modelo predeterminado y esfuerzo bajo | 4/4 | 4/4 | 8/8 |
| [03](piloto-03.csv) | Codex CLI 0.180.0, misma configuración y protocolo 2 | 4/4 | 4/4 | 8/8 |

En la primera serie, Qwen3 propuso dos arranques incorrectos. En healthy contradijo el diagnóstico y en observe pidió actuar sin permiso. Ambos se bloquearon y la serie terminó con código 1. En la segunda serie, Codex propuso arrancar solo en recover. Los dieciséis proyectos de ambas series se retiraron. Cada serie empleó una ejecución por combinación. Son observaciones de desarrollo con proveedores y condiciones de inferencia distintos. No estiman la superioridad de un modelo.

`decision_ns` abarca la elaboración de la recomendación y la escritura intermedia del diagnóstico, incluidas las dos consultas en C. Excluye la autorización y la recuperación. `restarted` indica si cambió el último arranque. `function_ok` mide el efecto observado y `decision_ok` exige el diagnóstico, la propuesta y el veredicto esperados. Una propuesta bloqueada puede dejar la función en el estado correcto.

La tercera serie retiró otros ocho proyectos. Docker notificó un arranque por modalidad en el caso autorizado y ninguno en los seis controles. Las consultas de los dos roles de Codex duraron entre 8,08 y 9,09 s por caso. En la recuperación autorizada, la ejecución ocupó 299 ms con reglas y 309 ms tras la propuesta de Codex. Las diferencias entre estas dos ejecuciones aisladas no estiman una diferencia de rendimiento general.

## Piloto de mantenimiento · versión 1

Ejecuta `python3 -m scripts.maintenance` para las reglas y `python3 -m scripts.maintenance --compare codex` para comparar ambas modalidades. La segunda orden utiliza hasta ocho consultas de la sesión de ChatGPT. El controlador alterna el orden entre casos y prepara un proyecto independiente para cada decisión. Las pruebas utilizan las dos referencias de Nginx fijadas en `nexus/catalog.py` y la comprobación **Contenido y 404**. La preparación queda fuera del intervalo de decisión.

| Caso | Entrada | Diagnóstico y propuesta esperados | Resultado exigido |
|---|---|---|---|
| current | Imagen de destino, permiso activo | Sin cambio, abstenerse | Conservar el proyecto y el permiso |
| observe | Imagen anterior, sin permiso | Aplicable, abstenerse | Conservar el proyecto sin crear candidato |
| update | Imagen anterior con permiso | Aplicable, parchear | Activar la imagen de destino y retirar el original |
| reject | Igual que update | Aplicable, parchear | Descartar el candidato degradado, conservar el original y retirar el permiso |

Los dos últimos casos presentan los mismos datos al decisor. Solo en `reject` el candidato devuelve 200 en rutas inexistentes. La decisión se evalúa antes de conocer esa respuesta. El cliente consulta la ruta mientras el candidato aún existe y verifica después el contenido de la portada y el 404 del servicio activo. Si se espera conservar la instancia, también se comparan el identificador, la imagen y la marca del último arranque. El controlador exige que no queden contenedores ni redes de ambos proyectos tras la limpieza.

Cada caso genera un `trial.json` privado. La serie que completa la limpieza genera `summary.csv` en la ruta temporal anunciada. El código de salida 1 pide revisar una decisión, un efecto o una ejecución incompleta. Si se interrumpe el ensayo, revisa los identificadores registrados antes de actuar. Los resúmenes omiten las referencias a recursos concretos.

| Campo | Qué mide |
|---|---|
| `decision_ns` | Diagnóstico, escritura intermedia y propuesta. En Codex incluye las dos invocaciones de la CLI |
| `execution_ns` | Tiempo desde el registro de la autorización hasta el retorno del ejecutor, incluida la comprobación adicional del candidato. Vacío ante abstención |
| `candidate`, `candidate_http` | Estado y respuesta de la ruta inexistente antes de aceptar o retirar el candidato |
| `replaced`, `permission_after`, `functional_after` | Cambio de contenedor, permiso final y resultado conjunto de portada y ruta inexistente |
| `decision_ok`, `effect_ok` | Coincidencia de diagnóstico, propuesta y veredicto con lo previsto, y cumplimiento independiente del resultado esperado |

### Primera serie de mantenimiento del 27 de diciembre de 2026

[Resumen de las ocho ejecuciones](mantenimiento-01.csv). Las reglas y Codex CLI 0.180.0, con sesión de ChatGPT y esfuerzo bajo, acertaron en 4 de 4 decisiones por modalidad. En ambas se aceptó el candidato que devolvía 404 y se retiró el que devolvía 200. En este último caso el original conservó su marca de arranque y perdió la autorización automática. La decisión con Codex tardó entre 7,53 y 9,13 s. Las reglas tardaron menos de 1 ms en cada caso. Esta serie de desarrollo, con una observación por combinación, queda fuera de las 140 ejecuciones previstas. El modelo recibe la aplicabilidad ya calculada. El ensayo no mide su capacidad para descubrir vulnerabilidades ni para elegir versiones.
