# Diseño, desarrollo y evaluación de una plataforma de administración autónoma de servicios contenerizados mediante agentes de inteligencia artificial

**Universidad Internacional de La Rioja · Grado en Ingeniería Informática · Mención en Ingeniería del Software**

Borrador de memoria del TFG individual. Corte de desarrollo 0.3. La redacción académica se mantiene junto con el código para que cada requisito pueda relacionarse con su implementación y con una prueba. La maquetación definitiva queda pendiente de la plantilla del campus.

## Resumen provisional

El mantenimiento de un servicio doméstico plantea dos decisiones distintas. Primero hay que identificar cuándo ha dejado de cumplir su función. Después se debe determinar si existe una actuación autorizada que pueda recuperarlo. Este trabajo investiga qué parte de ambas tareas puede delegarse en agentes de inteligencia artificial y en qué condiciones las reglas explícitas ofrecen una alternativa suficiente.

Se desarrolla NEXUS, un prototipo para Linux que gestiona aplicaciones mediante Docker Compose. La primera implementación separa el panel web del proceso que controla Docker, registra las decisiones y verifica la respuesta de una aplicación de prueba. Se ha construido una referencia basada en reglas que permite observar una caída o autorizar un único arranque. Un diagnóstico opcional mediante un modelo local permite estudiar cómo presentar recomendaciones al administrador.

La evaluación prevista comparará reglas y agentes bajo permisos y condiciones equivalentes. El criterio principal será la recuperación funcional dentro de un plazo, sin intervención humana posterior al alta ni operaciones prohibidas. Los resultados disponibles corresponden a pruebas de software. Aún no se ha medido el efecto de sustituir las reglas por agentes.

**Palabras clave** — administración de sistemas, ingeniería del software, Docker Compose, agentes de inteligencia artificial, recuperación de servicios.

## Capítulos

1. [Problema, antecedentes y objetivos](01-contexto.md)
2. [Requisitos y trazabilidad](02-requisitos.md)
3. [Arquitectura e implementación](03-diseno.md)
4. [Verificación y protocolo de evaluación](04-evaluacion.md)

## Anexos técnicos

- [Manual de instalación, operación y recuperación](../manual/README.md)
- [Registro de decisiones de arquitectura](../../ARQUITECTURA.md)
- [Modelo de amenazas y riesgos pendientes](../../SECURITY.md)
- [Código de las pruebas](../../tests)

Para la entrega final se incorporarán los resultados por escenario, la discusión de errores y las conclusiones. El autor deberá revisar la memoria, documentar las herramientas de asistencia empleadas y adaptar las referencias a las instrucciones del centro.
