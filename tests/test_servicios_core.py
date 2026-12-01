"""Pruebas de reservas_service y parqueadero_service (ORM async, /v1, CRUD, concurrencia, F3, 503)."""
import asyncio
from datetime import datetime, timedelta
import uuid
from zoneinfo import ZoneInfo

import pytest
from httpx import ASGITransport, AsyncClient

import parqueadero_service.main as p_main
import reservas_service.main as r_main
from parqueadero_service.main import app as parqueadero_app
from reservas_service.main import app as reservas_app
from reservas_service.modelos import Reserva, Zona
from tools.emitir_token import emitir_token
from tests.conftest import RSA_PRIVADA_TEST

TZ_BOGOTA = ZoneInfo("America/Bogota")


def token_con(sub="user1", rol="residente", scopes="reservas:leer reservas:escribir", apto="101"):
    return emitir_token(
        sub=sub,
        rol=rol,
        scopes=scopes,
        privada_pem=RSA_PRIVADA_TEST,
        apto=apto,
        iss="zonas.local",
        aud="zonas-api",
    )


def _sqlite_url(tmp_path, nombre: str) -> str:
    return f"sqlite+aiosqlite:///{(tmp_path / nombre).as_posix()}"


# ==================== C2: X-Instancia cabecera ====================
@pytest.mark.asyncio
async def test_c2_cabecera_x_instancia():
    """C2: reservas_service responde con cabecera X-Instancia."""
    transport = ASGITransport(app=reservas_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/health/live")
        assert resp.status_code == 200
        assert "X-Instancia" in resp.headers


# ==================== Lifespan idempotente + CRUD completo (POST/GET/PATCH/DELETE, 409, 422, 404) ====================
@pytest.mark.asyncio
async def test_zonas_crud_patch_delete_y_siembra_idempotente(tmp_path, monkeypatch):
    """Fase 1: Siembra idempotente al reiniciar lifespan, PATCH y DELETE de zonas, 409, 422 y 404."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "reservas_crud.db"))
    tok_admin = token_con(sub="admin", rol="administrador", scopes="zonas:admin reservas:leer")
    hdrs = {"Authorization": f"Bearer {tok_admin}"}

    # Primer arranque: crea tablas y siembra zonas iniciales
    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_list1 = await client.get("/v1/zonas", headers=hdrs)
            assert r_list1.status_code == 200
            iniciales = len(r_list1.json())
            assert iniciales >= 2

            # POST 201
            nombre = f"Piscina-{uuid.uuid4().hex[:6]}"
            r_crear = await client.post(
                "/v1/zonas",
                headers=hdrs,
                json={"nombre": nombre, "franjas": ["09:00 - 11:00"], "aforo": 12, "tarifa": 15000},
            )
            assert r_crear.status_code == 201
            zid = r_crear.json()["id"]

            # Duplicado -> 409 (IntegrityError, nunca 500)
            r_dup = await client.post(
                "/v1/zonas",
                headers=hdrs,
                json={"nombre": nombre, "franjas": ["09:00 - 11:00"], "aforo": 12},
            )
            assert r_dup.status_code == 409

            # Cuerpo inválido -> 422
            r_inv = await client.post(
                "/v1/zonas",
                headers=hdrs,
                json={"nombre": "X", "franjas": [], "aforo": 0},
            )
            assert r_inv.status_code == 422

            # PATCH 200 y 404
            r_patch = await client.patch(f"/v1/zonas/{zid}", headers=hdrs, json={"aforo": 25})
            assert r_patch.status_code == 200
            assert r_patch.json()["aforo"] == 25

            r_patch_404 = await client.patch("/v1/zonas/999999", headers=hdrs, json={"aforo": 10})
            assert r_patch_404.status_code == 404

    # Segundo arranque: datos sobreviven y siembra NO duplica
    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_list2 = await client.get("/v1/zonas", headers=hdrs)
            assert r_list2.status_code == 200
            assert len(r_list2.json()) == iniciales + 1

            # DELETE 204 y luego 404
            r_del = await client.delete(f"/v1/zonas/{zid}", headers=hdrs)
            assert r_del.status_code == 204
            r_del_404 = await client.delete(f"/v1/zonas/{zid}", headers=hdrs)
            assert r_del_404.status_code == 404


# ==================== Concurrencia de franja única y claim apto ====================
@pytest.mark.asyncio
async def test_reservas_concurrencia_franja_unica(tmp_path, monkeypatch):
    """Concurrencia: Dos reservas simultáneas para la misma franja -> una 201 y una 409."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "reservas_concurrencia.db"))

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            tok_admin = token_con(sub="admin", rol="administrador", scopes="zonas:admin reservas:leer")
            resp_zona = await client.post(
                "/v1/zonas",
                headers={"Authorization": f"Bearer {tok_admin}"},
                json={
                    "nombre": f"Cancha-{uuid.uuid4().hex[:6]}",
                    "franjas": ["20:00 - 21:00"],
                    "aforo": 10,
                    "tarifa": 20000,
                    "deposito": 10000,
                },
            )
            assert resp_zona.status_code == 201
            zid = resp_zona.json()["id"]

            fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=5)).strftime("%Y-%m-%d")
            tok_u1 = token_con(sub="user1", scopes="reservas:escribir", apto="101")
            tok_u2 = token_con(sub="user2", scopes="reservas:escribir", apto="202")

            req1 = client.post(
                "/v1/reservas",
                headers={"Authorization": f"Bearer {tok_u1}"},
                json={"zona_id": zid, "fecha": fecha_futura, "franja": "20:00 - 21:00", "invitados": 5},
            )
            req2 = client.post(
                "/v1/reservas",
                headers={"Authorization": f"Bearer {tok_u2}"},
                json={"zona_id": zid, "fecha": fecha_futura, "franja": "20:00 - 21:00", "invitados": 4},
            )

            resp1, resp2 = await asyncio.gather(req1, req2)
            codigos = [resp1.status_code, resp2.status_code]
            assert 201 in codigos
            assert 409 in codigos


