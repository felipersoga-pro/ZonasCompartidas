# Evidencias Requeridas — Parcial Final ZonasCompartidas

> **Regla obligatoria:** Todas las capturas de pantalla deben incluir **fecha y hora visible** (reloj del sistema o marca temporal del panel/terminal) y **nunca exponer secretos reales** (oculta o recorta contraseñas, cadenas `ZC_DATABASE_URL` y claves privadas).

## Lista de evidencias

| # | Evidencia | Archivo | Fecha y hora | Estado |
| :---: | :--- | :--- | :--- | :--- |
| 1 | Servicios activos en Render | `01_render_servicios_activos.png` | 4/12/2026 17:45 | Hecho |
| 2 | HTTPS desde ventana de incógnito | `02_https_incognito.png` | 4/12/2026 17:51 | Hecho |
| 3 | Panel sin token (401) y con token (200) | `03_panel_401_200.png` | 4/12/2026 17:54 | Hecho |
| 4 | Neon, base de reservas: tablas | `04_neon_reservas_tablas.png` | Sin reloj visible | Repetir con el reloj |
| 5 | Neon, base de reservas: datos | `05_neon_reservas_datos.png` | 4/12/2026 17:57 | Hecho |
| 6 | Neon, base de parqueadero: tablas | `06_neon_parqueadero_tablas.png` | 4/12/2026 17:59 | Hecho |
| 7 | Persistencia, antes | `07_persistencia_antes.png` | 4/12/2026 22:31 | Hecho |
| 8 | Reinicio del servicio en Render | `08_render_reinicio.png` | 4/12/2026 22:38 | Hecho |
| 9 | Persistencia, después | `09_persistencia_despues.png` | 4/12/2026 22:40 | Hecho |
| 10 | Logs del BFF con `trace_id` | `10_logs_bff_trace_id.png` | 4/12/2026 22:44 | Hecho |
| 11 | Mismo `trace_id` en reservas | `11_logs_reservas_mismo_trace_id.png` | 4/12/2026 22:51 | Hecho |
| 12 | Caos, antes | `12_caos_antes.png` | 5/12/2026 09:22 (terminal) | Hecho |
| 13 | Caos, parqueadero suspendido en Render | `13_caos_render_suspendido.png` | 5/12/2026 14:26 | Hecho |
| 14 | Caos, 200 degradado | `14_caos_parqueadero_degradado.png` | 5/12/2026 14:32 | Hecho |
| 15 | Caos, breaker en OPEN | `15_caos_breaker.png` | 5/12/2026 14:33 | Hecho |
| 16 | Caos, recuperación | `16_caos_reanudado.png` | 5/12/2026 14:41 | Hecho |
| 17 | Caos, reservas suspendido en Render | `17a_caos_render_reservas_suspendido.png` | 5/12/2026 14:51 | Hecho |
| 18 | Caos, 503 con la fuente crítica caída | `17_caos_reservas_503.png` | 5/12/2026 14:52 | Hecho |
| 19 | Caos, restablecimiento total | `17b_caos_restablecido.png` | 5/12/2026 14:54 | Hecho |
| 20 | Pruebas de aceptación automáticas | `aceptacion_20261203-162614.txt` | 3/12/2026 16:26 | Hecho (19 en PASS) |
| 21 | Medición del SLI | `sli_20261204.txt` | 4/12/2026 | Hecho |
| 22 | `pytest` con SQLite | `18_pytest_sqlite.png` | PENDIENTE | Por capturar |
| 23 | `pytest` con PostgreSQL | `19_pytest_postgresql.png` | PENDIENTE | Por capturar |
| 24 | GitHub Actions en verde | `20_github_actions_verde.png` | PENDIENTE | Por capturar |
| 25 | Plan B local con `docker compose` | `21_compose_ps.png` | PENDIENTE | Por capturar |

---

*Nota: las evidencias por capturar tienen la fecha en PENDIENTE hasta que existan los archivos en `evidencias/`. Antes de ejecutar `python tools/verificar_entrega.py`, reemplaza cada uno por la fecha real de la captura.*
