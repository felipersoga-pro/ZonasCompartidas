"""Pruebas de integración contra PostgreSQL real (requieren ZC_TEST_DATABASE_URL)."""
import asyncio
from datetime import datetime, timedelta
import os
import uuid
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient

import parqueadero_service.main as p_main
import reservas_service.main as r_main
from parqueadero_service.main import app as parqueadero_app
from reservas_service.main import app as reservas_app
from tools.emitir_token import emitir_token
from tests.conftest import RSA_PRIVADA_TEST

TZ_BOGOTA = ZoneInfo("America/Bogota")
PG_URL = os.getenv("ZC_TEST_DATABASE_URL", "")

pytestmark = [
    pytest.mark.postgres,
    pytest.mark.skipif(not PG_URL, reason="ZC_TEST_DATABASE_URL no configurada (PostgreSQL no disponible aquí)"),
]


def _token(sub="pg-user", rol="residente", scopes="reservas:leer reservas:escribir", apto="101"):
    return emitir_token(
        sub=sub,
        rol=rol,
        scopes=scopes,
        privada_pem=RSA_PRIVADA_TEST,
        apto=apto,
        iss="zonas.local",
        aud="zonas-api",
    )


@pytest.mark.asyncio
async def test_pg_datos_sobreviven_reinicio_lifespan(monkeypatch):
    """PostgreSQL: Los datos creados sobreviven al cierre y reinicio completo del lifespan."""
    monkeypatch.setenv("ZC_DATABASE_URL", PG_URL)
    tok_admin = _token(sub=f"admin-{uuid.uuid4().hex[:6]}", rol="administrador", scopes="zonas:admin reservas:leer")
    hdrs = {"Authorization": f"Bearer {tok_admin}"}
    nombre_unico = f"ZonaPG-{uuid.uuid4().hex[:8]}"

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_ready = await client.get("/health/ready")
            assert r_ready.status_code == 200

            r_crear = await client.post(
                "/v1/zonas",
                headers=hdrs,
                json={"nombre": nombre_unico, "franjas": ["10:00 - 12:00"], "aforo": 15, "tarifa": 0},
            )
            assert r_crear.status_code == 201
            zid = r_crear.json()["id"]

    # Reiniciar lifespan y comprobar persistencia
    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_list = await client.get("/v1/zonas", headers=hdrs)
            assert r_list.status_code == 200
            nombres = [z["nombre"] for z in r_list.json()]
            assert nombre_unico in nombres

            # Limpiar recurso creado
            r_del = await client.delete(f"/v1/zonas/{zid}", headers=hdrs)
            assert r_del.status_code == 204


@pytest.mark.asyncio
async def test_pg_duplicado_franja_da_409(monkeypatch):
    """PostgreSQL: Un duplicado de franja retorna 409 por la restricción real UNIQUE(slot_key)."""
    monkeypatch.setenv("ZC_DATABASE_URL", PG_URL)
    tok_admin = _token(sub="admin-pg", rol="administrador", scopes="zonas:admin reservas:leer")
    nombre_unico = f"CanchaPG-{uuid.uuid4().hex[:8]}"
    fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=10)).strftime("%Y-%m-%d")

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_zona = await client.post(
                "/v1/zonas",
                headers={"Authorization": f"Bearer {tok_admin}"},
                json={"nombre": nombre_unico, "franjas": ["16:00 - 18:00"], "aforo": 10, "tarifa": 10000},
            )
            assert r_zona.status_code == 201
            zid = r_zona.json()["id"]

            tok1 = _token(sub=f"u1-{uuid.uuid4().hex[:6]}", scopes="reservas:escribir", apto=f"A{uuid.uuid4().hex[:4]}")
            tok2 = _token(sub=f"u2-{uuid.uuid4().hex[:6]}", scopes="reservas:escribir", apto=f"B{uuid.uuid4().hex[:4]}")

            resp1, resp2 = await asyncio.gather(
                client.post(
                    "/v1/reservas",
                    headers={"Authorization": f"Bearer {tok1}"},
                    json={"zona_id": zid, "fecha": fecha_futura, "franja": "16:00 - 18:00", "invitados": 3},
                ),
                client.post(
                    "/v1/reservas",
                    headers={"Authorization": f"Bearer {tok2}"},
                    json={"zona_id": zid, "fecha": fecha_futura, "franja": "16:00 - 18:00", "invitados": 3},
                ),
            )
            assert sorted([resp1.status_code, resp2.status_code]) == [201, 409]


@pytest.mark.asyncio
async def test_pg_ready_503_con_cadena_erronea(monkeypatch):
    """PostgreSQL: /health/ready responde 503 con una cadena errónea y /health/live siempre 200."""
    monkeypatch.setenv("ZC_DATABASE_URL", "postgresql://usuario_malo:clave_mala@127.0.0.1:1/base_inexistente")

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            assert (await client.get("/health/live")).status_code == 200
            assert (await client.get("/health/ready")).status_code == 503

    async with p_main.lifespan(parqueadero_app):
        async with AsyncClient(transport=ASGITransport(app=parqueadero_app), base_url="http://test") as client:
            assert (await client.get("/health/live")).status_code == 200
            assert (await client.get("/health/ready")).status_code == 503