# ==================== F3: Anti-BOLA ====================
@pytest.mark.asyncio
async def test_f3_anti_bola_usuario_ajeno_recibe_404(tmp_path, monkeypatch):
    """F3 Anti-BOLA: Usuario B intenta cancelar reserva de Usuario A y recibe 404."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "reservas_bola.db"))

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            tok_admin = token_con(sub="admin", rol="administrador", scopes="zonas:admin reservas:leer")
            r_zona = await client.post(
                "/v1/zonas",
                headers={"Authorization": f"Bearer {tok_admin}"},
                json={"nombre": f"BBQ-{uuid.uuid4().hex[:6]}", "franjas": ["18:00 - 20:00"], "aforo": 15, "tarifa": 10000},
            )
            zid = r_zona.json()["id"]
            fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=3)).strftime("%Y-%m-%d")

            tok_a = token_con(sub="usuario_a", scopes="reservas:escribir reservas:leer", apto="301")
            r_crear = await client.post(
                "/v1/reservas",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"zona_id": zid, "fecha": fecha_futura, "franja": "18:00 - 20:00", "invitados": 8},
            )
            assert r_crear.status_code == 201
            reserva_id = r_crear.json()["id"]
            assert r_crear.json()["apartamento"] == "301"

            tok_b = token_con(sub="usuario_b", scopes="reservas:escribir", apto="402")
            r_cancelar = await client.post(
                f"/v1/reservas/{reserva_id}/cancelar",
                headers={"Authorization": f"Bearer {tok_b}"},
            )
            assert r_cancelar.status_code == 404


# ==================== Cancelar reserva ya iniciada da 409 ====================
@pytest.mark.asyncio
async def test_4_cancelar_reserva_ya_iniciada_devuelve_409(tmp_path, monkeypatch):
    """Cancelar una reserva cuya franja ya inició responde 409."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "reservas_cancelar_409.db"))

    async with r_main.lifespan(reservas_app):
        hoy_str = datetime.now(TZ_BOGOTA).strftime("%Y-%m-%d")
        async with r_main.get_db().sesion() as session:
            z = (await session.execute(r_main.select(Zona).limit(1))).scalar_one()
            r = Reserva(
                zona_id=z.id,
                zona_nombre=z.nombre,
                residente_id="u1",
                residente_nombre="User 1",
                apartamento_id="101",
                apartamento="101",
                fecha=hoy_str,
                franja="00:00 - 01:00",
                invitados=2,
                monto_alquiler=0,
                monto_deposito=0,
                total=0,
                estado="confirmada",
                activa=True,
                slot_key=f"{z.id}|{hoy_str}|00:00 - 01:00",
                creada=datetime.now(TZ_BOGOTA),
            )
            session.add(r)
            await session.commit()
            rid = r.id

        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            tok_u1 = token_con(sub="u1", scopes="reservas:escribir")
            resp = await client.post(f"/v1/reservas/{rid}/cancelar", headers={"Authorization": f"Bearer {tok_u1}"})
            assert resp.status_code == 409
            assert "ya inició" in resp.json()["detail"]


