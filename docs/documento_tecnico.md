# Documento Técnico de Arquitectura de Software
**Proyecto:** ZonasCompartidas — Sistema de Microservicios  
**Asignatura:** Fundamentos de Arquitectura de Software (Politécnico Internacional)  
**Evaluación:** Parcial 2  
**Fecha:** Noviembre 2026  
**Autor:** Andrés Felipe Rivera Sogamoso, estudiante

---

## 1. Portada y Resumen Ejecutivo

### 1.1 Resumen Ejecutivo
El proyecto "ZonasCompartidas" resuelve la problemática de gestión de áreas comunes (canchas, zonas BBQ, salones comunales) y control vehicular de visitantes para conjuntos residenciales. Previamente implementado bajo una arquitectura monolítica con acoplamiento a MongoDB y una PWA tradicional, el sistema ha sido transformado en un ecosistema distribuido de microservicios basado en Python 3.13, FastAPI y SQLite (aislado por servicio con concurrencia WAL).

La arquitectura desacopla el dominio de negocio en servicios Core (`reservas_service` y `parqueadero_service`) y un servicio Compuesto (`bff_porteria`), gobernados perimetralmente por un Edge Router inteligente (`Traefik v3.6`). La solución incorpora resiliencia avanzada (Circuit Breakers con reloj inyectable, reintentos con backoff exponencial y full jitter, y degradación grácil sin invención de datos), observabilidad distribuida mediante OpenTelemetry y W3C traceparent, y seguridad perimetral e interna estricta con JWT (RBAC, Scopes obligatorios y mitigación anti-BOLA).

---

## 2. Requerimientos

### 2.1 Tabla de Requerimientos No Funcionales (RNF)

| Identificador | Categoría | Requerimiento No Funcional | Métrica de Medición | Umbral / Criterio de Aceptación |
| :--- | :--- | :--- | :--- | :--- |
| **RNF-01** | Rendimiento | Latencia en consulta del panel de portería compuesto | Percentiles p95 y p99 de tiempo de respuesta | $p95 \le 350\text{ ms}$, $p99 \le 500\text{ ms}$ en red local de contenedores. |
| **RNF-02** | Disponibilidad | Alta disponibilidad del servicio de reservas y BFF | Uptime mensual y tolerancia a fallos | $\ge 99.9\%$ uptime mediante 2 réplicas balanceadas en reservas y 2 réplicas en BFF. |
| **RNF-03** | Capacidad / Carga | Rendimiento bajo concurrencia pico en portería y reservas | Transacciones por segundo sostenidas (RPS) | Soportar ráfagas de hasta $10\text{ RPS}$ y promedio de $5\text{ RPS}$ por cliente IP, alineado al rateLimit del Edge Router. |
| **RNF-04** | Privacidad (Ley 1581) | Protección de datos personales y PII en almacenamiento y telemetría | Detección de patrones en logs y métricas | $0\%$ de exposición de placas completas y teléfonos en logs, trazas y métricas. |
| **RNF-05** | Seguridad | Control de acceso y prevención de escalamiento de privilegios | Verificación criptográfica y alcance de tokens | $100\%$ de endpoints protegidos por JWT con algoritmo fijo, validación estricta de claims obligatorios y scopes. |

### 2.2 Tabla de Clasificación de Servicios

| Servicio | Tipo de Servicio | Puerto Interno | Razón Arquitectónica de Clasificación |
| :--- | :--- | :--- | :--- |
| `reservas_service` | **Core** | `:8001` (2 réplicas) | Gestiona el dominio central de zonas comunes, franjas horarias con concurrencia transaccional, bloqueos temporales con expiración y políticas de pago/reembolso. Es autónomo y dueño de su base de datos SQLite. |
| `parqueadero_service` | **Core** | `:8002` | Encapsula el ciclo de vida del parqueadero de visitantes: registro de placas, control de capacidad física de cupos y liquidación fraccionada por horas. No depende de ningún otro servicio. |
| `bff_porteria` | **Compuesto (BFF)** | `:8003` (2 réplicas) | Backend-for-Frontend especializado para el personal de vigilancia. Agrega en paralelo las fuentes de reservas y parqueadero mediante `asyncio.gather`, orquesta resiliencia y aplica degradación grácil. |
| `edge-router` | **API Gateway / Edge** | `:80` (HTTP), `:8080` | Punto de entrada único del clúster (Traefik v3.6). Aísla la red interna de microservicios, aplica rate limiting perimetral y distribuye el tráfico mediante reglas de Host y PathPrefix. |

