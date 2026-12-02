"""Pruebas del BFF Portería (C3, C4, D2, D4, 1, 10)."""
import asyncio
import os
import pytest
from httpx import AsyncClient, ASGITransport, Response, Request, HTTPStatusError
import httpx

from tools.emitir_token import emitir_token
from tests.conftest import RSA_PRIVADA_TEST

from bff_porteria.main import app as bff_app
import bff_porteria.main as bff_module


def token_portero():
    return emitir_token(
        sub="portero-101",
        rol="portero",
        scopes="panel:leer",
        privada_pem=RSA_PRIVADA_TEST,
        apto="porteria",
        iss="zonas.local",
        aud="zonas-api",
    )


# ==================== C3: Degradación Grácil del BFF ====================
@pytest.mark.asyncio
async def test_c3_panel_exitoso_ambas_fuentes_activas(monkeypatch):
    """C3: Panel devuelve 200 con ambas fuentes y degradado=false."""
    async def mock_reservas_hoy(auth):
        return [{"id": 1, "franja": "08:00 - 10:00", "estado": "confirmada"}]

    async def mock_parqueadero_activos(auth):
        return {"capacidad": 20, "ocupados": 5, "disponibles": 15}

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_hoy)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_activos)

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["degradado"] is False
        assert len(data["reservas_hoy"]) == 1
        assert data["parqueadero"]["ocupados"] == 5
        assert "X-Degradado" not in resp.headers


@pytest.mark.asyncio
async def test_c3_panel_fuente_opcional_caida_degradado_200(monkeypatch):
    """C3: Si cae parqueadero (opcional) -> 200 con X-Degradado: parqueadero, degradado=true, parqueadero=null."""
    async def mock_reservas_hoy(auth):
        return [{"id": 1, "franja": "10:00 - 12:00", "estado": "confirmada"}]

    async def mock_parqueadero_caido(auth):
        return None

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_hoy)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_caido)

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 200
        assert resp.headers.get("X-Degradado") == "parqueadero"
        data = resp.json()
        assert data["degradado"] is True
        assert data["parqueadero"] is None
        assert len(data["reservas_hoy"]) == 1


@pytest.mark.asyncio
async def test_c3_panel_fuente_critica_caida_responde_503(monkeypatch):
    """C3: Si cae reservas (crítica) con error de red/5xx -> 503."""
    async def mock_reservas_caida(auth):
        raise httpx.ConnectError("Connection refused: reservas-service")

    async def mock_parqueadero_ok(auth):
        return {"capacidad": 20, "ocupados": 3}

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_caida)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_ok)

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 503
        assert "no disponible" in resp.json()["detail"]


# ==================== 10: Propagación de 4xx desde Reservas y Parqueadero ====================
@pytest.mark.asyncio
async def test_10_bff_propaga_4xx_de_reservas_y_parqueadero(monkeypatch):
    """Un 4xx de cualquier core se propaga tal cual; no se oculta como 503 ni como degradación."""
    req_r = Request("GET", "http://reservas-service/v1/reservas/hoy")
    err_403 = HTTPStatusError("Forbidden", request=req_r, response=Response(status_code=403, request=req_r))

    async def mock_reservas_403(auth):
        raise err_403

    async def mock_parqueadero_ok(auth):
        return {"capacidad": 20}

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_403)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_ok)

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 403

    # 4xx desde parqueadero también se propaga (NO se oculta como 200 degradado)
    req_p = Request("GET", "http://parqueadero-service/v1/parqueadero/activos")
    err_401 = HTTPStatusError("Unauthorized", request=req_p, response=Response(status_code=401, request=req_p))

    async def mock_reservas_ok(auth):
        return []

    async def mock_parqueadero_401(auth):
        raise err_401

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_ok)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_401)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 401


# ==================== Fase 3: Timeouts/Breaker desde variables y trace_id en logs ====================
@pytest.mark.asyncio
async def test_fase3_timeouts_breaker_desde_variables_y_trace_id_en_logs(monkeypatch):
    """Verifica lectura de timeouts/breaker por ZC_*, propagación traceparent y trace_id en log JSON."""
    import io
    import json
    import logging
    from nucleo.logging_conf import JsonLogFormatter
    from nucleo.telemetria import inicializar_telemetria

    monkeypatch.setenv("ZC_TIMEOUT_CONEXION_MS", "12345")
    monkeypatch.setenv("ZC_TIMEOUT_LECTURA_MS", "54321")
    monkeypatch.setenv("ZC_REINTENTOS_MAX", "2")
    monkeypatch.setenv("ZC_BACKOFF_TECHO", "0.1")
    monkeypatch.setenv("ZC_GATHER_TIMEOUT", "150.0")
    monkeypatch.setenv("ZC_BREAKER_UMBRAL", "0.6")
    monkeypatch.setenv("ZC_BREAKER_VENTANA", "8")
    monkeypatch.setenv("ZC_BREAKER_MUESTRA_MINIMA", "3")
    monkeypatch.setenv("ZC_BREAKER_REPOSO", "25.0")

    bff_module.cfg = None
    bff_module.reservas_client = None
    bff_module.breaker_reservas = None

    c = bff_module.get_cfg()
    assert c.timeout_conexion_ms == 12345
    assert c.timeout_lectura_ms == 54321
    cli = bff_module.get_reservas_client()
    assert cli.timeout.connect == pytest.approx(12.345)
    assert cli.timeout.read == pytest.approx(54.321)
    await cli.aclose()
    bff_module.reservas_client = None

    br = bff_module.get_breaker_reservas()
    assert br.tasa_fallo_umbral == 0.6
    assert br.tamano_ventana == 8
    assert br.muestra_minima == 3
    assert br.tiempo_reposo == 25.0

    # Verificar propagación traceparent y trace_id en logs JSON del BFF dentro del span activo
    import re
    provider = inicializar_telemetria("bff_porteria_test", otlp_endpoint="")
    tracer = provider.get_tracer("test_bff")

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonLogFormatter())
    bff_module.logger.addHandler(handler)
    try:
        async def mock_reservas(auth):
            return []

        async def mock_parqueadero(auth):
            return {"capacidad": 20, "ocupados": 0}

        monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas)
        monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero)

        with tracer.start_as_current_span("span_panel") as span_padre:
            esperado_trace_id = format(span_padre.get_span_context().trace_id, "032x")
            cabeceras = bff_module._cabeceras_downstream("Bearer tok")
            assert "traceparent" in cabeceras
            assert esperado_trace_id in cabeceras["traceparent"]
            assert cabeceras["Authorization"] == "Bearer tok"

            async with AsyncClient(transport=ASGITransport(app=bff_app), base_url="http://test") as client:
                resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
                assert resp.status_code == 200

        lineas = [json.loads(l) for l in buf.getvalue().strip().splitlines() if l.startswith("{")]
        logs_panel = [l for l in lineas if "GET /v1/panel -> 200" in l.get("message", "")]
        assert len(logs_panel) >= 1
        assert logs_panel[0]["trace_id"] == esperado_trace_id
        assert re.fullmatch(r"[0-9a-f]{32}", logs_panel[0]["trace_id"])
    finally:
        bff_module.logger.removeHandler(handler)


