# 3. Arquitectura e implementación

[Índice](README.md) · [Verificación y evaluación](04-evaluacion.md)

## 3.1. Separación de responsabilidades

El diseño parte de una restricción experimental. Si las reglas y los agentes usasen ejecutores distintos, una mejora en el tiempo de recuperación podría deberse al mecanismo de despliegue. Por ello, la política se expresa en el dominio y el control de Docker se concentra en un adaptador. La aplicación solicita operaciones concretas y recibe observaciones. En las pruebas de fallo puede sustituirse el adaptador por un doble sin levantar un contenedor.

La primera versión empleaba un proceso único. La segunda introdujo una separación de permisos en el componente que interpreta HTTP. El panel se entrega como un contenedor desechable y el ejecutor permanece en el anfitrión. Las [decisiones de arquitectura](../../ARQUITECTURA.md) documentan el coste de esta elección.

```mermaid
flowchart LR
  U[Administrador] -->|HTTP local| P
  subgraph Contenedor del panel
    P[Interfaz y servidor HTTP]
  end
  subgraph Anfitrión Linux
    G[Sesión y órdenes admitidas] --> A[Casos de uso]
    M[Monitor] --> A
    A --> E[Estado e historial]
    A --> C[Adaptador Compose]
    G -->|Diagnóstico opcional| O[Ollama local]
  end
  P <-->|Canal estándar privado| G
  C --> D[Motor Docker]
  D --> W[Contenedor Nginx]
  C -->|Comprobación HTTP| W
```

**Figura 1.** Distribución de los componentes desplegados en la versión 0.3. Elaboración propia. El monitor y las órdenes del administrador utilizan la misma lógica de aplicación.

## 3.2. Estado y política de recuperación

Una observación contiene el estado funcional y, cuando existe, el puerto local. La autorización se representa mediante dos valores separados. El primero indica si se habilitó el modo automático y el segundo si ya se consumió su intento. Así se distingue una aplicación que nunca tuvo permiso de otra que ya agotó el concedido.

El dominio autoriza la recuperación cuando la aplicación está instalada, se eligió el modo automático, queda un intento disponible y el contenedor está detenido. Para los siete estados y las tres variables booleanas existen 56 combinaciones. La [prueba del dominio](../../tests/test_contracts.py) comprueba que únicamente una satisface la regla. Algunas combinaciones son inalcanzables durante el uso normal, pero su comprobación protege frente a decisiones permisivas con estados inconsistentes.

```mermaid
sequenceDiagram
    actor U as Administrador
    participant M as Monitor
    participant A as Aplicación
    participant E as Estado local
    participant D as Compose
    U->>A: Conceder un arranque
    A->>E: Guardar política
    M->>A: Comprobar servicio
    A->>D: Obtener observación
    D-->>A: Detenido
    A->>E: Registrar intento consumido
    alt Escritura confirmada
        A->>D: Arrancar el servicio
        A->>D: Comprobar respuesta HTTP y marcador
        D-->>A: Estado observado
        A->>E: Registrar cambio de estado si lo hay
    else Error de persistencia
        A-->>M: Interrumpir sin arrancar
    end
```

**Figura 2.** Secuencia de recuperación tras una parada autorizada. Elaboración propia.

Una interrupción entre el registro y el arranque puede consumir el permiso aunque Docker nunca reciba la orden. El diseño acepta este coste para reducir la posibilidad de repetir una operación al reiniciar el programa. No existe una transacción distribuida entre el archivo local y Docker. Tampoco se garantiza persistencia ante todos los fallos físicos del almacenamiento.

## 3.3. Alta guiada y principio de mínimo privilegio

El instalador separa la comprobación de requisitos, la preparación de paquetes y el arranque. En el navegador se han definido dos órdenes de alta sin argumentos libres. Una instala en observación y la otra solicita un arranque futuro condicionado a una primera verificación correcta. Frente a instalar y conceder el permiso en dos solicitudes HTTP independientes, la orden única permite al ejecutor controlar el orden de las operaciones incluso si el navegador se cierra durante el despliegue.

![Elección de política en la interfaz NEXUS](../manual/capturas/asistente.png)

**Figura 3.** Política inicial de observación seleccionada por defecto. Captura propia del recorrido de integración en Chromium.

El proceso del anfitrión conserva la capacidad de controlar Docker. El panel carece de acceso directo a su socket y al archivo de estado, pero conoce la credencial que transmite. Una vulneración del panel durante una sesión válida podría permitir el uso de las acciones disponibles. El [modelo de amenazas](../../SECURITY.md) recoge esta limitación y los controles pendientes.
