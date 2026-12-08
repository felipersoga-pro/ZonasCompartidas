# Documento Técnico de Arquitectura de Software — ZonasCompartidas

**Institución:** Politécnico Internacional I.E.S.  
**Asignatura:** Fundamentos de Arquitectura de Software (código 1419) — Ciclo VIII  
**Docente:** Edgar Humberto Angel Millán  
**Evaluación:** Parcial Final — Tercer Corte (50 %)  
**Estudiante / Autor:** Andrés Felipe Rivera Sogamoso (modalidad individual)  
**Fecha de entrega:** 7 de diciembre de 2026  

---

## 1. Resumen Ejecutivo

**ZonasCompartidas** es un sistema distribuido de microservicios orientado a conjuntos residenciales que separa dos dominios centrales: la gestión de zonas comunes con reservas por franja única, pagos simulados y cancelación con reembolso (`reservas-service`), y el control vehicular de parqueadero de visitantes con cupos y cobro por hora (`parqueadero-service`). Ambos dominios se integran en un servicio compuesto orientado al puesto de vigilancia (`bff-porteria`) que expone un panel unificado bajo `/v1/panel`.

Respecto al Parcial 2, la arquitectura evolucionó hacia un despliegue productivo en la nube usando **Render** (servicios web con HTTPS gestionado) y **Neon** (PostgreSQL 17 gestionado con bases y roles aislados por servicio core), migrando la persistencia a **SQLAlchemy 2 async + asyncpg** y la autenticación a **JWT RS256** (solo clave pública o JWKS en los microservicios, sin secretos simétricos compartidos).

| Campo | Detalle del Proyecto |
| :--- | :--- |
| **Dominio** | Gestión de reservas de zonas comunes y control de parqueadero de visitantes en portería |
| **Autor (Modalidad Individual)** | Andrés Felipe Rivera Sogamoso |
| **URL pública del BFF (`/v1/panel`)** | `https://bff-porteria.onrender.com` |
| **URL pública de `reservas-service`** | `https://reservas-service-qak0.onrender.com` |
| **URL pública de `parqueadero-service`** | `https://parqueadero-service.onrender.com` |
| **Repositorio en GitHub** | `https://github.com/felipersoga-pro/ZonasCompartidas` |
| **Etiqueta de entrega** | `entrega-final` |
| **Proveedores en la nube** | Render (servicios web HTTPS) · Neon (bases PostgreSQL gestionadas) |
| **Fecha de entrega** | 7 de diciembre de 2026 |

---

## 2. Arquitectura Final

### 2.1 Vista de contenedores (C4 Nivel 2)

El diagrama de contenedores actualizado se encuentra en `docs/c4-nivel2.mmd` (exportación PNG: `npx @mermaid-js/mermaid-cli -i docs/c4-nivel2.mmd -o docs/img/c4-nivel2.png`). La secuencia ante fallas está documentada en `docs/secuencia-falla.mmd`.

El sistema prescinde de Traefik en producción porque Render termina TLS/HTTPS automáticamente en cada servicio web. `bff-porteria` actúa como el único punto de entrada documentado para el personal de vigilancia, mientras cada servicio core mantiene su propia base de datos PostgreSQL en Neon sin compartir tablas ni credenciales.

```mermaid
flowchart LR
    C[Cliente Portería<br/>HTTPS + Bearer JWT] -->|/v1/panel| BFF[bff-porteria<br/>Compuesto · FastAPI<br/>Valida JWT · Agrega · Degrada]
    BFF -->|httpx + Breaker| RES[reservas-service<br/>Core · Fuente Crítica<br/>FastAPI + SQLAlchemy]
    BFF -->|httpx + Breaker| PAR[parqueadero-service<br/>Core · Fuente Opcional<br/>FastAPI + SQLAlchemy]
    RES -->|asyncpg + TLS| DBR[(Neon: ZC-reservas<br/>PostgreSQL)]
    PAR -->|asyncpg + TLS| DBP[(Neon: ZC-parqueadero<br/>PostgreSQL)]
```

### 2.2 Clasificación de servicios (Core vs Compuesto)

| Servicio | Tipo | Rol arquitectónico | Criticidad en BFF | Base de datos propia | Salud |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `reservas-service` | Core | Gestiona zonas comunes, reservas por franja única, expiración de bloqueos, pagos simulados y cancelaciones. | Crítica (su caída produce `503` en el panel) | Sí (`ZC-reservas` / `zonas_reservas`, rol `reservas_user`) | `/health/ready`, `/health/live` |
| `parqueadero-service` | Core | Gestiona visitantes, ingresos, salidas, cálculo de horas/cobro, control de cupos y configuración de parqueadero. | Opcional (su caída degrada el panel con `200`) | Sí (`ZC-parqueadero` / `zonas_parqueadero`, rol `parqueadero_user`) | `/health/ready`, `/health/live` |
| `bff-porteria` | Compuesto (BFF) | Agrega en paralelo las reservas confirmadas de hoy (fuente crítica) y ocupación del parqueadero (fuente opcional). Orquesta timeouts, retry, circuit breaker y degradación grácil. | Punto de entrada único | No (sin estado persistente) | `/health/live`, `/health/breakers` |

### 2.3 Rutas públicas `/v1` y estado de compatibilidad

