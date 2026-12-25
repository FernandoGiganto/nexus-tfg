# Desarrollo de NEXUS

Prioriza la corrección, la claridad del diseño y las pruebas antes de ampliar funcionalidades. Conserva el arranque con un script y la compatibilidad con el estado existente. Explica las decisiones y sus costes en ARQUITECTURA.md al cambiar límites o dependencias.

- Mantén el dominio puro. Las políticas se prueban sin red, archivos, reloj ni Docker.
- Separa los casos de uso de los adaptadores. Expón operaciones concretas y tipos explícitos. Evita abstracciones sin un caso de uso actual.
- Valida entradas al cruzar fronteras. Toda acción con efectos necesita autorización, verificación y un comportamiento definido ante fallos. El texto generado por IA carece de autoridad de ejecución.
- Añade una prueba de regresión por fallo corregido. Ejecuta ./check.sh y las pruebas de integración afectadas. Conserva la distinción entre simulación, integración y resultados experimentales.
- Conserva el tema Matte Black de NEXUS, OpenMono Nerd, SVG accesibles, fuentes y licencias locales. Usa textos breves, controles directos y etiquetas que aporten información. Evita repetir títulos, estados o instrucciones. Muestra el alcance de las acciones y los avisos que afecten a permisos y datos. Comprueba los cambios de interfaz en móvil y escritorio.
- Usa proyectos de laboratorio aislados. Excluye del repositorio secretos, trazas privadas y estado de ejecución.

## Seguridad como criterio de aceptación

En cada cambio identifica qué datos, permisos y fronteras de confianza modifica. Documenta el riesgo residual en SECURITY.md. Prioriza corregir fallos de autorización o exposición de datos antes de ampliar funcionalidades. Prueba tanto el camino autorizado como la denegación sin efectos. Mantén el acceso local por defecto, las imágenes fijadas por digest y las capacidades mínimas. Nunca delegues al modelo la autorización de operaciones ni pases secretos o comandos generados al ejecutor.

## Documentación del TFG

Mantén la memoria de docs/memoria, la matriz de requisitos y el manual de docs/manual en la misma revisión que los cambios que describen. Actualiza las evidencias del recorrido cuando cambie la interfaz. Usa datos de laboratorio y evita capturar credenciales. Diferencia resultados observados, simulaciones y planes pendientes. Los ensayos de comparación requieren un protocolo y un registro independientes de las pruebas de desarrollo.

La fuente de la memoria de entrega es docs/memoria/main.tex. Actualiza directamente los capítulos de LaTeX y referencias.bib. Mantén en Markdown el manual y la documentación de desarrollo. Revisa el PDF con make -C docs/memoria pdf cuando cambie el contenido.