@pytest.mark.asyncio
async def test_fase3_sin_span_previo_log_tiene_trace_id_y_propaga_traceparent_a_core(monkeypatch):
    """Sin span previo, el BFF abre span propio: log lleva trace_id (32 hex) y ese mismo llega en traceparent al core."""
    import io
    import json
    import logging
    import re
    from nucleo.logging_conf import JsonLogFormatter

    cabeceras_recibidas = {}

    def _mock_core(request: httpx.Request) -> httpx.Response:
        cabeceras_recibidas[request.url.path] = dict(request.headers)
        if request.url.path == "/v1/reservas/hoy":
            return httpx.Response(200, json=[{"id": 1, "estado": "confirmada"}])
        if request.url.path == "/v1/parqueadero/activos":
            return httpx.Response(200, json={"capacidad": 20, "ocupados": 2, "disponibles": 18})
        return httpx.Response(404)

    transport_mock = httpx.MockTransport(_mock_core)
    cliente_res = httpx.AsyncClient(transport=transport_mock)
    cliente_par = httpx.AsyncClient(transport=transport_mock)

    bff_module.cfg = None
    bff_module.breaker_reservas = None
    bff_module.breaker_parqueadero = None
    monkeypatch.setattr(bff_module, "reservas_client", cliente_res)
    monkeypatch.setattr(bff_module, "parqueadero_client", cliente_par)

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(JsonLogFormatter())
    bff_module.logger.addHandler(handler)
    try:
        async with AsyncClient(transport=ASGITransport(app=bff_app), base_url="http://test") as client:
            resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
            assert resp.status_code == 200

        lineas = [json.loads(l) for l in buf.getvalue().strip().splitlines() if l.startswith("{")]
        logs_panel = [l for l in lineas if "GET /v1/panel -> 200" in l.get("message", "")]
        assert len(logs_panel) == 1
        trace_id_log = logs_panel[0]["trace_id"]
        assert isinstance(trace_id_log, str) and re.fullmatch(r"[0-9a-f]{32}", trace_id_log)

        for ruta in ("/v1/reservas/hoy", "/v1/parqueadero/activos"):
            tp = cabeceras_recibidas[ruta].get("traceparent", "")
            partes = tp.split("-")
            assert len(partes) == 4, f"traceparent inválido hacia {ruta}: {tp!r}"
            assert partes[1] == trace_id_log
    finally:
        bff_module.logger.removeHandler(handler)
        await cliente_res.aclose()
        await cliente_par.aclose()
        bff_module.reservas_client = None
        bff_module.parqueadero_client = None


# ==================== 1: Timeout en Gather del BFF (1.8s) ====================
@pytest.mark.asyncio
async def test_1_bff_gather_timeout_504(monkeypatch):
    """1: Si el gather supera gather_timeout (1.8s), el BFF cancela y responde 504 Gateway Timeout."""
    async def mock_reservas_lenta(auth):
        await asyncio.sleep(2.5)
        return []

    async def mock_parqueadero_lento(auth):
        await asyncio.sleep(2.5)
        return {}

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas_lenta)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero_lento)

    # Modificar monkeypatch en el entorno y recrear cfg
    monkeypatch.setenv("ZC_GATHER_TIMEOUT", "0.1")
    bff_module.cfg = None

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v1/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 504
        assert "Tiempo de espera agotado" in resp.json()["detail"]


# ==================== C4: Deprecation y Sunset en /v0/panel ====================
@pytest.mark.asyncio
async def test_c4_ruta_v0_panel_deprecation_headers(monkeypatch):
    """C4: Ruta /v0/panel responde con cabeceras Deprecation y Sunset."""
    async def mock_reservas(auth):
        return []

    async def mock_parqueadero(auth):
        return {"capacidad": 10, "ocupados": 0}

    monkeypatch.setattr(bff_module, "consultar_reservas_hoy", mock_reservas)
    monkeypatch.setattr(bff_module, "consultar_parqueadero_activos", mock_parqueadero)

    transport = ASGITransport(app=bff_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/v0/panel", headers={"Authorization": f"Bearer {token_portero()}"})
        assert resp.status_code == 200
        assert resp.headers.get("Deprecation") == "true"
        assert "Sunset" in resp.headers
        assert "Link" in resp.headers
