# Instrucciones de Ejecución y Registro de Evidencias

Dado que el daemon de Docker Desktop no se encontraba en ejecución durante el entorno de compilación, en este archivo se detallan los comandos exactos y reproducibles para ejecutar el sistema completo, verificar la resiliencia y capturar las evidencias reales del sistema.

## 1. Ejecución de Pruebas Unitarias y de Integración (Sin Docker)
Ejecutar la suite completa de 17 pruebas automatizadas:
```bash
python -m pytest -q
```
Resultado verificado:
```text
.................
17 passed in 1.49s
```

## 2. Puesta en Marcha con Docker Compose
```bash
# 1. Configurar variables de entorno desde el ejemplo
cp .env.example .env

# 2. Levantar la infraestructura completa en modo detached
docker compose up -d --build

# 3. Comprobar el estado y réplicas de los contenedores
docker compose ps
```

Salida esperada de `docker compose ps`:
- `edge-router`: Up, puertos 80, 8080.
- `jaeger`: Up, red interna zonas_net.
- `reservas-service-1`: Up (healthy), réplica 1.
- `reservas-service-2`: Up (healthy), réplica 2.
- `parqueadero-service-1`: Up (healthy), red interna.
- `bff-porteria-1`: Up (healthy), red interna.

## 3. Pruebas por el Edge Router con Cabecera Host
```bash
# 1. Generar token de prueba
TOKEN=$(python scripts/emitir_token.py --sub portero1 --rol portero --scopes "panel:leer reservas:leer parqueadero:operar")

# 2. Consultar panel compuesto vía BFF (Host: api.zonas.local)
curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel

# 3. Consultar reservas confirmadas del día
curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/api/reservas/hoy

# 4. Probar rateLimit de Traefik (average 5, burst 10) lanzando ráfaga
for i in {1..15}; do curl -s -o /dev/null -w "%{http_code}\n" -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel; done
# A partir de la petición 11 devolverá código 429 Too Many Requests.
```

## 4. Experimento de Caos y Resiliencia (Inyección de Falla)
```bash
# Simular caída del servicio opcional (parqueadero)
docker compose stop parqueadero-service

# Consultar el panel BFF
curl -i -H "Host: api.zonas.local" -H "Authorization: Bearer $TOKEN" http://localhost/v1/panel
# Cabeceras y payload esperado:
# HTTP/1.1 200 OK
# X-Degradado: parqueadero
# {"degradado": true, "reservas_hoy": [...], "parqueadero": null}

# Restaurar servicio
docker compose start parqueadero-service
```
