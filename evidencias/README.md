# Evidencias Requeridas — Parcial Final ZonasCompartidas

> **Regla obligatoria:** Todas las capturas de pantalla deben incluir **fecha y hora visible** (reloj del sistema o marca temporal del panel/terminal) y **nunca exponer secretos reales** (oculta o recorta contraseñas, cadenas `ZC_DATABASE_URL` y claves privadas).

## Lista de evidencias exigidas

| # | Evidencia exigida | Archivo sugerido | Requisitos clave | Estado |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Servicios activos en Render (`reservas-service`, `parqueadero-service`, `bff-porteria`) | `01_render_servicios_activos.png` | Estado *Live* en los 3 servicios, URL HTTPS y **fecha visible**. | PENDIENTE |
| 2 | Bases de Neon con sus tablas y roles separados | `02_neon_bases_y_tablas.png` | Mostrar `zonas_reservas` (`zonas`, `reservas`, `pagos`) y `zonas_parqueadero` (`visitantes`, `ingresos_parqueadero`, `pagos_parqueadero`, `config`), sin exponer contraseñas, con **fecha visible**. | PENDIENTE |
| 3 | Logs JSON en Render con `trace_id` correlacionado | `03_render_logs_trace_id.png` | Mismo `trace_id` apareciendo en `bff-porteria` y al menos un servicio core, con placas/teléfonos enmascarados y **fecha visible**. | PENDIENTE |
| 4 | Experimento de caos — Antes (normal) | `04_caos_antes.png` | Respuesta `200 OK` de `/v1/panel` con `degradado: false` y **fecha visible**. | PENDIENTE |
| 5 | Experimento de caos — Durante (parqueadero caído y reservas caído) | `05_caos_durante_degradado.png` | Respuesta `200 OK` con `X-Degradado: parqueadero` y `parqueadero: null` (y/o `503` con reservas suspendido), con **fecha visible**. | PENDIENTE |
| 6 | Experimento de caos — Después (recuperado) | `06_caos_despues_recuperado.png` | Respuesta `200 OK` con `degradado: false` tras reactivar el servicio y **fecha visible**. | PENDIENTE |
| 7 | Ejecución de `pytest` en SQLite y en PostgreSQL | `07_pytest_sqlite_y_postgres.png` | Terminal ejecutando `python -m pytest -q` (SQLite) y con `ZC_TEST_DATABASE_URL` (PostgreSQL, 0 skipped) con **fecha visible**. | PENDIENTE |
| 8 | GitHub Actions en verde | `08_github_actions_verde.png` | Workflow `CI ZonasCompartidas` exitoso en ambas pasadas (SQLite y PostgreSQL 17) con **fecha visible**. | PENDIENTE |
| 9 | Plan B local (`docker compose`) funcionando | `09_docker_compose_local.png` | `docker compose ps` mostrando `postgres` y los 3 servicios *healthy* con **fecha visible**. | PENDIENTE |
| 10 | Reporte automático de pruebas de aceptación | `aceptacion_<fecha-hora>.txt` | Generado por `python tools/prueba_aceptacion.py --bff ... --reservas ... --parqueadero ...`. | PENDIENTE |
| 11 | Reporte automático de medición SLI/SLO | `sli_<fecha>.txt` | Generado por `python tools/medir_sli.py --bff ... --token ... --frio`. | PENDIENTE |

---

*Nota: Reemplaza cada `PENDIENTE` por la fecha real de captura y verifica que los archivos existan en `evidencias/` antes de ejecutar `python tools/verificar_entrega.py`.*