---

## 3. Arquitectura del Sistema

### 3.1 Vistas Arquitectónicas
Los diagramas detallados se encuentran formalizados en la carpeta [docs/](c4-nivel2.mmd):
- **C4 Nivel 2 (Contenedores):** [c4-nivel2.mmd](c4-nivel2.mmd)
- **Diagrama de Secuencia de Fallas y Resiliencia:** [secuencia-falla.mmd](secuencia-falla.mmd)

### 3.2 Tabla de Rutas Expuestas por el Edge Router

| Ruta Pública (Traefik) | Método | Host Requerido | Servicio Destino Interno | Propósito y Middleware |
| :--- | :--- | :--- | :--- | :--- |
| `/v1/panel` | GET | `api.zonas.local` | `bff-porteria:8003` | Panel unificado portería (2 réplicas). RateLimit (avg 5, burst 10). |
| `/v0/panel` | GET | `api.zonas.local` | `bff-porteria:8003` | Versión obsoleta. Cabeceras Deprecation y Sunset. |
| `/api/reservas/*` | ANY | `api.zonas.local` | `reservas-service:8001` | Balanceado entre 2 réplicas. Cabecera `X-Instancia`. |
| `/api/zonas/*` | ANY | `api.zonas.local` | `reservas-service:8001` | Catálogo y disponibilidad de zonas comunes. |
| `/api/parqueadero/*`| ANY | `api.zonas.local` | `parqueadero-service:8002` | Operaciones de ingreso, salida y activos. |
| `/` (UI Jaeger) | GET | `jaeger.zonas.local` | `jaeger:16686` | Interfaz web de inspección de trazas y spans. |
| `/` (UI Traefik) | GET | `traefik.zonas.local` | `api@internal` | Dashboard seguro de Traefik (api.insecure=false). |

---

## 4. Cálculos y Modelado Formal

### 4.1 Disponibilidad Compuesta de la Cadena Crítica
Para la consulta del panel de portería `/v1/panel`, la cadena de componentes críticos sincrónicos corresponde a:
$$\text{Cliente} \longrightarrow \text{Edge Router} \longrightarrow \text{BFF Portería} \longrightarrow \text{Reservas Service}$$

Considerando las métricas de disponibilidad individual contractual de los componentes base:
- $A_{\text{Edge}} = 0.9995$ ($99.95\%$)
- $A_{\text{BFF\_instancia}} = 0.9990$ ($99.90\%$ individual)
- $A_{\text{Res\_instancia}} = 0.9990$ ($99.90\%$ individual)

Dado que tanto `bff-porteria` como `reservas-service` cuentan con **2 réplicas activas en paralelo** balanceadas por Traefik, la disponibilidad efectiva de cada capa redundante es:
$$A_{\text{BFF\_Cluster}} = 1 - (1 - A_{\text{BFF\_instancia}})^2 = 1 - (1 - 0.9990)^2 = 1 - (0.0010)^2 = 0.999999$$
$$A_{\text{Res\_Cluster}} = 1 - (1 - A_{\text{Res\_instancia}})^2 = 1 - (1 - 0.9990)^2 = 1 - (0.0010)^2 = 0.999999$$

La disponibilidad compuesta en serie de la cadena crítica es:
$$A_{\text{Compuesta}} = A_{\text{Edge}} \times A_{\text{BFF\_Cluster}} \times A_{\text{Res\_Cluster}}$$
$$A_{\text{Compuesta}} = 0.9995 \times 0.999999 \times 0.999999 \approx 0.999498 \quad (99.95\%)$$

*Conclusión de Alineación:* Al desplegar el BFF con 2 réplicas, la disponibilidad compuesta del sistema ($99.95\%$) supera holgadamente el objetivo del SLO de $99.9\%$ establecido en RNF-02, dejando un margen positivo de confiabilidad frente a incidentes operacionales.

*Nota:* Dado que el servicio de parqueadero es una dependencia **opcional** protegida por `con_fallback`, su eventual indisponibilidad no interrumpe la respuesta del panel (solo la degrada), por lo que **no multiplica negativamente** la disponibilidad de la cadena crítica.