| Servicio | Ruta pública | Método | Propósito |
| :--- | :--- | :--- | :--- |
| `bff-porteria` | `/v1/panel` | GET | Panel unificado de portería (único punto de entrada documentado). |
| `bff-porteria` | `/v0/panel` | GET | Versión obsoleta con cabeceras `Deprecation: true`, `Sunset` y `Link`. |
| `bff-porteria` | `/health/live`, `/health/breakers` | GET | Sonda de vida y estado de circuit breakers sin datos sensibles. |
| `reservas-service` | `/v1/zonas` | GET, POST | Consulta y creación de zonas comunes. |
| `reservas-service` | `/v1/zonas/{zid}` | PATCH, DELETE | Actualización parcial y eliminación controlada de zonas. |
| `reservas-service` | `/v1/zonas/{zid}/disponibilidad` | GET | Consulta de franjas libres/ocupadas/pasadas en zona horaria `America/Bogota`. |
| `reservas-service` | `/v1/reservas` | POST | Creación de reserva de franja única usando `sub` y `apto` del JWT. |
| `reservas-service` | `/v1/reservas/mias`, `/v1/reservas/hoy` | GET | Listado propio del residente y confirmadas del día para el BFF. |
| `reservas-service` | `/v1/reservas/{rid}/pagar`, `/cancelar` | POST | Pago atómico condicionado y cancelación con evaluación de reembolso. |
| `parqueadero-service` | `/v1/parqueadero/consulta` | POST | Consulta de visitante y estado por placa en el cuerpo (sin PII en URL). |
| `parqueadero-service` | `/v1/parqueadero/entrada`, `/salida` | POST | Registro de ingreso con control de cupo y liquidación al salir. |
| `parqueadero-service` | `/v1/parqueadero/activos` | GET | Ocupación actual consumida por el BFF. |
| Servicios core | `/health/ready`, `/health/live` | GET | Readiness sobre su propia base (`SELECT 1`) y liveness del proceso. |

### 2.4 Registros de Decisiones de Arquitectura (ADR)

**ADR-01: Cambio de Traefik local a despliegue gestionado en Render (HTTPS por servicio)**
- **Contexto:** El despliegue del Parcial 2 dependía de Traefik v3.6 y Docker Compose en una sola máquina local, lo cual no provee URL pública HTTPS ni operación gestionada en la nube.
- **Decisión:** Desplegar los tres microservicios como Web Services independientes en Render (`render.yaml`, plan free, región virginia), delegando la terminación TLS/HTTPS al balanceador perimetral de Render y manteniendo `docker-compose.yml` únicamente como Plan B local sin Traefik.
- **Alternativas descartadas:** Contratar una máquina virtual con Traefik autogestionado y certificados Let's Encrypt (mayor carga operativa y riesgo de expiración en ambiente académico).
- **Consecuencias:** HTTPS automático y despliegue continuo desde GitHub; como contrapartida, en el plan gratuito los servicios entran en suspensión tras inactividad y requieren calentamiento (`tools/calentar.py`) y timeouts amplios en el BFF.

**ADR-02: Migración de SQLite por archivo a PostgreSQL gestionado en Neon (SQLAlchemy 2 async + asyncpg)**
- **Contexto:** Los contenedores en Render tienen sistema de archivos efímero; almacenar bases SQLite en disco provoca pérdida total de datos ante cada reinicio o redespliegue.
- **Decisión:** Adoptar PostgreSQL 17 en Neon con dos bases y dos roles completamente aislados (`ZC-reservas`/`reservas_user` y `ZC-parqueadero`/`parqueadero_user`), accedidos mediante SQLAlchemy 2 async + `asyncpg` (conservando `aiosqlite` solo para pruebas unitarias locales rápidas).
- **Alternativas descartadas:** Montar discos persistentes con SQLite en Render (no disponible en plan free e impide escalamiento horizontal) o compartir una sola base entre ambos core (viola aislamiento de datos).
- **Consecuencias:** Persistencia real que sobrevive reinicios, cumplimiento estricto de restricciones `UNIQUE`, `CHECK` e índices parciales en motor relacional y pool configurado para conexiones cortas en la nube (`pool_pre_ping=True`, `pool_recycle=240`, `pool_size=3`, `max_overflow=2`).

**ADR-03: Migración de JWT simétrico HS256 a asimétrico RS256**
- **Contexto:** Con HS256 cualquier servicio que validaba tokens poseía el secreto capaz de firmar tokens arbitrarios.
- **Decisión:** Fijar `RS256` en `nucleo/seguridad.py`, manteniendo la clave privada exclusivamente fuera de los servicios (herramienta offline `tools/emitir_token.py`) y entregando a los servicios únicamente la clave pública (`ZC_JWT_PUBLIC_KEY`) o un endpoint JWKS (`ZC_JWKS_URL`).
- **Consecuencias:** Un compromiso en lectura de un microservicio no permite forjar tokens; mitiga ataques de confusión de algoritmo (`alg: none` o `HS256` firmado con la clave pública).

---

## 3. Diagrama de despliegue y configuración por servicio

El diagrama de despliegue completo (GitHub + GitHub Actions + Render + Neon) se encuentra en `docs/despliegue.mmd` (exportación PNG: `npx @mermaid-js/mermaid-cli -i docs/despliegue.mmd -o docs/img/despliegue.png`). Todos los servicios se ejecutan sobre Render con HTTPS automático y se conectan por TLS a dos proyectos PostgreSQL separados en Neon. Ningún secreto, contraseña ni clave privada se almacena en el repositorio Git.

```mermaid
flowchart TB
    subgraph Render["Render Web Services (HTTPS · Python 3.13 · Uvicorn)"]
        BFF["bff-porteria.onrender.com<br/>Health Check: /health/live<br/>Timeouts: 15 s conexión / 60 s lectura"]
        RES["reservas-service-qak0.onrender.com<br/>Health Check: /health/ready"]
        PAR["parqueadero-service.onrender.com<br/>Health Check: /health/ready"]
        BFF -->|HTTPS + traceparent| RES
        BFF -->|HTTPS + traceparent| PAR
    end

    subgraph Neon["Neon PostgreSQL Gestionado (TLS)"]
        DBR[("Proyecto: ZC-reservas<br/>Tablas: zonas, reservas, pagos")]
        DBP[("Proyecto: ZC-parqueadero<br/>Tablas: visitantes, ingresos_parqueadero, pagos_parqueadero, config")]
    end

    RES -->|asyncpg ssl=True| DBR
    PAR -->|asyncpg ssl=True| DBP
```

