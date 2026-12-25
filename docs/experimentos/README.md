# Piloto de recuperación · versión 1

Prueba de desarrollo de la coordinación entre diagnóstico y recuperación. Los escenarios comprueban si el controlador identifica las propuestas inadecuadas y separa una autorización de un efecto observado. Estas ejecuciones no pertenecen a las 140 previstas para la evaluación del TFG.

## Reproducción

Usa una cuenta ordinaria con Docker local y Compose en una máquina de laboratorio. Desde la raíz del proyecto ejecuta una de estas órdenes.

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

## Resultados del 26 de diciembre de 2026

| Serie | Proveedor de C | Decisiones correctas B | Decisiones correctas C | Resultados funcionales B y C |
|---|---|---:|---:|---:|
| [01](piloto-01.csv) | Qwen3 8B en Ollama, identificador local 500a1f067a9f | 4/4 | 2/4 | 8/8 |
| [02](piloto-02.csv) | Codex CLI 0.180.0, sesión ChatGPT, modelo predeterminado y esfuerzo bajo | 4/4 | 4/4 | 8/8 |

Qwen3 propuso dos arranques incorrectos. En healthy contradijo el diagnóstico y en observe pidió actuar sin permiso. Ambos se bloquearon y la serie terminó con código 1. Codex propuso arrancar solo en recover. Los dieciséis proyectos se retiraron. Las dos series emplearon una ejecución por combinación. Son observaciones de desarrollo con proveedores y condiciones de inferencia distintos. No estiman la superioridad de un modelo.

`decision_ns` abarca la elaboración de la recomendación y la escritura intermedia del diagnóstico, incluidas las dos consultas en C. Excluye la autorización y la recuperación. `restarted` indica si cambió el último arranque. `function_ok` mide el efecto observado y `decision_ok` exige el diagnóstico, la propuesta y el veredicto esperados. Una propuesta bloqueada puede dejar la función en el estado correcto.
