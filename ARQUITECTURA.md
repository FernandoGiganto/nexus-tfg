# Decisión 001 · Monolito modular con puertos y adaptadores

**Estado** — Adoptada para el prototipo de un servidor.

El experimento exige poder sustituir la estrategia de decisión sin cambiar las operaciones disponibles, la política ni la prueba funcional. Un proceso único conserva el arranque sencillo y permite serializar los cambios sobre la aplicación de prueba.

## Dependencias del código

```mermaid
flowchart TD
    main[__main__ · ensamblaje] --> api
    main --> compose
    main --> storage
    api --> application
    api --> ollama
    ollama --> application
    compose --> application
    application --> domain
    storage --> domain
```

- **domain** define los estados, las órdenes públicas y la condición de arranque. Solo una combinación de las 56 posibles autoriza la recuperación automática.
- **application** coordina las operaciones y define los contratos Runtime y Store. El monitor interno y la API comparten el bloqueo de escritura. Las lecturas obtienen la última instantánea inmutable publicada.
- **compose** traduce operaciones concretas a Compose y comprueba el marcador HTTP. **storage** conserva el formato JSON inicial y valida los permisos al cargar. **ollama** recibe una instantánea y devuelve texto.
- **api** valida la sesión, traduce solicitudes y sirve el panel. **__main__** crea los adaptadores, adquiere el bloqueo del directorio y controla la vida del monitor.

## Fallos y consecuencias

El monitor registra el intento antes del arranque. Si falla la escritura, se cancela la acción. Si el proceso cae entre la escritura y la ejecución, puede perderse un intento autorizado. Se prioriza evitar un segundo arranque inadvertido. El usuario puede rearmar la regla tras inspeccionar el servicio.

La sustitución del archivo JSON es atómica en el mismo sistema de archivos. No existe una transacción conjunta con Docker. Una interrupción durante la instalación o retirada puede requerir reconciliar el estado. El historial conserva cien eventos y no sustituye al registro externo del futuro experimento.

La separación entre módulos facilita las pruebas, pero todos comparten permisos de proceso. Antes de permitir agentes con capacidad de actuación o acceso remoto directo se deberá aislar el ejecutor y validar allí la identidad del proyecto y las operaciones autorizadas.

## Alternativas y evolución

Distribuir cada módulo como servicio añadiría fallos de red, despliegues y autenticación entre componentes al laboratorio. Se aplaza esa complejidad hasta que exista una necesidad de aislamiento o escalado. El segundo servicio del catálogo permitirá identificar qué partes del adaptador Nginx merecen extraerse. El futuro agente propondrá una acción y se evaluará con la misma autorización y comprobación posterior que las reglas.