### 3.1 Matriz de variables de entorno (sin valores reales)

| Variable | `reservas-service` | `parqueadero-service` | `bff-porteria` | Origen en Render |
| :--- | :---: | :---: | :---: | :--- |
| `PYTHON_VERSION` | Sí | Sí | Sí | Valor en `render.yaml` (`3.13`) + `.python-version` |
| `ZC_DATABASE_URL` | Obligatoria | Obligatoria | No aplica | `sync: false` (cadena secreta propia de cada base Neon) |
| `ZC_JWT_PUBLIC_KEY` | Obligatoria* | Obligatoria* | Obligatoria* | `sync: false` (PEM en una línea con `\n`) |
| `ZC_JWKS_URL` | Opcional* | Opcional* | Opcional* | `sync: false` (alternativa a `ZC_JWT_PUBLIC_KEY`) |
| `ZC_JWT_ISSUER` | Obligatoria | Obligatoria | Obligatoria | Configuración no sensible |
| `ZC_JWT_AUDIENCE` | Obligatoria | Obligatoria | Obligatoria | Configuración no sensible |
| `ZC_OTLP_ENDPOINT` | Opcional | Opcional | Opcional | `sync: false` (vacío = sin exportación OTLP) |
| `ZC_HOLD_MINUTES` | Obligatoria | No aplica | No aplica | Parámetro de negocio (`15`) |
| `ZC_CAPACIDAD_PARQUEADERO` | No aplica | Obligatoria | No aplica | Parámetro de negocio (`20`) |
| `ZC_TARIFA_HORA_PARQUEADERO` | No aplica | Obligatoria | No aplica | Parámetro de negocio (`5000`) |
| `ZC_RESERVAS_URL` | No aplica | No aplica | Obligatoria | `sync: false` (`https://reservas-service-qak0.onrender.com`) |
| `ZC_PARQUEADERO_URL` | No aplica | No aplica | Obligatoria | `sync: false` (`https://parqueadero-service.onrender.com`) |
| `ZC_TIMEOUT_CONEXION_MS` | No aplica | No aplica | Obligatoria | `15000` |
| `ZC_TIMEOUT_LECTURA_MS` | No aplica | No aplica | Obligatoria | `60000` |
| `ZC_REINTENTOS_MAX` | No aplica | No aplica | Obligatoria | `2` |
| `ZC_BACKOFF_TECHO` | No aplica | No aplica | Obligatoria | `0.1` |
| `ZC_GATHER_TIMEOUT` | No aplica | No aplica | Obligatoria | `155.0` |
| `ZC_BREAKER_UMBRAL` | No aplica | No aplica | Obligatoria | `0.5` |
| `ZC_BREAKER_VENTANA` | No aplica | No aplica | Obligatoria | `10` |
| `ZC_BREAKER_MUESTRA_MINIMA` | No aplica | No aplica | Obligatoria | `4` |
| `ZC_BREAKER_REPOSO` | No aplica | No aplica | Obligatoria | `30.0` |

*Al menos una de `ZC_JWT_PUBLIC_KEY` o `ZC_JWKS_URL` debe configurarse; si faltan ambas, el servicio rechaza toda petición protegida con HTTP 401.

---

## 4. Modelo de datos

No existen claves foráneas ni lecturas cruzadas entre bases de datos de distintos servicios. Cada servicio núcleo administra su esquema de forma reproducible al arrancar mediante SQLAlchemy 2 asíncrono (`Base.metadata.create_all`) con siembra idempotente cuando aplica. Todas las columnas temporales utilizan `DateTime(timezone=True)` operando en zona horaria `America/Bogota`.

### 4.1 Servicio `reservas-service` (`docs/er-reservas.mmd`, base `ZC-reservas`)
- **`zonas`:** clave primaria `id`, restricción `UNIQUE(nombre)` para impedir zonas duplicadas (capturada como `IntegrityError` -> HTTP 409). Soporta ciclo CRUD completo incluyendo `PATCH` y `DELETE` (rechaza eliminación con 409 si posee reservas asociadas).
- **`reservas`:** clave primaria `id`, `FK(zona_id -> zonas.id ON DELETE RESTRICT)`.
  - Restricción `UNIQUE(slot_key)` con formato `<zona_id>|<fecha>|<franja>`: impone exclusividad transaccional bajo concurrencia real (dos peticiones simultáneas sobre la misma franja producen exactamente un `201` y un `409`). Al cancelar o expirar, `slot_key` recibe un sufijo único para liberar el horario sin perder trazabilidad histórica.
  - Restricción `CHECK (estado IN ('pendiente_pago', 'confirmada', 'cancelada', 'expirada'))`: protege integridad de máquina de estados a nivel de motor.
  - Índices compuestos `(residente_id, fecha)` y `(zona_id, fecha)`: optimizan las consultas frecuentes `/v1/reservas/mias`, `/v1/reservas/hoy` y `/v1/zonas/{zid}/disponibilidad`.
- **`pagos`:** clave primaria `id`, `FK(reserva_id -> reservas.id ON DELETE CASCADE)` con índice `ix_pagos_reserva_id` para consultas de pago y actualización de reembolsos.

### 4.2 Servicio `parqueadero-service` (`docs/er-parqueadero.mmd`, base `ZC-parqueadero`)
- **`visitantes`:** clave primaria `id` y restricción `UNIQUE(placa)` tras normalización en mayúsculas sin guiones ni espacios.
- **`ingresos_parqueadero`:** clave primaria `id`, `FK(visitante_id -> visitantes.id ON DELETE RESTRICT)`.
  - Índice único parcial `uq_ingresos_placa_abierto` sobre `(placa) WHERE salida IS NULL` (declarado con `postgresql_where` y `sqlite_where`): garantiza en base de datos que un vehículo no pueda tener dos ingresos simultáneos abiertos (HTTP 409) y, al mismo tiempo, permite múltiples ingresos históricos una vez registrada la salida.
