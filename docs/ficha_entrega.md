# Ficha de Entrega — Parcial Final (Anexo A)

> **NOTA DE SEGURIDAD:** Por seguridad del repositorio público en GitHub, el **token de demostración para el docente** (vigente hasta el 31 de diciembre de 2026) no se versiona en Git; se adjunta exclusivamente en la copia PDF de esta ficha incluida dentro del paquete ZIP de entrega.

---

## Datos generales (Anexo A)

| Campo | Valor |
| :--- | :--- |
| **Asignatura** | Fundamentos de Arquitectura (código 1419) — Ciclo VIII — Politécnico Internacional I.E.S. |
| **Docente** | Edgar Humberto Angel Millán |
| **Modalidad / Número de grupo** | Individual (`G00` — sin grupo) |
| **Integrante (Nombres, documento, correo)** | Andrés Felipe Rivera Sogamoso (entrega individual) |
| **Nombre del proyecto y dominio** | ZonasCompartidas — Gestión de reservas de zonas comunes y control de parqueadero de visitantes |
| **Nombre del archivo ZIP** | `PF_G00_Rivera_Sogamoso.zip` |
| **Fecha y hora de entrega** | 7 de diciembre de 2026 |

---

## Enlaces y arquitectura desplegada en la nube

| Recurso | URL / Identificador |
| :--- | :--- |
| **URL pública del BFF (punto de entrada)** | `https://bff-porteria.onrender.com` |
| **URL pública `reservas-service` (Core)** | `https://reservas-service-qak0.onrender.com` |
| **URL pública `parqueadero-service` (Core)** | `https://parqueadero-service.onrender.com` |
| **Repositorio en GitHub (público)** | `https://github.com/felipersoga-pro/ZonasCompartidas` |
| **Etiqueta de entrega (`git tag`)** | `entrega-final` |
| **Plataforma de alojamiento** | Render (Web Services HTTPS · Python 3.13 · Región Virginia) |
| **Proveedor y bases de datos (Core)** | Neon PostgreSQL 17 gestionado: proyecto `ZC-reservas` (base `zonas_reservas`) y proyecto `ZC-parqueadero` (base `zonas_parqueadero`) |
| **Integración continua (GitHub Actions)** | `https://github.com/felipersoga-pro/ZonasCompartidas/actions` |
| **Token de demostración para el docente** | Vigente hasta el 31/12/2026 — adjunto en la ficha PDF dentro del ZIP (excluido de Git) |

---

## Verificación de contenido del paquete ZIP

- [x] `docs/ficha_entrega.md` diligenciada (sin marcas pendientes ni credenciales expuestas)
- [x] `docs/documento_tecnico.pdf` exportado desde la versión final de `docs/documento_tecnico.md` (máx. 15 páginas)
- [x] `docs/declaracion_herramientas.pdf` diligenciada y firmada
- [x] Carpeta `evidencias/` completa con capturas con fecha visible, `aceptacion_*.txt` y `sli_*.txt`
- [x] Copia del repositorio generada desde la etiqueta `entrega-final` (sin `.env`, `.claves/` ni `.venv/`)
- [x] Ejecución exitosa de `python tools/verificar_entrega.py` sin errores ni secretos en historial git