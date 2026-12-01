# ZonasCompartidas — Despliegue en la Nube (Render + Neon + GitHub)

Sistema de microservicios en **Python 3.13 + FastAPI + SQLAlchemy 2 async (PostgreSQL/asyncpg)** con seguridad **JWT RS256** (solo clave pública o JWKS en los servicios), resiliencia en BFF y observabilidad con logs JSON + W3C `traceparent`.

## Arquitectura de servicios
- `reservas_service` (**Core**): zonas comunes, reservas con franja única, pagos simulados y cancelación (`/v1/zonas`, `/v1/reservas`, `/health/ready`, `/health/live`).
- `parqueadero_service` (**Core**): visitantes, ingresos/salidas de vehículos, control de cupos y cobro por hora (`/v1/parqueadero/*`, `/health/ready`, `/health/live`).
- `bff_porteria` (**Compuesto / BFF**): punto de entrada unificado (`/v1/panel`, `/v0/panel`, `/health/live`, `/health/breakers`) con `asyncio.gather`, reintentos con backoff + jitter, circuit breaker por dependencia y degradación grácil.

---

## Orden recomendado de despliegue en producción

1. **GitHub**
   - Sube el repositorio limpio (sin `.env`, sin `.claves/`, sin `*.db`) a tu cuenta de GitHub.
   - Verifica en la pestaña **Actions** que el flujo `.github/workflows/ci.yml` quede en verde (pasada SQLite + pasada PostgreSQL 17).
2. **Neon (una base de datos y rol por servicio core)**
   - Crea un proyecto en Neon (región US East Virginia para mínima latencia hacia Render).
   - Crea **dos bases separadas** (`zonas_reservas` y `zonas_parqueadero`) y **dos roles independientes** (`reservas_user` y `parqueadero_user`), otorgando a cada rol acceso únicamente a su propia base.
   - Copia cada cadena de conexión `postgresql://USUARIO:CLAVE@HOST/<base>?sslmode=require`.
3. **Generación de claves RS256 (en tu equipo local, nunca en el repo)**
   ```bash
   python tools/emitir_token.py claves
   ```
   - Guarda `.claves/privada.pem` solo en tu equipo (está en `.gitignore`).
   - Copia la línea `ZC_JWT_PUBLIC_KEY=-----BEGIN PUBLIC KEY-----\n...\n-----END PUBLIC KEY-----`.
4. **Render — Servicios Core (`reservas-service` y `parqueadero-service`)**
   - Crea los servicios usando `render.yaml` (Blueprint) o manualmente como Web Services (`plan: free`, `region: virginia`, Python `3.13`).
   - **Verifica todos los campos en la pantalla de Render** antes de desplegar: `buildCommand`, `startCommand` y `healthCheckPath: /health/ready`.
   - Carga las variables de entorno de cada core (sin compartir la `ZC_DATABASE_URL` entre ambos).
   - Verifica que `https://<reservas>.onrender.com/health/ready` y `https://<parqueadero>.onrender.com/health/ready` devuelvan `200`.
5. **Render — BFF (`bff-porteria`)**
   - Configura `ZC_RESERVAS_URL` y `ZC_PARQUEADERO_URL` con las URLs HTTPS públicas de los dos core desplegados, más `ZC_JWT_PUBLIC_KEY` y los parámetros de timeout/breaker.
   - Healthcheck: `/health/live`.
6. **Calentar servicios (cold start en plan free)**
   ```bash
   python tools/calentar.py https://<reservas>.onrender.com https://<parqueadero>.onrender.com https://<bff>.onrender.com/health/live
   ```
7. **Pruebas de aceptación y medición SLI**
   ```bash
   python tools/prueba_aceptacion.py \
     --bff https://<bff>.onrender.com \
     --reservas https://<reservas>.onrender.com \
     --parqueadero https://<parqueadero>.onrender.com

   TOKEN=$(python tools/emitir_token.py token --sub portero1 --scope "panel:leer reservas:leer parqueadero:operar" --apto porteria --minutos 60)
   python tools/medir_sli.py --bff https://<bff>.onrender.com --token "$TOKEN" --frio
   ```
   Los resultados quedan en `evidencias/aceptacion_<fecha-hora>.txt` y `evidencias/sli_<fecha>.txt`.
8. **Etiqueta y empaquetado final (solo cuando ya no queden `PENDIENTE`)**
   ```bash
   git tag -a entrega-final -m "Entrega final ZonasCompartidas"
   python tools/empaquetar.py --grupo 01 --apellidos Rivera_Sogamoso
   ```

---

## Tabla de variables de entorno por servicio (sin valores reales)