### 4.2 Presupuesto de Tiempo en Cascada (Latency Budget)
El presupuesto de tiempo global para la operación del panel de portería en el cliente está fijado en un SLA de **$2000\text{ ms}$ (2.0 segundos)**.

El desglose en cascada del peor escenario (worst-case budget) se deriva estrictamente de las variables configuradas en código:
1. **Presupuesto Padre (BFF Gateway Timeout):** $T_{\text{BFF\_Max}} = 1800\text{ ms}$ (`ZC_GATHER_TIMEOUT=1.8`).
   - Margen retenido para Traefik y red perimetral: $200\text{ ms}$.
2. **Invocación Concurrente (`asyncio.gather`):**
   - Como las llamadas a `reservas_service` y `parqueadero_service` se ejecutan en **paralelo**, el tiempo total consumido por la capa de dependencias es $\max(T_{\text{Reservas}}, T_{\text{Parqueadero}})$.
3. **Presupuesto por Dependencia Upstream (Peor Caso):**
   - Timeout por intento: $T_{\text{intento}} = 400\text{ ms}$ (`ZC_TIMEOUT_INTENTO=0.4`).
   - Máximo de intentos: $3$ intentos (`ZC_REINTENTOS_MAX=3`).
   - Backoff exponencial con *full jitter*: `base_delay` $= 50\text{ ms}$ y techo $T_{\text{espera\_max}} = 200\text{ ms}$ (`ZC_BACKOFF_TECHO=0.2`).
     - Espera tras intento 1: $\text{random}(0, \min(200, 50 \cdot 2^0)) \le 50\text{ ms}$.
     - Espera tras intento 2: $\text{random}(0, \min(200, 50 \cdot 2^1)) \le 100\text{ ms}$.
   - Cálculo exacto del peor caso por dependencia:
     $$T_{\text{peor\_caso}} = (3 \times 400\text{ ms}) + 50\text{ ms} + 100\text{ ms} = 1350\text{ ms} = 1.35\text{ s} \le 1.4\text{ s}$$
4. **Validación:**
   $$\max(T_{\text{Reservas}}, T_{\text{Parqueadero}}) = 1.35\text{ s} \le 1.4\text{ s} \le T_{\text{BFF\_Max}} (1.8\text{ s}) \le T_{\text{Cliente}} (2.0\text{ s})$$
   La suma del peor caso de los hijos ($1.35\text{ s}$) nunca supera la cota por dependencia ($1.4\text{ s}$) ni el presupuesto del padre ($1.8\text{ s}$), garantizando que el BFF cierre su ciclo o aplique degradación antes del timeout del Edge Router.

### 4.3 Presupuesto de Error del SLO (Error Budget)
- **Objetivo de Nivel de Servicio (SLO):** $99.9\%$ de peticiones exitosas al panel en una ventana móvil de 30 días.
- **Volumen estimado de tráfico:** 5 peticiones/segundo promedio $\times 60 \times 60 \times 24 \times 30 = 12,960,000$ peticiones mensuales.
- **Tasa de error admisible:** $100\% - 99.9\% = 0.1\% = 0.001$.
- **Presupuesto de Error:** $12,960,000 \times 0.001 = 12,960$ peticiones fallidas permitidas al mes.
- **Tiempo de inactividad acumulado admisible (Downtime):**
  $$30\text{ días} \times 24\text{ h} \times 60\text{ min} \times 0.001 = 43.2\text{ minutos/mes}$$

---

## 5. Decisiones de Arquitectura (ADR)

### ADR-01: Migración a SQLite Aislado por Microservicio
- **Contexto:** El sistema previo dependía de una única base de datos MongoDB compartida, generando acoplamiento estructural y dificultades de portabilidad y testabilidad local.
- **Decisión:** Adoptar SQLite estándar de Python (`sqlite3`) ejecutado en hilos asíncronos (`asyncio.to_thread`), manteniendo un archivo de base de datos exclusivo e independiente por servicio montado en volúmenes Docker (`reservas_data`, `parqueadero_data`).
- **Alternativas Descartadas:** 
  1. *PostgreSQL Multi-tenant:* Descartada por sobrecosto de infraestructura para la escala residencial y complejidad de configuración para el alcance académico.
  2. *Base de datos única compartida:* Descartada categóricamente por violar el principio fundamental de Database-per-Service en microservicios.
