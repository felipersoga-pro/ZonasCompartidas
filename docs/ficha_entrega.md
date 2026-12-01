# Ficha de Entrega — Parcial Final (Anexo A)

> **Nombre obligatorio del paquete ZIP:** `PF_G##_Apellido1_Apellido2.zip`  
> *(Ejemplo: `PF_G01_Rivera_Sogamoso.zip`, reemplazando `##` por el número de grupo a dos dígitos y los apellidos del estudiante).*
>
> **NOTA DE SEGURIDAD IMPORTANTE:** **El token de demostración NO se guarda en el repositorio** ni en ningún archivo dentro del ZIP. Si el docente requiere un token de prueba durante la sustentación, se genera localmente con `python tools/emitir_token.py token ...` usando `.claves/privada.pem` (excluida en `.gitignore`).

---

## Datos generales

| Campo | Valor |
| :--- | :--- |
| **Asignatura** | Fundamentos de Arquitectura de Software — Politécnico Internacional |
| **Proyecto** | ZonasCompartidas |
| **Número de grupo (`G##`)** | PENDIENTE |
| **Estudiante (Apellidos y Nombres)** | Andrés Felipe Rivera Sogamoso |
| **Nombre del archivo ZIP** | PENDIENTE (`PF_G##_Apellido1_Apellido2.zip`) |
| **Fecha de entrega** | PENDIENTE |

## Enlaces del despliegue en la nube

| Recurso | URL / Identificador |
| :--- | :--- |
| **Repositorio en GitHub** | PENDIENTE |
| **Etiqueta de entrega (`git tag`)** | `entrega-final` (PENDIENTE crear tras completar evidencias) |
| **URL pública BFF (`bff-porteria`)** | PENDIENTE |
| **URL pública `reservas-service`** | PENDIENTE |
| **URL pública `parqueadero-service`** | PENDIENTE |
| **Enlace a última corrida verde en GitHub Actions** | PENDIENTE |

## Verificación de contenido del paquete ZIP

- [ ] `docs/ficha_entrega.md` diligenciada (sin `PENDIENTE`)
- [ ] `docs/documento_tecnico.pdf` exportado desde la versión final de `docs/documento_tecnico.md`
- [ ] `docs/declaracion_herramientas.md` diligenciada y firmada
- [ ] Carpeta `evidencias/` completa con capturas con fecha visible, `aceptacion_*.txt` y `sli_*.txt`
- [ ] Copia del repositorio generada desde la etiqueta `entrega-final` (`git archive`)
- [ ] Ejecución exitosa de `python tools/verificar_entrega.py` sin errores ni secretos en historial git