| Variable | `reservas-service` | `parqueadero-service` | `bff-porteria` | Descripción |
| :--- | :---: | :---: | :---: | :--- |
| `PYTHON_VERSION` | Sí | Sí | Sí | Versión de Python en Render (`3.13`, complementa `.python-version`). |
| `ZC_DATABASE_URL` | Obligatoria | Obligatoria | No | Cadena PostgreSQL exclusiva de cada servicio (`SecretStr`, distinta en cada core). |
| `ZC_JWT_PUBLIC_KEY` | Obligatoria* | Obligatoria* | Obligatoria* | Clave pública RSA PEM en una línea con `\n` literales (*o usar `ZC_JWKS_URL`). |
| `ZC_JWKS_URL` | Opcional* | Opcional* | Opcional* | Endpoint JWKS alternativo a `ZC_JWT_PUBLIC_KEY`. |
| `ZC_JWT_ISSUER` | Obligatoria | Obligatoria | Obligatoria | Emisor (`iss`) esperado en el JWT. |
| `ZC_JWT_AUDIENCE` | Obligatoria | Obligatoria | Obligatoria | Audiencia (`aud`) esperada en el JWT. |
| `ZC_OTLP_ENDPOINT` | Opcional | Opcional | Opcional | Colector OTLP; si está vacío no exporta spans (solo logs JSON con `trace_id`). |
| `ZC_HOLD_MINUTES` | Obligatoria | No | No | Minutos de retención de una reserva pendiente de pago. |
| `ZC_CAPACIDAD_PARQUEADERO` | No | Obligatoria | No | Cupos máximos de parqueadero de visitantes. |
| `ZC_TARIFA_HORA_PARQUEADERO` | No | Obligatoria | No | Tarifa por hora/fracción en COP. |
| `ZC_RESERVAS_URL` | No | No | Obligatoria | URL HTTPS base de `reservas-service`. |
| `ZC_PARQUEADERO_URL` | No | No | Obligatoria | URL HTTPS base de `parqueadero-service`. |
| `ZC_TIMEOUT_CONEXION_MS` | No | No | Obligatoria | Timeout de conexión por intento en ms (`15000`). |
| `ZC_TIMEOUT_LECTURA_MS` | No | No | Obligatoria | Timeout de lectura por intento en ms (`60000`). |
| `ZC_REINTENTOS_MAX` | No | No | Obligatoria | Número máximo de intentos ante errores transitorios (`2`). |
| `ZC_BACKOFF_TECHO` | No | No | Obligatoria | Techo de backoff con jitter completo en segundos (`0.1`). |
| `ZC_GATHER_TIMEOUT` | No | No | Obligatoria | Timeout global del `asyncio.gather` en segundos (`155.0`). |
| `ZC_BREAKER_UMBRAL` | No | No | Obligatoria | Tasa de fallos para abrir el circuito (`0.5`). |
| `ZC_BREAKER_VENTANA` | No | No | Obligatoria | Tamaño de ventana móvil de eventos del breaker (`10`). |
| `ZC_BREAKER_MUESTRA_MINIMA` | No | No | Obligatoria | Mínimo de muestras antes de evaluar apertura (`4`). |
| `ZC_BREAKER_REPOSO` | No | No | Obligatoria | Segundos en estado `OPEN` antes de pasar a `HALF_OPEN` (`30.0`). |

---

## Cómo ejecutar pruebas

### 1. En SQLite (por defecto, sin servicios externos)
```bash
python -m pytest -q
```

### 2. Contra PostgreSQL real (local o Neon de pruebas)
```bash
export ZC_TEST_DATABASE_URL="postgresql://USUARIO:CLAVE@HOST/zonas_test?sslmode=require"
python -m pytest -q
```
En PowerShell:
```powershell
$env:ZC_TEST_DATABASE_URL = "postgresql://USUARIO:CLAVE@HOST/zonas_test?sslmode=require"
python -m pytest -q
```

### 3. Plan B local con Docker Compose (PostgreSQL 17, 2 bases y 2 roles)
```bash
cp .env.example .env
# Edita .env con la clave pública generada y contraseñas locales
docker compose up -d --build
docker compose ps
```

---

## Problemas frecuentes y solución

| Síntoma | Causa habitual | Solución |
| :--- | :--- | :--- |
| Build falla al compilar `asyncpg`/`cryptography` en Render | Render eligió una versión de Python distinta (p. ej. 3.11 o 3.14 sin wheels) | Confirmar que existe `.python-version` con `3.13` en la raíz y `PYTHON_VERSION=3.13` en Render. |
| Error `unexpected keyword argument 'sslmode'` o `channel_binding` al conectar a Neon | Parámetros de `libpq` pasados directo a `asyncpg` | `nucleo/db.py:normalizar_url()` traduce `sslmode=require` a `ssl=True` y descarta `channel_binding`; verifica que la URL no tenga espacios ni comillas extra. |
| Respuesta `502 Bad Gateway` o timeout en la primera llamada | Servicio en plan gratuito de Render dormido por inactividad (cold start ~30–50 s) | Ejecutar `python tools/calentar.py <urls>` antes de probar y verificar `ZC_TIMEOUT_LECTURA_MS=60000`. |
| Todos los endpoints devuelven `401 Credenciales inválidas` incluso con token nuevo | `ZC_JWT_PUBLIC_KEY` pegada con saltos rotos o sin `\n` literales, o faltan `iss`/`aud` | Regenerar la línea exacta con `python tools/emitir_token.py claves`, pegarla sin comillas y comprobar `ZC_JWT_ISSUER` y `ZC_JWT_AUDIENCE`. |
| `/health/ready` responde `503` | `ZC_DATABASE_URL` incorrecta, rol sin permisos sobre su base o Neon suspendido/inaccesible | Revisar la cadena `ZC_DATABASE_URL` del servicio afectado y los logs JSON en Render; `/health/live` debe seguir respondiendo `200`. |
