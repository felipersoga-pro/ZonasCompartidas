# Guión de Sustentación — ZonasCompartidas (5 Hitos)

**Duración estimada:** 5 a 7 minutos  
**Objetivo:** Demostrar en vivo los atributos arquitectónicos del sistema: topología de red perimetral, agregación y resiliencia en BFF, tolerancia a fallos/caos, seguridad JWT y trazabilidad distribuida W3C.

---

### Hito 1: Despliegue de Infraestructura y Topología de Red Perimetral
- **Comandos ejecutados:**
  ```bash
  docker compose up -d --build
  docker compose ps
  ```
- **Qué decir al evaluador:**
  > *"Profesor, aquí observamos el arranque completo del clúster. Siguiendo las directrices de arquitectura segura, **únicamente el Edge Router (Traefik v3.6) publica puertos hacia el host** (puerto 80 para tráfico HTTP y 8080 para su dashboard). Los microservicios core (`reservas_service` y `parqueadero_service`), el servicio compuesto (`bff_porteria`) y `jaeger` no exponen ningún puerto al exterior. Se comunican exclusivamente a través de la red privada interna mediante nombres DNS de Docker Compose. Además, `reservas_service` cuenta con **dos réplicas activas balanceadas automáticamente**, cada una con su base de datos SQLite y healthchecks periódicos con nuestra sonda CLI."*

---

### Hito 2: Agregación en BFF a través del Edge Router
- **Comandos ejecutados:**
  ```bash
  TOKEN=$(python scripts/emitir_token.py --sub portero1 --rol portero --scopes "panel:leer reservas:leer parqueadero:operar")
  curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel
  ```
- **Qué decir al evaluador:**
  > *"Emitimos un token JWT firmado criptográficamente con los scopes requeridos y consultamos el endpoint compuesto `/v1/panel` enviando la cabecera `Host: api.zonas.local`. Vemos una respuesta HTTP 200 con `degradado: false`. En el backend, el BFF ejecutó en paralelo con `asyncio.gather` la consulta crítica a `reservas_service` y la consulta opcional a `parqueadero_service`. La respuesta unifica en un solo viaje de red las reservas confirmadas del día y la ocupación en tiempo real del parqueadero."*

---

### Hito 3: Resiliencia y Experimento de Caos (Degradación vs 503)
- **Comandos ejecutados:**
  ```bash
  # 3.1 Caída de servicio opcional
  docker compose stop parqueadero-service
  curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel
  docker compose start parqueadero-service

  # 3.2 Caída de servicio crítico
  docker compose stop reservas-service
  curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel
  docker compose start reservas-service
  ```
- **Qué decir al evaluador:**
  > *"Aquí demostramos la política de resiliencia ante fallas:  
  > 1. Al detener `parqueadero-service` (fuente opcional), el Circuit Breaker y `con_fallback` interceptan el fallo tras agotar reintentos con backoff y jitter. El BFF responde **200 OK con la cabecera `X-Degradado: parqueadero`**, `degradado: true` y `parqueadero: null`. **Nunca inventamos datos simulados**, y la portería puede seguir operando el acceso a zonas comunes.  
  > 2. En contraste, al detener `reservas-service` (fuente crítica), el BFF determina que el panel no puede cumplir su función mínima esencial y responde **503 Service Unavailable**."*

---

### Hito 4: Seguridad y Rechazo de Token Inválido (401 vs 403)
- **Comandos ejecutados:**
  ```bash
  # 4.1 Sin token
  curl -i -H "Host: api.zonas.local" http://localhost/v1/panel

  # 4.2 Token con firma manipulada / algoritmo none
  curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer TOKEN_INVALIDO" http://localhost/v1/panel
  ```
- **Qué decir al evaluador:**
  > *"En la capa de seguridad, implementamos verificación estricta en `nucleo/seguridad.py`. Si la petición carece de credenciales o el token presenta una firma alterada o algoritmo no permitido como `none`, el middleware responde de inmediato **401 Unauthorized** con mensaje genérico para no filtrar información al atacante. Además, validamos claims obligatorios (`iss`, `aud`, `exp`, `nbf`, `sub`) y scopes por endpoint, evitando vulnerabilidades como BOLA al vincular la propiedad de los recursos al claim `sub` del token."*

---

### Hito 5: Observabilidad y Trazabilidad Distribuida W3C
- **Comandos ejecutados:**
  ```bash
  curl -s -H "Host: jaeger.zonas.local" "http://localhost/api/traces?service=bff_porteria&limit=1" | python -m json.tool
  ```
- **Qué decir al evaluador:**
  > *"Finalmente, revisamos la trazabilidad distribuida. Gracias a la instrumentación de OpenTelemetry y la propagación de contexto W3C (`traceparent`) en `httpx`, una sola petición al panel genera una traza que cruza el Edge Router, el BFF y ambos microservicios downstream en paralelo. Consultando la API de Jaeger (accesible únicamente por el host `jaeger.zonas.local`), comprobamos la correlación entre los spans y nuestros logs estructurados en JSON, los cuales enmascaran automáticamente datos personales (placas y teléfonos) en cumplimiento de la Ley 1581."*
