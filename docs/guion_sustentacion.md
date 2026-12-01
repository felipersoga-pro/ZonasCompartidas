# Guion de Sustentación — Parcial Final ZonasCompartidas (12 minutos)

Guion basado estrictamente en el código implementado (`nucleo/`, `reservas_service/`, `parqueadero_service/`, `bff_porteria/` y `tools/`).

## Preparación previa (antes de entrar a la sala)
1. Tener en variables de entorno locales las URLs reales de Render (sin guardarlas en el repo):
   ```powershell
   $BFF = "https://<tu-bff>.onrender.com"
   $RES = "https://<tu-reservas>.onrender.com"
   $PAR = "https://<tu-parqueadero>.onrender.com"
   ```
2. Tener abiertas tres pestañas del navegador: **Render Dashboard (Logs)**, **Neon SQL Editor** (en `zonas_reservas`) y **GitHub Actions**.
3. Generar un token válido RS256 con `.claves/privada.pem` (nunca mostrar la clave privada):
   ```powershell
   $TOKEN = python tools/emitir_token.py token --sub portero1 --rol portero --scope "panel:leer reservas:leer reservas:escribir zonas:admin parqueadero:operar" --apto 101 --minutos 60
   ```

---

## Parte 1 · Demostración en vivo (minutos 0 a 8)

### Minuto 0:00 – 1:30 · Calentamiento y salud en Render
```powershell
python tools/calentar.py $RES $PAR "$BFF/health/live"
```
**Qué decir:** Render Free suspende los servicios tras inactividad. `tools/calentar.py` sondea `/health/ready` en los core (que ejecuta `SELECT 1` sobre su propia base Neon mediante `GestorDB.sonda` en `nucleo/db.py`) y `/health/live` en el BFF hasta 12 veces cada 5 s, midiendo el arranque en frío sin bucles infinitos.

### Minuto 1:30 – 3:00 · Llamada autenticada por el BFF (`/v1/panel`)
```powershell
curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
```
**Qué decir:** El BFF (`bff_porteria/main.py:panel_porteria_v1`) valida el JWT RS256 con `ZC_JWT_PUBLIC_KEY`, exige el scope `panel:leer` y dispara en paralelo con `asyncio.gather` y `asyncio.timeout(155.0)` la consulta crítica `/v1/reservas/hoy` y la consulta opcional `/v1/parqueadero/activos`, propagando tanto `Authorization` como `traceparent`. La respuesta devuelve `200 OK` con `degradado: false`.

### Minuto 3:00 – 4:30 · Persistencia real visible en Neon
```powershell
curl.exe -i -X POST -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" `
  -d "{\"nombre\":\"Terraza Demo\",\"franjas\":[\"18:00 - 20:00\"],\"aforo\":12,\"tarifa\":25000}" `
  "$RES/v1/zonas"
```
Luego en **Neon SQL Editor** (base `zonas_reservas`):
```sql
SELECT id, nombre, aforo, tarifa, creada_en FROM zonas ORDER BY id DESC LIMIT 5;
```
**Qué decir:** El registro persiste inmediatamente en PostgreSQL gestionado en Neon con `DateTime(timezone=True)`. Si repetimos el mismo `POST`, la restricción `UNIQUE(nombre)` dispara `IntegrityError`, la sesión ejecuta `rollback()` y responde `409 Conflict` (nunca `500`).

### Minuto 4:30 – 6:15 · Caos en vivo (degradación 200 vs falla crítica 503)
1. En Render, **suspender `parqueadero-service`** y consultar el panel:
   ```powershell
   curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   curl.exe -s "$BFF/health/breakers"
   ```
   **Resultado esperado:** `200 OK`, cabecera `X-Degradado: parqueadero`, `degradado: true`, `parqueadero: null` (nunca datos inventados). Reactivar `parqueadero-service`.
2. En Render, **suspender `reservas-service`** y consultar el panel:
   ```powershell
   curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   ```
   **Resultado esperado:** `503 Service Unavailable` porque reservas es fuente crítica. Reactivar `reservas-service`.

### Minuto 6:15 – 7:15 · Seguridad RS256 (401, 403 y prueba de aceptación)
```powershell
curl.exe -i "$BFF/v1/panel"
curl.exe -i -H "Authorization: Bearer token.falso.invalido" "$BFF/v1/panel"
```
**Resultado esperado:** `401 Unauthorized` con mensaje genérico `"Credenciales inválidas"`. Opcionalmente mostrar el resumen del archivo generado previamente por `python tools/prueba_aceptacion.py --bff $BFF --reservas $RES --parqueadero $PAR` y `tools/medir_sli.py`.