- **`pagos_parqueadero`:** clave primaria `id`, índice sobre `ingreso_id` para auditoría de recaudo.
- **`config`:** tabla clave-valor (`clave PK`, `valor`, `actualizado_en`) sembrada de forma idempotente en el `lifespan` únicamente si se encuentra vacía.

### 4.3 Normalización de conexiones, pool PostgreSQL y sondas (`nucleo/db.py`)
`normalizar_url()` convierte `postgresql://` en `postgresql+asyncpg://`, traduce `sslmode=require` en `connect_args["ssl"] = True`, descarta `channel_binding` (parámetro de `libpq` que `asyncpg` rechaza) y fija timeout de conexión en 30 s. El pool en PostgreSQL usa `pool_pre_ping=True`, `pool_recycle=240`, `pool_size=3` y `max_overflow=2` para tolerar suspensiones del plan gratuito de Neon. `/health/ready` en cada servicio core ejecuta `SELECT 1` exclusivamente sobre su propia base (`db.sonda`), devolviendo `503` si su base no responde, mientras `/health/live` responde `200` mientras el proceso esté activo.

---

## 5. Resiliencia y experimento de caos

### 5.1 Parámetros reales configurados en el BFF (`bff-porteria`)
Todos los parámetros se cargan obligatoriamente desde variables `ZC_` y viven únicamente en la capa del BFF (los servicios core no reintentan), aislando cada dependencia con su propio cliente `httpx.AsyncClient` (patrón mamparo) y su propio circuit breaker:

- **Timeout de conexión por intento (`ZC_TIMEOUT_CONEXION_MS`):** 15.000 ms (15 s).
- **Timeout de lectura por intento (`ZC_TIMEOUT_LECTURA_MS`):** 60.000 ms (60 s), dimensionado para absorber arranques en frío de servicios dormidos en Render Free (~30 a 50 s).
- **Reintentos máximos (`ZC_REINTENTOS_MAX`):** 2 intentos totales (1 intento inicial + 1 reintento).
- **Backoff con full jitter (`ZC_BACKOFF_TECHO`):** espera aleatoria uniforme entre 0 y 0,1 s (máximo 100 ms entre intento 1 y 2). Solo se reintentan errores transitorios: fallos de conexión, timeouts y respuestas HTTP 502, 503 o 504. Un error 4xx o 500 jamás se reintenta.
- **Circuit Breaker por dependencia:** umbral de fallo `0.5` (50 %), ventana móvil de `10` llamadas, muestra mínima de `4` llamadas y reposo de `30 s` antes de pasar a `HALF_OPEN`. Composición estricta `breaker(retry(llamada))`. Los errores 4xx nunca cuentan como fallos del breaker.
- **Timeout global del `asyncio.gather` (`ZC_GATHER_TIMEOUT`):** `155,0 s`.

### 5.2 Presupuesto de tiempo en cascada (cálculo con números reales)
Como el BFF consulta `reservas-service` y `parqueadero-service` en paralelo con `asyncio.gather`, el tiempo consumido por los servicios hijos equivale al máximo entre ambas dependencias:

- Peor caso en un intento (conexión lenta + lectura completa): `15 s + 60 s = 75 s`.
- Peor caso en 2 intentos con 1 espera máxima de backoff (`0,1 s`): `(2 x 75 s) + 0,1 s = 150,1 s`.
- Peor caso en lectura en frío (conexión rápida + 2 timeouts de lectura): `(2 x 60 s) + 0,1 s = 120,1 s`.
- Comparación con el presupuesto global del padre (`ZC_GATHER_TIMEOUT = 155,0 s`): `150,1 s <= 155,0 s` (margen de seguridad de `4,9 s`).
- En consecuencia, el peor caso de los hijos nunca supera el timeout global del BFF, y si se excede, el BFF cancela las tareas y devuelve `504 Gateway Timeout`.

### 5.3 Política de degradación y propagación de errores
- **Fuente crítica (`reservas-service`):** si falla por red, timeout, 5xx o circuito abierto, `/v1/panel` responde `503 Service Unavailable`.
- **Fuente opcional (`parqueadero-service`):** si falla por red, timeout, 5xx o circuito abierto, `con_fallback` retorna `null` (sin inventar datos) y `/v1/panel` responde `200 OK` con cabecera `X-Degradado: parqueadero`, `degradado: true` y `parqueadero: null`.
- **Errores 4xx de cualquier core:** se propagan tal cual al cliente (por ejemplo `401` o `403`); nunca se convierten en `503` ni se ocultan como respuesta degradada.

### 5.4 Experimento de caos
- **Hipótesis:** Al suspender `parqueadero-service` en Render (o detenerlo con `docker compose stop parqueadero-service` en el Plan B), `bff-porteria` responderá HTTP 200 con `X-Degradado: parqueadero`, `degradado: true` y `parqueadero: null`, manteniendo disponibles las reservas del día. Al suspender `reservas-service`, el BFF responderá HTTP 503.
- **Procedimiento:**
  1. Calentar los tres servicios con `python tools/calentar.py` y registrar una consulta exitosa a `/v1/panel` (estado *antes*).
  2. Suspender `parqueadero-service` desde Render (o `docker compose stop parqueadero-service`), consultar `/v1/panel` y verificar cabeceras, cuerpo y `/health/breakers` (estado *durante*).
  3. Reanudar `parqueadero-service`, esperar a `/health/ready` en 200 y repetir la consulta a `/v1/panel` (estado *después*).
  4. Repetir brevemente suspendiendo `reservas-service` para confirmar la respuesta 503.

