# Guía Paso a Paso para Tomar las Capturas de `evidencias/README.md`

> **Regla general para todas las capturas:**  
> 1. Asegura que la **fecha y hora sean visibles** (barra de reloj del sistema operativo o timestamp visible en el panel/terminal).  
> 2. **Nunca muestres secretos** (tapa o no despliegues los valores de `ZC_DATABASE_URL`, `ZC_JWT_PUBLIC_KEY` completa si prefieres, ni `.claves/privada.pem`).  
> 3. Guarda cada archivo en la carpeta `evidencias/` con el nombre exacto sugerido.

---

## 1. `01_render_servicios_activos.png` — Servicios activos en Render
1. Inicia sesión en [dashboard.render.com](https://dashboard.render.com).
2. Ve a la vista principal **Services** donde aparecen listados `reservas-service`, `parqueadero-service` y `bff-porteria`.
3. Si algún servicio está suspendido, ejecuta primero `python tools/calentar.py <URL_RES> <URL_PAR> <URL_BFF>/health/live` para que los 3 aparezcan en estado **Live** (verde).
4. Toma la captura incluyendo los 3 servicios, sus estados *Live*, las URLs HTTPS y la **fecha/hora del sistema visible**.

## 2. `02_neon_bases_y_tablas.png` — Bases de Neon con sus tablas y roles
1. Inicia sesión en [console.neon.tech](https://console.neon.tech) y abre tu proyecto ZonasCompartidas.
2. En el menú lateral abre **Tables** (o **SQL Editor**) para la base `zonas_reservas` y ejecuta:
   ```sql
   SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name;
   ```
   Debe verse `pagos`, `reservas` y `zonas`.
3. Cambia a la base `zonas_parqueadero` y ejecuta la misma consulta: debe verse `config`, `ingresos_parqueadero`, `pagos_parqueadero` y `visitantes`.
4. (Opcional en la misma vista o en **Roles**) muestra que existen dos roles distintos (`reservas_user` y `parqueadero_user`) **sin mostrar contraseñas**. Toma la captura con **fecha visible**.

## 3. `03_render_logs_trace_id.png` — Logs JSON con `trace_id` correlacionado
1. Ejecuta una consulta exitosa al BFF:
   ```powershell
   curl.exe -s -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   ```
2. En Render -> `bff-porteria` -> pestaña **Logs**, localiza la línea JSON de `GET /v1/panel -> 200` y copia su campo `"trace_id"`.
3. Abre en una ventana paralela Render -> `reservas-service` -> **Logs** (o `parqueadero-service` -> **Logs**) y filtra por ese mismo `trace_id`.
4. Captura ambas vistas (o una captura combinada) mostrando el mismo `trace_id` en BFF y core, formato JSON limpio y **fecha visible**.

## 4. `04_caos_antes.png` — Experimento de caos (Antes)
1. En tu terminal (con el reloj del sistema visible o ejecutando `Get-Date` arriba del comando):
   ```powershell
   Get-Date; curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   ```
2. Verifica que se vea `HTTP/2 200`, `"degradado": false` y ambos bloques (`reservas_hoy` y `parqueadero`). Toma la captura.

## 5. `05_caos_durante_degradado.png` — Experimento de caos (Durante)
1. En Render -> `parqueadero-service` -> **Settings** -> **Suspend Web Service**.
2. Espera unos segundos y ejecuta en terminal:
   ```powershell
   Get-Date; curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   ```
3. Verifica que se vea `HTTP/2 200`, cabecera `x-degradado: parqueadero`, `"degradado": true` y `"parqueadero": null`.
4. (Recomendado en la misma sesión) reactiva `parqueadero-service`, suspende brevemente `reservas-service` y ejecuta el mismo `curl.exe` para capturar el `503 Service Unavailable`. Toma la captura con **fecha visible**.

## 6. `06_caos_despues_recuperado.png` — Experimento de caos (Después)
1. En Render, reanuda (`Resume Web Service`) `parqueadero-service` y `reservas-service`.
2. Ejecuta `python tools/calentar.py $RES $PAR "$BFF/health/live"` hasta ver los 3 en `[OK]`.
3. Ejecuta:
   ```powershell
   Get-Date; curl.exe -i -H "Authorization: Bearer $TOKEN" "$BFF/v1/panel"
   ```
4. Confirma `HTTP/2 200`, `"degradado": false` y datos reales de `parqueadero`. Toma la captura con **fecha visible**.

## 7. `07_pytest_sqlite_y_postgres.png` — Pytest en SQLite y en PostgreSQL
1. En tu terminal en la raíz del proyecto, ejecuta primero en SQLite y luego contra una base PostgreSQL de pruebas (local o Neon de pruebas, ocultando la contraseña en el comando):
   ```powershell
   Get-Date
   python -m pytest -q
   $env:ZC_TEST_DATABASE_URL = "postgresql://..."  # sin mostrar la clave en la captura
   Clear-Host
   Get-Date; python -m pytest -q
   ```
2. Captura el resumen donde pasan todas las pruebas (incluyendo las 5 pruebas `@pytest.mark.postgres`, `0 skipped`) con **fecha visible**.

## 8. `08_github_actions_verde.png` — GitHub Actions en verde
1. Abre tu repositorio en GitHub -> pestaña **Actions**.
2. Selecciona la última corrida exitosa del workflow **CI ZonasCompartidas** y haz clic en el job `pruebas` para que se vean ambos pasos en verde: *Pasada 1 - Pytest en SQLite* y *Pasada 2 - Pytest contra PostgreSQL 17*.
3. Toma la captura con el hash del commit y la **fecha visible**.

## 9. `09_docker_compose_local.png` — Plan B local (`docker compose`) funcionando
1. Abre Docker Desktop en tu equipo.
2. Crea `.env` local a partir de `.env.example` con la clave pública generada por `python tools/emitir_token.py claves` y contraseñas locales.
3. Levanta y verifica:
   ```powershell
   docker compose up -d --build
   Get-Date; docker compose ps
   ```
4. Espera a que `postgres`, `reservas-service`, `parqueadero-service` y `bff-porteria` aparezcan `Up (healthy)` y toma la captura con **fecha visible**. Al terminar apaga con `docker compose down -v`.

## 10. `aceptacion_<fecha-hora>.txt` — Reporte automático de aceptación
1. Con los 3 servicios calientes en Render, ejecuta:
   ```powershell
   python tools/prueba_aceptacion.py --bff $BFF --reservas $RES --parqueadero $PAR
   ```
2. El script guardará automáticamente `evidencias/aceptacion_<YYYYMMDD-HHMMSS>.txt`. Verifica que todas las líneas aparezcan en `[PASS]`.

## 11. `sli_<fecha>.txt` — Reporte automático de medición SLI/SLO
1. Ejecuta:
   ```powershell
   python tools/medir_sli.py --bff $BFF --token $TOKEN --frio
   ```
2. El script guardará automáticamente `evidencias/sli_<YYYYMMDD>.txt`. Copia el porcentaje sin 5xx, el p95 y la fecha real a la sección 7.3 de `docs/documento_tecnico.md`.