- **Consecuencias:** Máxima simplicidad operacional, zero external network latency en DB, activación de WAL mode para concurrencia óptima y garantía de que ningún servicio acceda a la persistencia de otro.

### ADR-02: Patrón BFF con Degradación Parcial Asíncrona
- **Contexto:** El personal de portería requiere visualizar simultáneamente las reservas del día y el estado del parqueadero. Si el servicio de parqueadero falla, la portería no debe quedar inoperativa para recibir residentes con reserva.
- **Decisión:** Implementar un BFF (`bff_porteria`) con 2 réplicas que invoque en paralelo mediante `asyncio.gather` ambas fuentes. Si la fuente crítica (`reservas_service`) falla, devuelve 503; si la fuente opcional (`parqueadero_service`) falla, el BFF responde 200 con cabecera `X-Degradado: parqueadero`, `degradado=true` y `parqueadero=null`.
- **Alternativas Descartadas:**
  1. *Llamadas secuenciales desde el frontend:* Sobrecarga la red del cliente y traslada la lógica de agregación al navegador.
  2. *Mocking de parqueadero ante caída:* Rechazada por violar la integridad de datos (nunca inventar información).
- **Consecuencias:** Alta resiliencia funcional, interfaz simplificada para el puesto de control y degradación transparente.

### ADR-03: Edge Routing Centralizado y Rate Limiting con Traefik v3.6
- **Contexto:** Exponer los puertos de todos los servicios internamente aumenta la superficie de ataque y dificulta la gobernanza de tráfico y rate limiting.
- **Decisión:** Emplear Traefik v3.6 como Edge Router exclusivo que publica los puertos 80 y 8080. Los servicios internos se configuran con `exposedbydefault=false` y labels dinámicas de Docker. Traefik aplica middleware de `rateLimit` (average 5, burst 10) sobre el BFF.
- **Alternativas Descartadas:**
  1. *Nginx como reverse proxy:* Descartada por requerir configuración estática de upstream sin detección automática de réplicas en Docker.
  2. *Exposición directa de puertos Uvicorn:* Prohibida por requerimientos de seguridad.
- **Consecuencias:** Protección contra ataques de denegación de servicio (DoS) y balanceo automático entre réplicas.

---

## 6. Resiliencia y Experimento de Caos

### 6.1 Justificación de Parámetros de Resiliencia
- **Timeouts Derivados:** Cada cliente HTTP asigna 0.4s por intento (`ZC_TIMEOUT_INTENTO=0.4`) y 1.8s de timeout global en el gather (`ZC_GATHER_TIMEOUT=1.8`). Evita hilos bloqueados ante caídas silenciosas.
- **Reintentos con Backoff Exponencial y Full Jitter:** 3 intentos máximos (`ZC_REINTENTOS_MAX=3`), base 0.05s, techo 0.2s (`ZC_BACKOFF_TECHO=0.2`). El jitter completo aleatoriza la espera entre 0 y el techo para prevenir el fenómeno de la estampida (*thundering herd*).
- **Circuit Breaker:** Ventana de 10 eventos, muestra mínima de 4, umbral de fallo del 50%, reposo de 5.0s. Los errores 4xx del cliente no cuentan como fallos del circuito. Reloj inyectable para pruebas deterministas sin timers reales.

### 6.2 Ficha de Experimento de Caos (Inyección de Falla)
- **Hipótesis:** Si el contenedor `parqueadero-service` deja de responder intempestivamente, el BFF detectará el fallo transitorio, abrirá el circuito, aplicará `con_fallback` y responderá al portero en HTTP 200 con `X-Degradado: parqueadero` y `parqueadero: null`, manteniendo operativas las reservas de zonas comunes.
- **Método de Inyección:** Ejecutar `docker compose stop parqueadero-service`.
- **Radio de Impacto:** Afecta únicamente el subdominio de parqueadero. El dominio de zonas y reservas permanece 100% operativo.
- **Resultado Observado:** *Pendiente de ejecutar por el estudiante en la sustentación presencial.*

---

## 7. Observabilidad y Monitoreo