| Fase del experimento | Servicio intervenido | Código HTTP esperado | Código HTTP observado | Cabecera / Cuerpo observado | Fecha y hora |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Antes (operación normal) | Ninguno | 200 (`degradado=false`) | 200 en 6 de 6 llamadas | `"degradado":false`; latencia 0,30 a 0,52 s | 5/12/2026, 09:22:26 a 09:22:30 (`12_caos_antes.png`) |
| Durante (caída opcional) | `parqueadero-service` | 200 (`X-Degradado: parqueadero`, `parqueadero=null`) | 200 en 6 de 6 llamadas | `x-degradado: parqueadero` y `"degradado":true`; latencia 0,31 a 0,42 s; `/health/breakers`: `parqueadero_service: OPEN`, `reservas_service: CLOSED` | Suspendido a las 14:26; llamadas el 5/12/2026 14:32:52 a 14:32:54; breaker a las 14:33:42 (`13_`, `14_` y `15_`) |
| Después (recuperación) | `parqueadero-service` | 200 (`degradado=false`) | 200 en 6 de 6 llamadas | `"degradado":false`; latencia 0,31 a 0,58 s; ambos breakers en `CLOSED` | 5/12/2026, 14:41:15 a 14:41:17 (`16_caos_reanudado.png`) |
| Caída crítica | `reservas-service` | 503 Service Unavailable | 503 en 6 de 6 llamadas | Sin datos de reservas ni datos inventados; respuesta inmediata (0,30 a 0,59 s) | Suspendido a las 14:51; llamadas el 5/12/2026 14:52:11 a 14:52:14 (`17a_` y `17_`) |
| Restablecimiento total | `reservas-service` | 200 (`degradado=false`) | 200 en 6 de 6 llamadas | `"degradado":false`; latencia 0,30 a 0,51 s tras `calentar.py` | 5/12/2026, 14:53:53 a 14:53:56 (`17b_caos_restablecido.png`) |

**Resultados del experimento (5 de diciembre de 2026):**
- **Hipótesis confirmada:** con `parqueadero-service` (fuente opcional) caído, el BFF siguió respondiendo 200 con degradación declarada en la cabecera `X-Degradado` y en el campo `degradado`, sin inventar datos. Con `reservas-service` (fuente crítica) caído respondió 503.
- **Breaker:** tras las fallas repetidas, `/health/breakers` mostró el breaker de `parqueadero_service` en `OPEN`, mientras el de reservas seguía en `CLOSED`. Tras la recuperación ambos quedaron en `CLOSED`.
- **Latencias:** durante las fallas, las respuestas del BFF tardaron entre 0,30 y 0,59 s, es decir, que fallar rápido evita bloquear al cliente.
- **Recuperación:** una vez reanudado `reservas-service`, el panel volvió a responder con normalidad a las 14:53:53, menos de dos minutos después de la última respuesta 503 (14:52:14).
- **Radio de impacto:** una falla en `parqueadero-service` solo afecta el campo de parqueadero del panel. Una falla en `reservas-service` deja sin panel a la portería, y esa es la dependencia crítica declarada.

---

## 6. Seguridad

### 6.1 Emisión y verificación RS256
- **Emisión offline:** `python tools/emitir_token.py claves` genera un par RSA de 2048 bits en `.claves/` (ignorado en `.gitignore`) e imprime `ZC_JWT_PUBLIC_KEY` en una línea. Los tokens se emiten con `python tools/emitir_token.py token --sub ... --scope ... --apto ... --minutos ...` o `--hasta YYYY-MM-DD`.
- **Verificación estricta (`nucleo/seguridad.py`):** algoritmo fijado exclusivamente a `RS256` por configuración (ignora y rechaza `alg: none`, `HS256` y cualquier otro algoritmo). Soporta `ZC_JWT_PUBLIC_KEY` (normalizando `\n`) o `ZC_JWKS_URL` mediante `PyJWKClient`. Sin ninguna de las dos configurada, rechaza toda petición con HTTP 401 genérico (`"Credenciales inválidas"`). Exige los claims `exp`, `iat`, `nbf`, `iss`, `aud` y `sub` con tolerancia (`leeway`) de 30 s.
- **Cero secretos de firma en servicios:** los contenedores y variables de Render solo conocen la clave pública. El BFF valida el JWT entrante y reenvía la cabecera `Authorization` a los servicios core para validación de extremo a extremo.

### 6.2 Matriz scope x endpoint

| Endpoint | Método | Scope requerido | Validación adicional |
| :--- | :--- | :--- | :--- |
| `/v1/panel`, `/v0/panel` | GET | `panel:leer` | Reenvía JWT a core (`reservas:leer` y `parqueadero:operar`). |
| `/v1/zonas` | GET | `reservas:leer` | Ver zonas inactivas (`todas=true`) requiere `zonas:admin`. |
| `/v1/zonas` | POST | `zonas:admin` | 409 si nombre duplicado; 422 si datos inválidos. |
| `/v1/zonas/{zid}` | PATCH, DELETE | `zonas:admin` | 404 inexistente; 409 duplicado o reservas asociadas. |
| `/v1/zonas/{zid}/disponibilidad` | GET | `reservas:leer` | 404 si zona inactiva o inexistente. |
| `/v1/reservas` | POST | `reservas:escribir` | Dueño desde `sub`, apartamento desde claim `apto` del JWT. |
| `/v1/reservas/mias`, `/v1/reservas/hoy` | GET | `reservas:leer` | `/mias` filtra estrictamente por `sub`. |
| `/v1/reservas/{rid}/pagar`, `/cancelar` | POST | `reservas:escribir` | Anti-BOLA: si `residente_id != sub`, responde 404. |
| `/v1/parqueadero/consulta` | POST | `parqueadero:operar` | Placa en el cuerpo JSON (no en la URL). |
| `/v1/parqueadero/entrada`, `/salida`, `/activos` | POST, GET | `parqueadero:operar` | Control de cupo, índice parcial único y cobro por hora. |

