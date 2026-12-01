"""Pruebas de aceptación contra URLs públicas y generación de evidencia en evidencias/."""
import argparse
from datetime import datetime, timedelta
from pathlib import Path
import sys
import time
from typing import List, Tuple
import uuid
from zoneinfo import ZoneInfo

import httpx
import jwt

_RAIZ = str(Path(__file__).resolve().parent.parent)
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

from tools.emitir_token import emitir_token

TZ_BOGOTA = ZoneInfo("America/Bogota")


def _token_alg_none(iss: str, aud: str) -> str:
    ahora = int(time.time())
    payload = {
        "iss": iss,
        "aud": aud,
        "sub": "atacante-none",
        "rol": "administrador",
        "scope": "panel:leer reservas:leer reservas:escribir zonas:admin parqueadero:operar",
        "apto": "101",
        "iat": ahora,
        "nbf": ahora,
        "exp": ahora + 600,
    }
    return jwt.encode(payload, key="", algorithm="none", headers={"alg": "none"})


def ejecutar_aceptacion(
    bff_url: str,
    reservas_url: str,
    parqueadero_url: str,
    privada_path: Path,
    iss: str,
    aud: str,
) -> Tuple[bool, List[str]]:
    if not privada_path.exists():
        raise SystemExit(f"No se encontró la clave privada en {privada_path}")
    priv_pem = privada_path.read_text(encoding="utf-8")

    bff = bff_url.rstrip("/")
    res = reservas_url.rstrip("/")
    par = parqueadero_url.rstrip("/")

    resultados: List[str] = []
    fallos = 0

    def registrar(nombre: str, ok: bool, detalle: str) -> None:
        nonlocal fallos
        estado = "PASS" if ok else "FAIL"
        if not ok:
            fallos += 1
        linea = f"[{estado}] {nombre}: {detalle}"
        print(linea)
        resultados.append(linea)

    # 1. Verificación HTTPS
    for nombre, u in (("BFF", bff), ("Reservas", res), ("Parqueadero", par)):
        registrar(f"HTTPS {nombre}", u.startswith("https://"), f"url={u}")

    tok_panel = emitir_token(
        sub="aceptacion-portero",
        scopes="panel:leer reservas:leer parqueadero:operar",
        privada_pem=priv_pem,
        apto="porteria",
        rol="portero",
        iss=iss,
        aud=aud,
        exp_segundos=900,
    )
    tok_admin = emitir_token(
        sub="aceptacion-admin",
        scopes="zonas:admin reservas:leer reservas:escribir",
        privada_pem=priv_pem,
        apto="admin",
        rol="administrador",
        iss=iss,
        aud=aud,
        exp_segundos=900,
    )
    tok_user_a = emitir_token(
        sub=f"aceptacion-a-{uuid.uuid4().hex[:6]}",
        scopes="reservas:leer reservas:escribir",
        privada_pem=priv_pem,
        apto="A101",
        iss=iss,
        aud=aud,
        exp_segundos=900,
    )
    tok_user_b = emitir_token(
        sub=f"aceptacion-b-{uuid.uuid4().hex[:6]}",
        scopes="reservas:leer reservas:escribir",
        privada_pem=priv_pem,
        apto="B202",
        iss=iss,
        aud=aud,
        exp_segundos=900,
    )
    tok_sin_scope = emitir_token(
        sub="aceptacion-sin-scope",
        scopes="reservas:leer",
        privada_pem=priv_pem,
        apto="101",
        rol="administrador",
        iss=iss,
        aud=aud,
        exp_segundos=900,
    )
    tok_aud_ajena = emitir_token(
        sub="atacante-aud",
        scopes="panel:leer",
        privada_pem=priv_pem,
        iss=iss,
        aud="audiencia-ajena",
        exp_segundos=900,
    )
    tok_iss_ajeno = emitir_token(
        sub="atacante-iss",
        scopes="panel:leer",
        privada_pem=priv_pem,
        iss="emisor-ajeno.local",
        aud=aud,
        exp_segundos=900,
    )
    tok_vencido = emitir_token(
        sub="atacante-exp",
        scopes="panel:leer",
        privada_pem=priv_pem,
        iss=iss,
        aud=aud,
        exp_segundos=-120,
    )
    tok_none = _token_alg_none(iss, aud)

    with httpx.Client(timeout=60.0) as client:
        # 2. Health live y ready
        for nombre, base, paths in (
            ("BFF", bff, ("/health/live",)),
            ("Reservas", res, ("/health/live", "/health/ready")),
            ("Parqueadero", par, ("/health/live", "/health/ready")),
        ):
            for p in paths:
                r = client.get(f"{base}{p}")
                registrar(f"Health {nombre} {p}", r.status_code == 200, f"HTTP {r.status_code}")

        # 3-7. Ataques de autenticación -> 401
        r = client.get(f"{bff}/v1/panel")
        registrar("Sin token (401)", r.status_code == 401, f"HTTP {r.status_code}")

        r = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_none}"})
        registrar("alg none (401)", r.status_code == 401, f"HTTP {r.status_code}")

        r = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_aud_ajena}"})
        registrar("Audiencia ajena (401)", r.status_code == 401, f"HTTP {r.status_code}")

        r = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_iss_ajeno}"})
        registrar("Emisor ajeno (401)", r.status_code == 401, f"HTTP {r.status_code}")

        r = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_vencido}"})
        registrar("Token vencido (401)", r.status_code == 401, f"HTTP {r.status_code}")

        # 8. Sin scope -> 403
        r = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_sin_scope}"})
        registrar("Sin scope (403)", r.status_code == 403, f"HTTP {r.status_code}")

        # 9-12. Pruebas funcionales y de dominio contra Reservas
        nombre_zona = f"Aceptacion-{uuid.uuid4().hex[:8]}"
        r_zona = client.post(
            f"{res}/v1/zonas",
            headers={"Authorization": f"Bearer {tok_admin}"},
            json={"nombre": nombre_zona, "franjas": ["18:00 - 20:00"], "aforo": 10, "tarifa": 0},
        )
        zid = r_zona.json().get("id") if r_zona.status_code == 201 else None
        registrar("Crear zona prueba (201)", r_zona.status_code == 201, f"HTTP {r_zona.status_code} id={zid}")

        # Duplicado -> 409
        r_dup = client.post(
            f"{res}/v1/zonas",
            headers={"Authorization": f"Bearer {tok_admin}"},
            json={"nombre": nombre_zona, "franjas": ["18:00 - 20:00"], "aforo": 10, "tarifa": 0},
        )
        registrar("Duplicado zona (409)", r_dup.status_code == 409, f"HTTP {r_dup.status_code}")

        # Cuerpo inválido -> 422
        r_inv = client.post(
            f"{res}/v1/zonas",
            headers={"Authorization": f"Bearer {tok_admin}"},
            json={"nombre": "A", "franjas": [], "aforo": 0},
        )
        registrar("Cuerpo inválido (422)", r_inv.status_code == 422, f"HTTP {r_inv.status_code}")

        # ID inexistente -> 404
        r_404 = client.patch(
            f"{res}/v1/zonas/99999999",
            headers={"Authorization": f"Bearer {tok_admin}"},
            json={"aforo": 15},
        )
        registrar("ID inexistente (404)", r_404.status_code == 404, f"HTTP {r_404.status_code}")

        # Recurso ajeno (BOLA) -> 404
        if zid is not None:
            fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=7)).strftime("%Y-%m-%d")
            r_res_a = client.post(
                f"{res}/v1/reservas",
                headers={"Authorization": f"Bearer {tok_user_a}"},
                json={"zona_id": zid, "fecha": fecha_futura, "franja": "18:00 - 20:00", "invitados": 2},
            )
            rid = r_res_a.json().get("id") if r_res_a.status_code == 201 else None
            if rid is not None:
                r_bola = client.post(
                    f"{res}/v1/reservas/{rid}/cancelar",
                    headers={"Authorization": f"Bearer {tok_user_b}"},
                )
                registrar("Recurso ajeno BOLA (404)", r_bola.status_code == 404, f"HTTP {r_bola.status_code}")
                # Limpiar reserva propia
                client.post(f"{res}/v1/reservas/{rid}/cancelar", headers={"Authorization": f"Bearer {tok_user_a}"})
            else:
                registrar("Recurso ajeno BOLA (404)", False, f"No se pudo crear reserva base (HTTP {r_res_a.status_code})")
        else:
            registrar("Recurso ajeno BOLA (404)", False, "No se pudo crear zona base")

        # 13. /v1/panel con token válido -> 200
        r_panel = client.get(f"{bff}/v1/panel", headers={"Authorization": f"Bearer {tok_panel}"})
        registrar("GET /v1/panel con token válido (200)", r_panel.status_code == 200, f"HTTP {r_panel.status_code}")

    return fallos == 0, resultados


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta pruebas de aceptación sobre las URLs públicas")
    parser.add_argument("--bff", required=True, help="URL pública del BFF")
    parser.add_argument("--reservas", required=True, help="URL pública de reservas_service")
    parser.add_argument("--parqueadero", required=True, help="URL pública de parqueadero_service")
    parser.add_argument("--privada", default=".claves/privada.pem", help="Clave privada RSA para emitir tokens")
    parser.add_argument("--iss", default="zonas.local", help="Issuer esperado")
    parser.add_argument("--aud", default="zonas-api", help="Audience esperada")
    args = parser.parse_args()

    ahora = datetime.now(TZ_BOGOTA)
    stamp = ahora.strftime("%Y%m%d-%H%M%S")
    ok, lineas = ejecutar_aceptacion(
        bff_url=args.bff,
        reservas_url=args.reservas,
        parqueadero_url=args.parqueadero,
        privada_path=Path(args.privada),
        iss=args.iss,
        aud=args.aud,
    )

    evidencias_dir = Path("evidencias")
    evidencias_dir.mkdir(parents=True, exist_ok=True)
    salida = evidencias_dir / f"aceptacion_{stamp}.txt"
    encabezado = [
        f"Prueba de Aceptación ZonasCompartidas - {ahora.isoformat()}",
        f"BFF: {args.bff}",
        f"Reservas: {args.reservas}",
        f"Parqueadero: {args.parqueadero}",
        f"Resultado global: {'EXITOSO' if ok else 'CON FALLOS'}",
        "-" * 70,
    ]
    salida.write_text("\n".join(encabezado + lineas) + "\n", encoding="utf-8")
    print(f"\nEvidencia escrita en: {salida}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