# ==================== Pagar condicionado previene doble pago ====================
@pytest.mark.asyncio
async def test_9_pagar_reserva_condicionado_previene_doble_pago(tmp_path, monkeypatch):
    """Pagar verifica rowcount condicionado a estado='pendiente_pago'."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "reservas_pagar_doble.db"))

    async with r_main.lifespan(reservas_app):
        fecha_futura = (datetime.now(TZ_BOGOTA) + timedelta(days=2)).strftime("%Y-%m-%d")
        expira_futura = datetime.now(TZ_BOGOTA) + timedelta(hours=1)
        async with r_main.get_db().sesion() as session:
            z = (await session.execute(r_main.select(Zona).limit(1))).scalar_one()
            r = Reserva(
                zona_id=z.id,
                zona_nombre=z.nombre,
                residente_id="u_pagos",
                residente_nombre="User P",
                apartamento_id="101",
                apartamento="101",
                fecha=fecha_futura,
                franja="14:00 - 15:00",
                invitados=2,
                monto_alquiler=5000,
                monto_deposito=0,
                total=5000,
                estado="pendiente_pago",
                activa=True,
                slot_key=f"{z.id}|{fecha_futura}|14:00 - 15:00",
                creada=datetime.now(TZ_BOGOTA),
                expira_en=expira_futura,
            )
            session.add(r)
            await session.commit()
            rid = r.id

        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            tok = token_con(sub="u_pagos", scopes="reservas:escribir")
            r1 = await client.post(
                f"/v1/reservas/{rid}/pagar",
                headers={"Authorization": f"Bearer {tok}"},
                json={"metodo": "tarjeta"},
            )
            assert r1.status_code == 200
            assert r1.json()["estado"] == "confirmada"

            r2 = await client.post(
                f"/v1/reservas/{rid}/pagar",
                headers={"Authorization": f"Bearer {tok}"},
                json={"metodo": "tarjeta"},
            )
            assert r2.status_code == 409


# ==================== Ready 503 con cadena errónea y Live 200 ====================
@pytest.mark.asyncio
async def test_fase1_ready_503_con_cadena_erronea_y_live_200(monkeypatch):
    """Fase 1: Si ZC_DATABASE_URL apunta a una base caída, /health/live da 200, /health/ready da 503 y CRUD da 503."""
    monkeypatch.setenv("ZC_DATABASE_URL", "postgresql://mal:mal@127.0.0.1:1/inexistente")
    tok = token_con(sub="u1", scopes="reservas:leer")

    async with r_main.lifespan(reservas_app):
        async with AsyncClient(transport=ASGITransport(app=reservas_app), base_url="http://test") as client:
            r_live = await client.get("/health/live")
            assert r_live.status_code == 200

            r_ready = await client.get("/health/ready")
            assert r_ready.status_code == 503

            r_zonas = await client.get("/v1/zonas", headers={"Authorization": f"Bearer {tok}"})
            assert r_zonas.status_code == 503


# ==================== Parqueadero: Flujo completo e índice único parcial ====================
@pytest.mark.asyncio
async def test_flujo_parqueadero_completo(tmp_path, monkeypatch):
    """Flujo parqueadero: entrada -> duplicado 409 -> consulta POST -> activos -> salida -> re-ingreso 201."""
    monkeypatch.setenv("ZC_DATABASE_URL", _sqlite_url(tmp_path, "parqueadero_flujo.db"))
    tok_portero = token_con(sub="portero1", rol="portero", scopes="parqueadero:operar")
    hdrs = {"Authorization": f"Bearer {tok_portero}"}

    async with p_main.lifespan(parqueadero_app):
        async with AsyncClient(transport=ASGITransport(app=parqueadero_app), base_url="http://test") as client:
            # 1. Entrada vehículo 1
            r_ent1 = await client.post(
                "/v1/parqueadero/entrada",
                headers=hdrs,
                json={"placa": "XYZ-987", "nombre": "Carlos Visitante", "telefono": "3001234567", "torre": "1", "apto": "402"},
            )
            assert r_ent1.status_code == 201
            assert r_ent1.json()["placa"] == "XYZ987"

            # Doble entrada abierta de misma placa -> 409
            r_dup = await client.post(
                "/v1/parqueadero/entrada",
                headers=hdrs,
                json={"placa": "XYZ987"},
            )
            assert r_dup.status_code == 409

            # Consulta POST con placa en body
            r_post_cons = await client.post("/v1/parqueadero/consulta", headers=hdrs, json={"placa": "XYZ-987"})
            assert r_post_cons.status_code == 200
            assert r_post_cons.json()["dentro"] is True

            # 2. Entrada vehículo 2
            r_ent2 = await client.post(
                "/v1/parqueadero/entrada",
                headers=hdrs,
                json={"placa": "KLM123", "nombre": "Ana Perez", "telefono": "3109876543", "torre": "2", "apto": "501"},
            )
            assert r_ent2.status_code == 201

            # 3. Capacidad 2 llena -> 409
            r_ent3 = await client.post(
                "/v1/parqueadero/entrada",
                headers=hdrs,
                json={"placa": "FULL999", "nombre": "Pedro", "telefono": "3000000000", "torre": "3", "apto": "101"},
            )
            assert r_ent3.status_code == 409

            # 4. Activos
            r_activos = await client.get("/v1/parqueadero/activos", headers=hdrs)
            assert r_activos.status_code == 200
            assert r_activos.json()["ocupados"] == 2

            # 5. Salida con cobro
            r_salida = await client.post(
                "/v1/parqueadero/salida",
                headers=hdrs,
                json={"placa": "XYZ987", "cobrado": True},
            )
            assert r_salida.status_code == 200
            assert r_salida.json()["valor"] >= 5000

            # Salida repetida -> 409
            r_salida_rep = await client.post(
                "/v1/parqueadero/salida",
                headers=hdrs,
                json={"placa": "XYZ987", "cobrado": True},
            )
            assert r_salida_rep.status_code == 409

            # Re-ingreso tras salida (índice parcial permite nuevo ingreso si el anterior cerró) -> 201
            r_reingreso = await client.post(
                "/v1/parqueadero/entrada",
                headers=hdrs,
                json={"placa": "XYZ987"},
            )
            assert r_reingreso.status_code == 201


# ==================== Schema sin apartamento y Fechas en America/Bogota ====================
def test_3_y_8_schema_sin_apartamento_y_fechas_bogota():
    """ReservaIn no incluye apartamento/apartamento_id y las fechas usan America/Bogota."""
    from reservas_service.schemas import ReservaIn
    from reservas_service.main import now_bogota as r_now, slot_start_dt
    from parqueadero_service.main import now_bogota as p_now

    assert "apartamento" not in ReservaIn.model_fields
    assert "apartamento_id" not in ReservaIn.model_fields

    assert r_now().tzinfo == TZ_BOGOTA
    assert p_now().tzinfo == TZ_BOGOTA
    assert slot_start_dt("2026-12-10", "14:00 - 16:00").tzinfo == TZ_BOGOTA