### 6.3 Mitigación de riesgos OWASP API Top 10 (2023)
1. **API1:2023 — Broken Object Level Authorization (BOLA):** El propietario de toda reserva sale únicamente del claim `sub` y el apartamento del claim `apto` del JWT (ambos eliminados del esquema de entrada `ReservaIn`). Cualquier intento de pagar o cancelar la reserva de otro usuario responde `404 Not Found` para evitar enumeración.
2. **API2:2023 — Broken Authentication:** Algoritmo fijado a `RS256` sin depender del header del token, rechazando `alg: none` y ataques de confusión `HS256` firmados con la clave pública. Validación obligatoria de `iss`, `aud`, `exp`, `nbf`, `iat`, `sub` con `leeway=30 s` y respuestas `401` genéricas.
3. **API5:2023 — Broken Function Level Authorization:** Eliminado cualquier bypass por rol administrador; cada endpoint valida sus scopes explícitos en el token (`requerir_scopes`) y responde `403 Forbidden` ante permisos faltantes.
4. **API4:2023 — Unrestricted Resource Consumption:** Timeouts estrictos por intento (`connect=15 s`, `read=60 s`), timeout global del gather (`155 s`), límite de 2 intentos con backoff + jitter, circuit breaker por dependencia y pool acotado en PostgreSQL (`pool_size=3`, `max_overflow=2`).

---

## 7. Observabilidad

### 7.1 Logs JSON en Render y correlación por `trace_id`
- Los tres servicios configuran `JsonLogFormatter` (`nucleo/logging_conf.py`) hacia `stdout`, visible directamente en la pestaña **Logs** de cada servicio en el panel de Render.
- Cada línea JSON incluye `timestamp`, `level`, `logger`, `message`, `trace_id` (32 caracteres hex) y `span_id` (16 caracteres hex) tomados del span activo de OpenTelemetry.
- El BFF inyecta la cabecera W3C `traceparent` en cada llamada a `reservas-service` y `parqueadero-service` (`propagate.inject` + `HTTPXClientInstrumentor`), de modo que al buscar un `trace_id` en los logs de Render se reconstruye el recorrido completo `bff_porteria -> reservas_service / parqueadero_service`.
- El exportador OTLP es opcional: cuando `ZC_OTLP_ENDPOINT` está vacío no se configura ningún exportador ni `ConsoleSpanExporter`, evitando ruido en consola y consumo innecesario en el plan gratuito.
- **Evidencia real (4 de diciembre de 2026):** en `10_logs_bff_trace_id.png` y `11_logs_reservas_mismo_trace_id.png` aparece el mismo `trace_id` `11edc2e4e8b8836bc00a848be2f96c27` en `bff-porteria` (`GET /v1/panel -> 200`, 210,7 ms) y en `reservas-service` (`GET /v1/reservas/hoy -> 200`, 26,4 ms). Con ese mismo `trace_id` el BFF registró en JSON las transiciones del breaker de `reservas_service` de `OPEN` a `HALF_OPEN` y de `HALF_OPEN` a `CLOSED` (17:54:39 y 17:54:40, hora de Colombia).

### 7.2 Privacidad de datos (Ley 1581) y cardinalidad
- `enmascarar_pii()` transforma placas (`ABC123` / `XYZ-987` -> `ABC***` / `XYZ***`) y teléfonos (`3001234567` -> `***-***-67`) antes de escribir cualquier log JSON.
- `PiiSanitizerSpanProcessor` elimina los atributos `http.target`, `http.url`, `url.path` y `url.full` y enmascara cadenas restantes en spans; además, la consulta vehicular usa `POST /v1/parqueadero/consulta` con placa en el cuerpo y el access log por defecto de `uvicorn` se encuentra deshabilitado.
- No se añaden etiquetas de alta cardinalidad (`user_id`, `sub`, `placa`) en métricas ni atributos de telemetría.

### 7.3 Tabla SLI / SLO (Método RED)

| Dimensión RED | Indicador (SLI) | Objetivo (SLO) | Medido | Fecha de medición | Fuente |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Rate (Tasa)** | Llamadas procesadas por `tools/medir_sli.py` sobre `/v1/panel` | 50 llamadas consecutivas en caliente procesadas sin errores de saturación | 50 llamadas procesadas, todas con respuesta 200 | 4/12/2026, 16:58 | `evidencias/sli_20261204.txt` |
| **Errors (Errores)** | Porcentaje de respuestas sin 5xx sobre el total de peticiones | Mayor o igual a 99,0 % sin 5xx en servicios calientes | 100,00 % sin 5xx (0 errores 5xx o de red en 50 llamadas) | 4/12/2026, 16:58 | `evidencias/sli_20261204.txt` |
| **Duration (Duración)** | Latencia p95 en `/v1/panel` (servicios calientes) | p95 menor o igual a 2.000 ms en caliente (llamada en frío registrada aparte) | p50 174,9 ms, p95 275,8 ms y p99 516,2 ms: cumple el objetivo | 4/12/2026, 16:58 | `evidencias/sli_20261204.txt` |
| **Duration (frío)** | Primera llamada tras más de 15 minutos sin tráfico (el servicio gratuito está dormido) | Respuesta dentro del timeout combinado (60 s de lectura por intento) y de las tres búsquedas del arranque en frío | 22,5 s en el primer acceso al BFF dormido (5/12/2026, 14:27:40); esa respuesta fue 401 por un token no válido, por lo que mide solo el despertar del BFF | 5/12/2026, 14:27 | Terminal (`curl` con `time_total`) |

> **Nota sobre arranque en frío:** los servicios gratuitos de Render se duermen tras 15 minutos sin tráfico; el primer acceso tarda decenas de segundos en reactivar el contenedor, mientras que un plan de pago mantiene las instancias activas de forma continua eliminando esta latencia inicial.

---

## 8. Runbook operacional

1. **Desplegar nueva versión:**
   - Ejecutar `python -m pytest -q` localmente y hacer `push` a `main` en GitHub.
   - Verificar que GitHub Actions (`.github/workflows/ci.yml`) termine en verde en las pasadas de SQLite y PostgreSQL 17.
   - Render inicia auto-deploy de los 3 servicios; confirmar en la consola de Render que los builds usen Python 3.13 y pasen los healthchecks (`/health/ready` en core, `/health/live` en BFF).
