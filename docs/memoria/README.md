# Memoria del TFG en LaTeX

El [archivo principal](main.tex) reúne la [portada](portada.tex), el [formato](formato.tex), el [resumen bilingüe](capitulos/resumen.tex), tres índices, siete capítulos y las [referencias](referencias.bib). Es un borrador de trabajo. Consulta los [criterios de UNIR y las tareas de entrega](criterios-unir.md) antes de preparar cada revisión.

## Capítulos editables

1. [Introducción](capitulos/01-introduccion.tex)
2. [Contexto y estado del arte](capitulos/02-contexto.tex)
3. [Objetivos y metodología de trabajo](capitulos/03-objetivos.tex)
4. [Requisitos y trazabilidad](capitulos/04-requisitos.tex)
5. [Arquitectura e implementación](capitulos/05-diseno.tex)
6. [Verificación y protocolo de evaluación](capitulos/06-evaluacion.tex)
7. [Conclusiones y trabajo futuro](capitulos/07-conclusiones.tex)

## Compilación

En Debian o Ubuntu instala las dependencias de [la compilación automática](../../.github/workflows/memoria.yml) y Make. Ejecuta desde la raíz del repositorio

```sh
make -C docs/memoria pdf
```

El resultado es `docs/memoria/main.pdf`. XeLaTeX compone el documento y Biber procesa las citas APA. Si antes se usó BibTeX, aparta los auxiliares anteriores de `main`, en particular `main.bbl`. Las figuras se dibujan en TikZ y las capturas se leen de [la carpeta del manual](../manual/capturas).

GitHub Actions comprueba citas, referencias y desbordamientos. Publica el PDF como artefacto `NEXUS-TFG` y las fuentes con capturas como `NEXUS-LaTeX`. En Overleaf importa este último ZIP y elige `main.tex` con XeLaTeX. La compilación utiliza Calibri y Calibri Light si están instaladas y Carlito como alternativa. La versión local admite el logotipo de la plantilla del aula en `figuras/unir.png`. Ese recurso de UNIR queda fuera de Git y de los artefactos automáticos.

Actualiza la memoria junto al [manual](../manual/README.md), las [decisiones de diseño](../../ARQUITECTURA.md) y el [modelo de amenazas](../../SECURITY.md). La copia Word para el campus se prepara aparte. Los cambios de LaTeX no se sincronizan automáticamente con ella.
