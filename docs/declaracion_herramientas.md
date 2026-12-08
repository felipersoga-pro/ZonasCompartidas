# Declaración de Uso de Herramientas de Inteligencia Artificial

**Asignatura:** Fundamentos de Arquitectura de Software — Politécnico Internacional  
**Proyecto:** ZonasCompartidas (Parcial Final — Despliegue en la Nube)  
**Estudiante:** Andrés Felipe Rivera Sogamoso  
**Grupo:** Individual (`G00` — sin grupo)  
**Fecha:** 7 de diciembre de 2026  

---

## 1. Herramientas de IA utilizadas y propósito

| Herramienta | Proveedor / Modelo exacto | Uso realizado en el proyecto |
| :--- | :--- | :--- |
| **Claude** | Anthropic — Claude Sonnet 5.5 | Análisis de requisitos, diseño inicial de diagramas, primera versión del proyecto y redacción base de documentación técnica. |
| **Antigravity** | Google — Antigravity v2.36.0 | Asistencia en refactorización a microservicios en la nube (SQLAlchemy async/PostgreSQL, RS256, resiliencia en BFF, despliegue Render/CI) y correcciones técnicas. |
| **Gemini** | Google — Gemini | Apoyo en revisión final de documentación técnica, verificación de checklist de entrega y depuración de comandos de despliegue y cierre. |

## 2. Trabajo propio del estudiante

> Tomé directamente las decisiones de diseño y arquitectura del dominio ZonasCompartidas, creé las cuentas y configuré los proyectos de bases de datos PostgreSQL en Neon (`ZC-reservas` y `ZC-parqueadero`) y los tres servicios web en Render (`bff-porteria`, `reservas-service` y `parqueadero-service`), gestioné de forma segura las variables de entorno y el par de claves RS256, ejecuté las pruebas automatizadas con SQLite y PostgreSQL real, realicé las mediciones de SLI/SLO y el experimento de caos en vivo, tomé y organicé todas las capturas de evidencia con fecha visible, e inspeccioné manualmente el código fuente de los servicios (`db.py`, `seguridad.py`, `resiliencia.py` y `bff_porteria/main.py`).

## 3. Verificación y responsabilidad académica

- [x] **Inspección manual:** Confirmo que inspeccioné personalmente el código fuente (`db.py`, `seguridad.py`, `resiliencia.py` y `bff_porteria/main.py`), las pruebas automatizadas, la configuración de Render/Neon/GitHub Actions y el documento técnico, y que asumo plena responsabilidad por el funcionamiento del sistema y su sustentación oral individual.
- [x] **Cero secretos:** Confirmo que el repositorio y el paquete de entrega no contienen contraseñas reales, cadenas de conexión con credenciales, claves privadas (`.claves/`) ni tokens de demostración.

---

**Firma del estudiante:** *Andrés Felipe Rivera Sogamoso (Firmado digitalmente)*  
**Nombre completo:** Andrés Felipe Rivera Sogamoso  
**Modalidad:** Individual (`G00`)  
**Fecha:** 7 de diciembre de 2026