2. **Calentar servicios antes de pruebas o sustentación:**
   - Ejecutar una sola vez (10 minutos antes de la sustentación):
     ```bash
     python tools/calentar.py https://reservas-service-qak0.onrender.com https://parqueadero-service.onrender.com https://bff-porteria.onrender.com
     ```
   - Esperar confirmación `[OK]` de los tres servicios (hasta 12 intentos cada 5 s). No ejecutar en bucle continuo para no agotar la cuota mensual de horas.
3. **Reiniciar un servicio:**
   - En Render: entrar al servicio -> **Manual Deploy** -> **Restart service** (o **Deploy latest commit**). La persistencia reside íntegramente en Neon, por lo que los datos no se pierden.
   - Verificar recuperación en `/health/ready` (core) o `/health/live` (BFF).
4. **Revertir un despliegue defectuoso:**
   - En Render: abrir la pestaña **Events / Deploys** del servicio -> seleccionar el último despliegue estable -> **Rollback to this deploy** (o `git revert <commit>` y `push` a `main`). Los cambios de variables de entorno se aplican directamente desde *Environment*.
5. **Plan B local con Docker Compose:**
   - Ante una caída general del proveedor en la nube, configurar `.env` local y ejecutar `docker compose up -d --build` para levantar PostgreSQL 17 y los tres servicios en estado `healthy`.
6. **Respuesta ante fallas comunes:**
   - **`/health/ready` en 503:** revisar `ZC_DATABASE_URL` en Render, estado de la base en Neon y permisos del rol (`reservas_user` o `parqueadero_user`). `/health/live` debe seguir en 200.
   - **`502 Bad Gateway` en primera petición:** servicio dormido por inactividad en Render Free; ejecutar `tools/calentar.py`.
   - **`X-Degradado: parqueadero` en `/v1/panel`:** revisar estado de `parqueadero-service` y consultar `/health/breakers` en el BFF; la operación de reservas continúa disponible.
   - **`401` masivo tras rotación de claves:** verificar que `ZC_JWT_PUBLIC_KEY` tenga `\n` literales en los 3 servicios y que `iss`/`aud` coincidan con el emisor.

---

## 9. Límites, costos y plan de migración

### 9.1 Límites del plan gratuito y riesgos operativos
Fuentes oficiales consultadas el **5 de diciembre de 2026**: `render.com/pricing`, `render.com/docs/free`, `neon.com/pricing` y `neon.com/docs/introduction/plans`.

- **Render (servicios web Free, espacio de trabajo Hobby):**
  - Cada espacio de trabajo recibe **750 horas de instancia gratuitas por mes**, compartidas por los tres servicios mientras estén activos. Los servicios dormidos no consumen horas. Si se agotan, Render suspende todos los servicios gratuitos hasta el mes siguiente.
  - Los servicios se **duermen tras unos 15 minutos sin tráfico** y la primera petición tarda de decenas de segundos (Render advierte de demoras de 50 segundos o más); en las pruebas de este proyecto el primer acceso en frío tardó alrededor de 22 s.
  - Disco efímero (se pierde en cada despliegue), 512 MB de RAM, Render puede reiniciar un servicio gratuito en cualquier momento y no admiten más de una instancia.
  - Hobby incluye 5 GB de ancho de banda al mes, 500 minutos de compilación y 7 días de retención de logs.
- **Neon (plan Free):**
  - 100 horas de cómputo (CU-hours) por proyecto al mes, 1 GB de almacenamiento por proyecto (hasta 20 GB entre todos los proyectos) y 5 GB de transferencia de salida por proyecto.
  - El cómputo se **suspende tras 5 minutos de inactividad** (no se puede desactivar en Free) y la primera conexión debe reactivarlo. Al superar un límite mensual, el cómputo se suspende hasta el mes siguiente.
- **Riesgos principales:**
  - Latencia elevada en la primera petición tras inactividad, mitigada con `ZC_TIMEOUT_LECTURA_MS=60000` y `tools/calentar.py`.
  - Agotamiento de las 750 horas si los tres servicios se mantienen despiertos de forma continua (3 servicios × 24 h agotan la cuota en unos 10 días), por lo que no se usan pings de mantenimiento.
  - Ausencia de réplicas en el plan gratuito.

### 9.2 Costos de referencia
Cifras oficiales en dólares estadounidenses, consultadas el **5 de diciembre de 2026**.

| Proveedor | Concepto | Precio |
| :--- | :--- | :--- |
| Render | Espacio de trabajo Hobby | US$ 0 al mes + cómputo |
| Render | Espacio de trabajo Pro | US$ 25 al mes + cómputo |
| Render | Servicio web Free (512 MB) | US$ 0 al mes |
| Render | Servicio web de 0,5 CPU y 512 MB | US$ 7 al mes por servicio |
| Render | Servicio web de 1 CPU y 2 GB | US$ 25 al mes por servicio |
| Render | Ancho de banda adicional (Hobby, sobre 5 GB) | US$ 0,15 por GB |
| Neon | Plan Free | US$ 0 (100 CU-horas y 1 GB por proyecto) |
| Neon | Cómputo, plan Launch | US$ 0,106 por CU-hora |
| Neon | Cómputo, plan Scale | US$ 0,222 por CU-hora |
| Neon | Almacenamiento (Launch y Scale) | US$ 0,35 por GB-mes |

**Estimaciones propias a partir de esos precios unitarios:**
- **Render:** tres servicios siempre activos en el plan de 0,5 CPU suman 3 × 7 = **US$ 21 al mes**. Con el espacio de trabajo Pro serían US$ 46 al mes.
- **Neon:** una base con 0,25 CU activa las 24 horas consume 180 CU-horas (≈ US$ 19 al mes en Launch). Dos bases siempre encendidas suman alrededor de **US$ 38 al mes**, y bastante menos si se aprovecha la suspensión por inactividad.
- **Total orientativo:** entre US$ 21 y US$ 85 al mes según el nivel de disponibilidad elegido.