### 7.1 Trazabilidad Distribuida (W3C TraceContext)
- Toda petición entrante al Edge Router o generada en el BFF incorpora el estándar W3C con cabecera `traceparent`.
- Los clientes `httpx` están instrumentados con `HTTPXClientInstrumentor`, inyectando automáticamente la traza en las peticiones downstream.
- Los logs estructurados en JSON incorporan `trace_id` y `span_id` extraídos del contexto activo de OpenTelemetry (`opentelemetry.trace.get_current_span()`).
- Exportación OTLP activa vía gRPC hacia el colector Jaeger (`http://jaeger:4317`), permitiendo visualizar trazas completas que cruzan:
  $$\text{Traefik} \longrightarrow \text{BFF Portería} \longrightarrow (\text{Reservas Service} \parallel \text{Parqueadero Service})$$

### 7.2 Tabla de Métricas SLI/SLO (Método RED)

| Métrica RED | Service Level Indicator (SLI) | Service Level Objective (SLO) | Instrumentación |
| :--- | :--- | :--- | :--- |
| **Rate (Tasa)** | Número de peticiones HTTP por segundo en `/v1/panel` | Soportar hasta 10 RPS en ráfaga y 5 RPS sostenidos por IP (límite Traefik) | Traefik metrics / OTel HTTP server |
| **Errors (Errores)** | Porcentaje de respuestas 5xx sobre el total de peticiones | $< 0.1\%$ de respuestas 5xx en ventana de 30 días | Contador de estados HTTP en Edge y BFF |
| **Duration (Duración)** | Latencia de respuesta en panel y servicios core | $p95 \le 350\text{ ms}$, $p99 \le 500\text{ ms}$ | Histograma de latencia en spans OTel |

### 7.3 Protección de Datos Personales (Ley 1581 de Colombia)
- **Enmascaramiento de PII:** La función `enmascarar_pii` intercepta todos los mensajes de registro antes de su serialización JSON.
  - Placas (ej: `ABC123`) son transformadas en `ABC***`.
  - Teléfonos (ej: `3001234567`) son transformados en `***-***-67`.
- **Exclusión de PII en Spans:** Se implementó `PiiSanitizerSpanProcessor` para filtrar placas en spans y se migró la consulta de vehículos a `POST /api/parqueadero/consulta` con placa en el cuerpo.
- **Baja Cardinalidad:** Ningún identificador de usuario (`user_id`, `sub`) ni placa vehicular es utilizado como etiqueta (label) o atributo de métricas o spans de OpenTelemetry, evitando saturación del almacenamiento de telemetría y fugas de privacidad.

---

## 8. Seguridad y Control de Acceso

### 8.1 Matriz de Scopes por Endpoint

| Endpoint | Método | Scopes Requeridos | Rol Habitual |
| :--- | :--- | :--- | :--- |
| `/v1/panel` | GET | `panel:leer` | `portero`, `administrador` |
| `/v0/panel` | GET | `panel:leer` | `portero`, `administrador` |
| `/api/zonas` | GET | `reservas:leer` | `residente`, `portero`, `administrador` |
| `/api/zonas` | POST | `zonas:admin` | `administrador` |
| `/api/zonas/{zid}/disponibilidad` | GET | `reservas:leer` | `residente`, `administrador` |
| `/api/reservas` | POST | `reservas:escribir` | `residente`, `administrador` |
| `/api/reservas/mias` | GET | `reservas:leer` | `residente` |
| `/api/reservas/hoy` | GET | `reservas:leer` | `portero`, `administrador` |
| `/api/reservas/{rid}/pagar` | POST | `reservas:escribir` | `residente` (dueño de la reserva) |
| `/api/reservas/{rid}/cancelar` | POST | `reservas:escribir` | `residente` (dueño de la reserva) |
| `/api/parqueadero/consulta` | POST | `parqueadero:operar` | `portero`, `administrador` |
| `/api/parqueadero/placa/{placa}` | GET | `parqueadero:operar` | `portero`, `administrador` |
| `/api/parqueadero/entrada` | POST | `parqueadero:operar` | `portero`, `administrador` |
| `/api/parqueadero/salida` | POST | `parqueadero:operar` | `portero`, `administrador` |
| `/api/parqueadero/activos` | GET | `parqueadero:operar` | `portero`, `administrador` |

