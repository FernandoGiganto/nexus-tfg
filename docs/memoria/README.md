# Memoria del TFG en LaTeX

El [archivo principal](main.tex) reúne la [portada](portada.tex), el [formato provisional](formato.tex), el resumen, cuatro capítulos, dos diagramas TikZ y las [referencias BibTeX](referencias.bib). La versión compilada es un borrador de trabajo. Falta incorporar la plantilla oficial de UNIR, los resultados del estudio comparativo y la discusión final.

## Capítulos editables

1. [Problema, antecedentes y objetivos](capitulos/01-contexto.tex)
2. [Requisitos y trazabilidad](capitulos/02-requisitos.tex)
3. [Arquitectura e implementación](capitulos/03-diseno.tex)
4. [Verificación y protocolo de evaluación](capitulos/04-evaluacion.tex)

## Compilación

Con TeX Live, pdfLaTeX, BibTeX y Make, ejecuta desde la raíz del repositorio:

```sh
make -C docs/memoria pdf
```

El resultado local es `docs/memoria/main.pdf`. En Debian o Ubuntu se necesitan los paquetes `texlive-latex-base`, `texlive-latex-recommended`, `texlive-lang-spanish`, `texlive-pictures`, `lmodern` y `make`. Las figuras se dibujan en LaTeX y las capturas se leen de [la carpeta del manual](../manual/capturas). Conserva ambas carpetas al mover las fuentes.

La memoria se mantiene directamente en LaTeX. Los documentos técnicos complementarios se consultan en [el manual](../manual/README.md), [las decisiones de diseño](../../ARQUITECTURA.md) y [el modelo de amenazas](../../SECURITY.md). Antes de la entrega se revisarán autoría, tutor, convocatoria, normas de citación y declaración de herramientas de asistencia según los requisitos del centro.

[El flujo de GitHub Actions](../../.github/workflows/memoria.yml) compila la memoria al cambiar las fuentes o las capturas y publica el PDF como artefacto `NEXUS-TFG`. El artefacto `NEXUS-LaTeX` contiene las fuentes y las capturas en un ZIP independiente que se puede importar en Overleaf. Elige `main.tex` y pdfLaTeX. La compilación comprueba que las citas se resuelvan y que las cajas de texto no desborden los márgenes.