### 9.3 Plan de migración a producción formal
1. **Fase A (Continuidad sin cold starts):** migrar los 3 Web Services de Render de plan Free a plan pago siempre activo (por ejemplo 0,5 CPU por servicio) y habilitar réplicas para alta disponibilidad en `bff-porteria` y `reservas-service`.
2. **Fase B (Persistencia y backups):** migrar los proyectos de Neon a plan con mayor cuota de cómputo (Launch/Scale), habilitar backups automáticos PITR (Point-in-Time Recovery) y `pgBouncer` / connection pooling nativo de Neon; incorporar migraciones versionadas con Alembic.
3. **Fase C (Identidad y observabilidad):** sustituir emisión local por un IdP gestionado con rotación automática vía `ZC_JWKS_URL` (ya soportado en `nucleo/seguridad.py`) y activar exportación OTLP (`ZC_OTLP_ENDPOINT`) hacia un colector externo con alertas sobre SLI/SLO.

---

## 10. Declaración de uso de herramientas

La declaración detallada de autoría, uso de herramientas de Inteligencia Artificial, alcance de contribución propia y firma del estudiante se encuentra formalizada en el documento independiente `docs/declaracion_herramientas.md` (diligenciado y firmado por el estudiante).

---

## Anexo A. Índice de evidencias
Todos los archivos están en la carpeta `evidencias/`. Las horas son de Colombia (GMT-5).

| N.º | Archivo | Qué demuestra | Fecha y hora visibles |
| :---: | :--- | :--- | :--- |
| 1 | `01_render_servicios_activos.png` | Los tres servicios en estado *Deployed*, Python 3, región Virginia | 4/12/2026, 17:45 |
| 2 | `02_https_incognito.png` | `https://bff-porteria.onrender.com/health/live` responde `{"status":"live"}` desde una ventana de incógnito | 4/12/2026, 17:51 |
| 3 | `03_panel_401_200.png` | `/v1/panel` sin token da 401 y con token da 200 | 4/12/2026, 17:54 |
| 4 | `04_neon_reservas_tablas.png` | Base de reservas con `zonas`, `reservas` y `pagos`, con sus índices únicos | 6/12/2026, 14:41 |
| 5 | `05_neon_reservas_datos.png` | Consulta de la tabla `reservas` con una fila | 4/12/2026, 17:57 |
| 6 | `06_neon_parqueadero_tablas.png` | Base de parqueadero con `config`, `ingresos_parqueadero`, `pagos_parqueadero` y `visitantes`, sin tablas de reservas | 4/12/2026, 17:59 |
| 7 | `07_persistencia_antes.png` | Lectura de la fila de `reservas` antes de la verificación final | 4/12/2026, 22:31 |
| 8 | `08_render_reinicio.png` | Despliegue manual de `reservas-service` (*Deploy succeeded*, 59,8 s, commit `61a803f`) iniciado a las 18:02:08 | 4/12/2026, 22:38 |
| 9 | `09_persistencia_despues.png` | La misma fila de `reservas` sigue en la base después del reinicio | 4/12/2026, 22:40 |
| 10 | `10_logs_bff_trace_id.png` | Logs JSON del BFF con `trace_id` y transiciones del breaker | 4/12/2026, 22:44 |
| 11 | `11_logs_reservas_mismo_trace_id.png` | El mismo `trace_id` en los logs de `reservas-service` | 4/12/2026, 22:51 |
| 12 | `12_caos_antes.png` | Panel normal: 200 y `degradado:false` | 5/12/2026, 09:22 (terminal) |
| 13 | `13_caos_render_suspendido.png` | `parqueadero-service` suspendido en Render | 5/12/2026, 14:26 |
| 14 | `14_caos_parqueadero_degradado.png` | 200 con `x-degradado: parqueadero` y `degradado:true` | 5/12/2026, 14:32 |
| 15 | `15_caos_breaker.png` | Breaker de parqueadero en `OPEN` | 5/12/2026, 14:33 |
| 16 | `16_caos_reanudado.png` | Panel normal y ambos breakers en `CLOSED` | 5/12/2026, 14:41 |
| 17 | `17a_caos_render_reservas_suspendido.png` | `reservas-service` suspendido en Render | 5/12/2026, 14:51 |
| 18 | `17_caos_reservas_503.png` | 503 en el panel con la fuente crítica caída | 5/12/2026, 14:52 |
| 19 | `17b_caos_restablecido.png` | Panel restablecido (200 y `degradado:false`) | 5/12/2026, 14:54 |
| 20 | `aceptacion_20261203-162614.txt` | 19 comprobaciones automáticas en PASS contra las URL públicas | 3/12/2026, 16:26 |
| 21 | `sli_20261204.txt` | Medición del SLI en caliente: 50 de 50 respuestas 200, p95 de 275,8 ms | 4/12/2026, 16:58 |
| 22 | `18_pytest_sqlite.png` | `pytest` con SQLite: 32 pruebas aprobadas y 5 saltadas (las de PostgreSQL) | 6/12/2026, 14:17 |
| 23 | `19_pytest_postgresql.png` | `pytest` con PostgreSQL 17 real: 37 pruebas aprobadas, ninguna saltada, y las 5 pruebas `postgres` en `PASSED` | 6/12/2026, 14:20 |
| 24 | `20_github_actions_verde.png` | GitHub Actions, ejecución n.º 2 («Evidencias reales y documentación actualizada», commit `c99d92c`): estado *Success* en 42 s | 6/12/2026, 14:28 |
| 25 | `21_compose_ps.png` | Plan B local: `postgres`, `reservas-service`, `parqueadero-service` y `bff-porteria` en estado *healthy* | 6/12/2026, 14:37 |