### 8.2 Mitigación de Riesgos OWASP API Top 10 (2023)

1. **API1:2023 — Broken Object Level Authorization (BOLA):**
   - *Riesgo:* Un usuario malicioso podría cancelar o pagar la reserva de otro residente alterando el identificador de la URL.
   - *Mitigación:* En `/api/reservas/{rid}/cancelar` y `/pagar`, el sistema extrae la identidad exclusivamente del claim `sub` del JWT verificado. Si la reserva pertenece a otro usuario, la API responde intencionalmente **404 Not Found** (en lugar de 403), evitando revelar la existencia del registro ajeno. El apartamento proviene obligatoriamente del claim `apto` del token.
2. **API2:2023 — Broken Authentication:**
   - *Riesgo:* Ataques con algoritmos forzados (`alg: none`), suplantación de claves o tokens vencidos.
   - *Mitigación:* `nucleo/seguridad.py` exige que el algoritmo provenga estrictamente de la configuración (`HS256`), valida la clave asociada al header `kid`, y valida obligatoriamente `iss`, `aud`, `exp` y `nbf` con un margen de tolerancia estricto (`leeway`). Peticiones inválidas reciben un mensaje genérico con estado 401. Se eliminó cualquier bypass de roles: los scopes son obligatorios para todos los usuarios.
3. **API4:2023 — Unrestricted Resource Consumption:**
   - *Riesgo:* Ráfagas de consultas a `/v1/panel` que saturen el backend y agoten conexiones.
   - *Mitigación:* Middleware de Traefik `panel-ratelimit` configurado con promedio de 5 RPS y ráfaga máxima de 10 peticiones (`burst: 10`), respondiendo HTTP 429 cuando se exceden los límites.

---

## 9. Reproducción Paso a Paso

1. **Clonar e inicializar variables:**
   ```bash
   cp .env.example .env
   ```
2. **Verificar pruebas automatizadas (aisladas con tmp_path):**
   ```bash
   python -m pytest -q
   ```
3. **Construir y levantar contenedores:**
   ```bash
   docker compose up -d --build
   ```
4. **Verificar estado de los contenedores:**
   ```bash
   docker compose ps
   ```
5. **Emitir token y probar por el Edge:**
   ```bash
   TOKEN=$(python scripts/emitir_token.py --sub portero1 --rol portero --scopes "panel:leer reservas:leer parqueadero:operar")
   curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel
   ```
6. **Apagar la infraestructura limpiamente:**
   ```bash
   docker compose down -v
   ```

---

## 10. Declaración de Uso de Herramientas de Inteligencia Artificial

### Declaración de Ética y Autoría Académica
En concordancia con los lineamientos académicos del Politécnico Internacional, el suscrito estudiante declara que para el desarrollo de este proyecto se emplearon herramientas de Inteligencia Artificial Generativa bajo el siguiente marco:

1. **Herramientas Utilizadas:**
   - **Claude (Anthropic):** Utilizado en fases iniciales para análisis de requisitos, diseño de diagramas conceptuales, estructura del monolito inicial y elaboración de prompts arquitectónicos.
   - **Google Antigravity:** Modelo: `[Campo a completar por el estudiante]` — Utilizado para asistencia en la refactorización a microservicios, implementación de resiliencia avanzada y generación de suites de prueba.
2. **Propósito de Uso:** Asistencia en la refactorización arquitectónica de código monolítico a microservicios, redacción estructurada de especificaciones técnicas OpenAPI/Pydantic, diseño de pruebas unitarias y generación de diagramas Mermaid.
3. **Validación y Responsabilidad:** Todo el código fuente, lógica de resiliencia, cálculos matemáticos de disponibilidad y esquemas de base de datos han sido rigurosamente inspeccionados, ajustados y validados manualmente mediante ejecución de pruebas unitarias automatizadas (`pytest`). La autoría intelectual de las decisiones de diseño arquitectónico es asumida en su totalidad por el estudiante para la sustentación oral individual.

**Firma del Estudiante:**  
___________________________________________________  
**Nombre:** Andrés Felipe Rivera Sogamoso  
**Programa:** Fundamentos de Arquitectura de Software  
**Institución:** Politécnico Internacional  
**Fecha:** Noviembre de 2026