### Minuto 7:15 – 8:00 · Correlación de logs JSON con `trace_id` en Render
Abrir la pestaña **Logs** de `bff-porteria` en Render, copiar el `trace_id` de una petición `GET /v1/panel` y buscarlo en **Logs** de `reservas-service` y `parqueadero-service`.
**Qué decir:** Los tres servicios imprimen JSON a `stdout` con el mismo `trace_id` propagado por `traceparent` W3C; placas y teléfonos salen enmascarados (`ABC***`, `***-***-67`) y con `ZC_OTLP_ENDPOINT=""` no se imprime basura de `ConsoleSpanExporter`.

---

## Parte 2 · 12 preguntas probables del docente (minutos 8 a 12)

1. **¿Por qué una base de datos por core y sin claves foráneas entre servicios?**  
   Para garantizar acoplamiento bajo y autonomía de esquema/despliegue (Database-per-Service). `reservas_service/modelos.py` (`BaseReservas`) y `parqueadero_service/modelos.py` (`BaseParqueadero`) tienen metadatos y `ZC_DATABASE_URL` independientes, y en PostgreSQL/Neon cada rol (`reservas_user`, `parqueadero_user`) no tiene permisos sobre la otra base (`docker/initdb/01_bases_y_roles.sh`).
2. **¿Por qué responde 404 y no 403 cuando un usuario intenta tocar la reserva de otro?**  
   Para mitigar **OWASP API1:2023 (BOLA)** sin filtrar si un ID de reserva existe o no. En `reservas_service/main.py` (`pagar_reserva` y `cancelar_reserva`), si `not r or r.residente_id != user.sub`, se devuelve `404 Not Found`.
3. **¿Qué pasa si el timeout de lectura del BFF baja a 5 s en Render Free?**  
   Cuando un servicio core está dormido por inactividad, el cold start tarda entre 30 y 50 s; con `ZC_TIMEOUT_LECTURA_MS=5000`, ambos intentos en `nucleo/resiliencia.py:con_reintento` vencen por `ReadTimeout`, el `CircuitBreaker` cuenta el fallo y `/v1/panel` degrada parqueadero o devuelve `503` en reservas.
4. **¿Qué hace `pool_pre_ping=True` en SQLAlchemy?**  
   Antes de entregar una conexión del pool en `nucleo/db.py:GestorDB.__init__`, envía una verificación ligera al servidor PostgreSQL; si Neon cerró la conexión por inactividad, descarta la conexión muerta y abre una nueva sin provocar errores `500` al usuario.
5. **¿Qué responden `/health/ready` y `/v1/panel` si `ZC_DATABASE_URL` es errónea?**  
   En el core afectado, `/health/live` sigue devolviendo `200`, `/health/ready` llama `GestorDB.sonda()` (`nucleo/db.py`) y devuelve `503`, y cualquier endpoint CRUD dispara el handler `manejar_error_db` devolviendo `503`. En el BFF, si falla `reservas-service` responde `503`; si falla `parqueadero-service` responde `200` degradado (`X-Degradado: parqueadero`).
6. **¿Por qué RS256 y no HS256?**  
   Con HS256 cualquier servicio que verifica tokens tiene el secreto para firmarlos. Con RS256 en `nucleo/seguridad.py:decodificar_token`, la clave privada vive solo offline en `.claves/privada.pem` (`tools/emitir_token.py`) y los servicios solo tienen la clave pública (`ZC_JWT_PUBLIC_KEY` o `ZC_JWKS_URL`), además de fijar `ALGORITMO_FIJO = "RS256"` para bloquear ataques `alg: none` y confusión `HS256`.
7. **¿Cómo evita el overbooking el índice único?**  
   `reservas_service/modelos.py:Reserva` define `slot_key` con `unique=True` (`<zona_id>|<fecha>|<franja>`). Bajo concurrencia real, PostgreSQL solo permite un `INSERT`; el segundo lanza `IntegrityError`, `crear_reserva` ejecuta `await session.rollback()` y responde `409 Conflict`. En parqueadero, `IngresoParqueadero` usa el índice único parcial `uq_ingresos_placa_abierto` (`WHERE salida IS NULL`).
