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


@pytest.mark.asyncio
async def test_pg_zona_horaria_aware_persiste_y_compara(monkeypatch):
    """PostgreSQL: DateTime(timezone=True) retorna datetimes aware comparables sin TypeError naive/aware."""
    from datetime import timezone
    from reservas_service.modelos import Reserva

    monkeypatch.setenv("ZC_DATABASE_URL", PG_URL)
    tok_admin = _token(sub="admin-tz", rol="administrador", scopes="zonas:admin reservas:leer")
    nombre_unico = f"ZonaTZ-{uuid.uuid4().hex[:8]}"
    fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=12)).strftime("%Y-%m-%d")

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_z = await client.post(
                "/v1/zonas",
                headers={"Authorization": f"Bearer {tok_admin}"},
                json={"nombre": nombre_unico, "franjas": ["15:00 - 17:00"], "aforo": 10, "tarifa": 15000},
            )
            assert r_z.status_code == 201
            zid = r_z.json()["id"]

            tok_u = _token(sub=f"utz-{uuid.uuid4().hex[:6]}", scopes="reservas:escribir", apto=f"T{uuid.uuid4().hex[:4]}")
            r_res = await client.post(
                "/v1/reservas",
                headers={"Authorization": f"Bearer {tok_u}"},
                json={"zona_id": zid, "fecha": fecha_futura, "franja": "15:00 - 17:00", "invitados": 2},
            )
            assert r_res.status_code == 201
            rid = r_res.json()["id"]

        async with r_main.get_db().sesion() as session:
            fila = await session.get(Reserva, rid)
            assert fila is not None
            assert fila.creada.tzinfo is not None
            assert fila.expira_en is not None and fila.expira_en.tzinfo is not None
            assert fila.expira_en > datetime.now(timezone.utc)
            assert fila.expira_en > r_main.now_bogota()


@pytest.mark.asyncio
async def test_pg_concurrencia_dos_sesiones_misma_franja(monkeypatch):
    """PostgreSQL: Dos sesiones ORM independientes insertando el mismo slot_key producen 1 éxito y 1 IntegrityError con rollback."""
    from sqlalchemy.exc import IntegrityError
    from reservas_service.modelos import Reserva, Zona

    monkeypatch.setenv("ZC_DATABASE_URL", PG_URL)
    nombre_unico = f"Conc2Ses-{uuid.uuid4().hex[:8]}"
    fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=15)).strftime("%Y-%m-%d")

    async with r_main.lifespan(reservas_app):
        gestor = r_main.get_db()
        async with gestor.sesion() as s_init:
            z = Zona(
                nombre=nombre_unico,
                franjas='["11:00 - 13:00"]',
                aforo=10,
                tarifa=0,
                deposito=0,
                max_reservas_mes=4,
                cancelacion_horas=24,
                activa=True,
                creada_en=r_main.now_bogota(),
            )
            s_init.add(z)
            await s_init.commit()
            await s_init.refresh(z)
            zid = z.id

        slot_comun = f"{zid}|{fecha_futura}|11:00 - 13:00"

        async def intentar_insertar(usuario: str) -> str:
            async with gestor.sesion() as sesion:
                sesion.add(
                    Reserva(
                        zona_id=zid,
                        zona_nombre=nombre_unico,
                        residente_id=usuario,
                        residente_nombre=usuario,
                        apartamento_id="101",
                        apartamento="101",
                        fecha=fecha_futura,
                        franja="11:00 - 13:00",
                        invitados=2,
                        monto_alquiler=0,
                        monto_deposito=0,
                        total=0,
                        estado="confirmada",
                        activa=True,
                        slot_key=slot_comun,
                        creada=r_main.now_bogota(),
                    )
                )
                try:
                    await sesion.commit()
                    return "ok"
                except IntegrityError:
                    await sesion.rollback()
                    return "duplicado"

        resultados = await asyncio.gather(
            intentar_insertar(f"s1-{uuid.uuid4().hex[:6]}"),
            intentar_insertar(f"s2-{uuid.uuid4().hex[:6]}"),
        )
        assert sorted(resultados) == ["duplicado", "ok"]
