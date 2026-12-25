# 1. Problema, antecedentes y objetivos

[Índice de la memoria](README.md) · [Requisitos](02-requisitos.md)

## 1.1. Motivación

Una persona instala una aplicación en su servidor y delega el mantenimiento. Una noche la aplicación deja de responder. Si el contenedor está detenido y el administrador permite arrancarlo, puede bastar una regla. Si el contenedor sigue activo y devuelve una página incorrecta, repetir el arranque puede ocultar el síntoma sin corregir la causa. Por último, ante una incidencia que requiere cambios de datos, la respuesta adecuada puede ser pedir intervención.

Estos casos exigen distinguir el estado del proceso, el resultado que obtiene el usuario y la autoridad para modificar el sistema. La propuesta se dirige a personas con conocimientos básicos de Linux que desean administrar servicios desde el navegador y conservar el control sobre las intervenciones automáticas.

## 1.2. Antecedentes y delimitación

La revisión dirigida de la propuesta inicial identificó precedentes tanto en herramientas para servidores domésticos como en investigación sobre operación de sistemas. La selección siguiente explica qué decisión de diseño se deriva de cada trabajo. Las funciones de los productos se han contrastado con su documentación publicada, sin realizar una comparación experimental entre productos.

[Runtipi](https://github.com/runtipi/runtipi) permite instalar aplicaciones desde una interfaz web. Ese recorrido motiva medir el esfuerzo desde una máquina limpia hasta una primera respuesta funcional. En el ámbito académico, Pérez Calvo (2021) estudia la [gestión de contenedores Docker desde una plataforma web](https://uvadoc.uva.es/handle/10324/53515). En NEXUS la gestión incluye también la elección explícita de qué hacer tras una caída.

Robles y Fernández (2025) presentan un [agente conversacional para operar Docker](https://sedici.unlp.edu.ar/handle/10915/191417). El proyecto [homelab-ai](https://github.com/JeremiahM37/homelab-ai) documenta un panel con chat, monitorización y reparación escalonada. Ambos antecedentes indican que la interfaz conversacional y la recuperación automatizada ya tienen precedentes. La contribución que se evaluará es la diferencia observada al cambiar el mecanismo de decisión y mantener constantes la autorización, las herramientas y la comprobación final.

Chen et al. (2025) describen en [AIOpsLab](https://www.microsoft.com/en-us/research/publication/aiopslab-a-holistic-framework-for-evaluating-ai-agents-for-enabling-autonomous-cloud/) un entorno que coordina despliegue, inyección de fallos, carga y observación. En el laboratorio previsto, un controlador externo conservará la causa introducida y puntuará el resultado. La investigación de Baron (2026) sobre [diagnóstico con observabilidad limitada](https://reposit.haw-hamburg.de/handle/20.500.12738/20401) distingue la identificación de una causa del respaldo que aportan las evidencias. NEXUS recogerá también si se propuso una acción apropiada y si esta restableció el servicio.

## 1.3. Pregunta de investigación

Con las mismas señales, herramientas y permisos, ¿en qué incidencias de Docker Compose mejora la recuperación autónoma al sustituir las reglas de decisión por agentes de IA y qué coste tiene en tiempo y acciones inadecuadas?

El objetivo general es desarrollar una plataforma instalable de administración de servicios y evaluar experimentalmente las consecuencias de delegar decisiones de mantenimiento. Se han definido cuatro objetivos específicos.

1. **OE1.** Guiar desde la instalación en Linux hasta la primera prueba funcional sin exigir edición manual de archivos.
2. **OE2.** Delimitar las acciones que pueden realizarse por aplicación y comprobar que la falta de autorización impide cambios.
3. **OE3.** Incorporar coordinación, despliegue y diagnóstico mediante agentes, de forma que el usuario pueda supervisarlos desde el panel.
4. **OE4.** Comparar reglas y agentes mediante incidencias reproducibles y publicar tanto recuperaciones como fallos, bloqueos y abstenciones.

## 1.4. Procedencia y alcance

El homelab previo aporta experiencias de administración, la referencia visual, los archivos de OpenMono Nerd y los símbolos SVG. Las [licencias](../../web/fonts/README.txt) acompañan a los recursos. El nuevo repositorio contiene el ejecutor, el canal de comunicación, las políticas, la interfaz de laboratorio y las pruebas. Esta separación permite reproducir las operaciones sin disponer del NAS, cuentas o aplicaciones domésticas.

La versión 0.3 administra un proyecto de Nginx en una máquina Linux. La ampliación del catálogo, el chat, la coordinación de perfiles y la reversión de actualizaciones siguen previstos. La generalización a otros tipos de servicio requerirá comprobar sus dependencias y sus propias condiciones de éxito.