8. **¿Por qué el retry vive solo en el BFF y no también en los core?**  
   Para evitar tormentas de reintentos multiplicativos entre capas. En `bff_porteria/main.py` (`consultar_reservas_hoy` y `consultar_parqueadero_activos`) se envuelve la llamada con `con_resiliencia` (`nucleo/resiliencia.py`), reintentando máximo `ZC_REINTENTOS_MAX=2` veces con jitter `<= 0,1 s` únicamente ante errores transitorios (`es_error_transitorio`: red, timeout y `502/503/504`).
9. **¿Cuándo abre el Circuit Breaker?**  
   En `nucleo/resiliencia.py:CircuitBreaker._evaluar_apertura`, cuando el historial tiene al menos `muestra_minima` (`ZC_BREAKER_MUESTRA_MINIMA=4`) eventos dentro de la ventana (`ZC_BREAKER_VENTANA=10`) y la tasa de fallos alcanza `tasa_fallo_umbral` (`ZC_BREAKER_UMBRAL=0.5`). Los `4xx` se ignoran en `registrar_fallo`. Tras `ZC_BREAKER_REPOSO=30 s`, `verificar_acceso` pasa a `HALF_OPEN`.
10. **¿Cómo se correlaciona el `trace_id` entre el BFF y los core?**  
    `FastAPIInstrumentor` (`nucleo/telemetria.py`) crea/extrae el span por petición; el BFF inyecta la cabecera W3C `traceparent` en `bff_porteria/main.py:_cabeceras_downstream` (`propagate.inject`) y `HTTPXClientInstrumentor`; cada servicio extrae `trace_id` y `span_id` del span activo en `nucleo/logging_conf.py:JsonLogFormatter.format`.
11. **¿Cómo se calcula la disponibilidad compuesta?**  
    En serie sobre la cadena crítica (`Cliente -> BFF -> Reservas -> Neon Reservas`), la disponibilidad compuesta es el producto `A_BFF x A_Reservas x A_DB_Reservas`. `parqueadero-service` NO multiplica negativamente la disponibilidad crítica porque es una fuente opcional protegida por `con_fallback` (`nucleo/resiliencia.py`) que degrada a `200` sin interrumpir `/v1/panel`.
12. **¿Por qué no hay secretos en el repositorio y cómo se garantiza?**  
    `.gitignore` excluye `.env` y `.claves/`, `render.yaml` usa `sync: false` en credenciales/URLs, `.env.example` solo trae placeholders (`USUARIO:CLAVE@HOST`) y `tools/verificar_entrega.py:verificar_entrega` falla automáticamente si detecta archivos prohibidos en `git ls-files` o credenciales/claves privadas en `git log -p`.

---

## Parte 3 · 5 «cambios en vivo» de práctica

| # | Cambio en vivo | Dónde hacerlo | Efecto esperado verificable |
| :---: | :--- | :--- | :--- |
| 1 | **Variable de entorno** (`ZC_HOLD_MINUTES=15` -> `30`) | Render -> `reservas-service` -> Environment -> Save & Deploy | Al crear una reserva paga (`POST /v1/reservas`), `expira_en` queda exactamente 30 minutos después de `creada` en `America/Bogota`. |
| 2 | **Consulta SQL en Neon** | Neon SQL Editor sobre `zonas_reservas` o `zonas_parqueadero` | Ejecutar `SELECT id, placa, entrada, salida, valor FROM ingresos_parqueadero ORDER BY id DESC LIMIT 5;` tras registrar entrada/salida y ver los timestamps con zona horaria y el cobro persistido. |
| 3 | **Tarifa** (`ZC_TARIFA_HORA_PARQUEADERO=5000` -> `7000` o `PATCH /v1/zonas/{id}` con `{"tarifa": 40000}`) | Render (`parqueadero-service`) o `PATCH /v1/zonas/{id}` con scope `zonas:admin` | La siguiente salida en `/v1/parqueadero/salida` liquida `horas x 7000` (o la nueva reserva toma la nueva tarifa de zona). |
| 4 | **Capacidad** (`ZC_CAPACIDAD_PARQUEADERO=20` -> `1`) | Render -> `parqueadero-service` -> Environment | Al ingresar un primer vehículo (`201`) y luego intentar un segundo vehículo simultáneo, `registrar_entrada` devuelve `409 Conflict` (`Parqueadero lleno (1 cupos)`). |
| 5 | **Timeout** (`ZC_GATHER_TIMEOUT=155.0` -> `0.01` en prueba local/Render) | Variable `ZC_GATHER_TIMEOUT` en `bff-porteria` | `panel_porteria_v1` dispara `asyncio.timeout`, registra el error JSON con `trace_id` y devuelve `504 Gateway Timeout`. (Restaurar a `155.0` inmediatamente después). |
